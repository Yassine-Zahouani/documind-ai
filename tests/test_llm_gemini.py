"""Tests de l'intégration Gemini avec un client simulé (aucun appel réseau, aucune clé requise)."""

import json
from types import SimpleNamespace

import pytest

from backend.app.services import llm
from backend.app.services.categories import fields_for
from backend.app.services.pipeline import analyze_text

FACTURE = "FACTURE N° : FA-1\nDate : 05/01/2025\nClient : Karim Idrissi\nTotal TTC : 1 200,00 MAD\n"


class FakeModels:
    def __init__(self, payload):
        self.payload, self.calls = payload, []

    def generate_content(self, model, contents, config):
        self.calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        text = self.payload if isinstance(self.payload, str) or self.payload is None else json.dumps(self.payload)
        return SimpleNamespace(text=text, candidates=[SimpleNamespace(finish_reason="SAFETY")], prompt_feedback=None)


@pytest.fixture
def fake_gemini(monkeypatch):
    def install(payload):
        models = FakeModels(payload)
        monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(models=models))
        return models

    return install


def test_extract_sends_json_schema(fake_gemini):
    models = fake_gemini({"numero_facture": "FA-1", "montant_ttc": 1200})
    out = llm.llm_extract(FACTURE, "facture")
    assert out["numero_facture"] == "FA-1"
    call = models.calls[0]
    assert call.model == llm.settings.llm_model
    assert call.config.response_mime_type == "application/json"
    schema = call.config.response_json_schema
    assert schema["required"] == list(fields_for("facture"))
    assert schema["properties"]["montant_ttc"]["type"] == ["number", "null"]
    assert "FA-1" in call.contents


def test_classify_clamps_and_validates(fake_gemini):
    fake_gemini({"doc_type": "facture", "confidence": 1.7})
    assert llm.llm_classify(FACTURE) == ("facture", 1.0)
    fake_gemini({"doc_type": "inconnu", "confidence": 0.5})
    assert llm.llm_classify(FACTURE)[0] == "autre"


def test_blocked_response_raises(fake_gemini):
    fake_gemini(None)
    with pytest.raises(RuntimeError, match="vide"):
        llm.llm_extract(FACTURE, "facture")


def test_pipeline_hybrid_merges_gemini_and_rules(fake_gemini):
    fake_gemini({"numero_facture": "FA-1", "client": None, "montant_ttc": "1 200,00", "date_facture": "5 janvier 2025"})
    res = analyze_text(FACTURE, use_llm=True)
    assert res.extraction_method == "hybrid"
    assert res.data["montant_ttc"] == 1200.0  # normalisé depuis la chaîne Gemini
    assert res.data["date_facture"] == "2025-01-05"  # normalisée en ISO
    assert res.data["client"] == "Karim Idrissi"  # trou de Gemini comblé par les règles


def test_pipeline_falls_back_to_rules_on_error(fake_gemini):
    fake_gemini(None)
    res = analyze_text(FACTURE, use_llm=True)
    assert res.extraction_method == "rules"
    assert res.data["numero_facture"] == "FA-1"


def test_rate_limit_retry_waits_then_succeeds(monkeypatch):
    from google.genai import errors

    calls, sleeps = [], []
    err = errors.ClientError(
        429,
        {"error": {"code": 429, "message": "Quota exceeded. Please retry in 3.2s.", "status": "RESOURCE_EXHAUSTED"}},
    )

    def fake_generate(prompt, schema):
        calls.append(1)
        if len(calls) == 1:
            raise err
        return {"ok": True}

    monkeypatch.setattr(llm, "_generate", fake_generate)
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    assert llm._call("p", {}) == {"ok": True}
    assert len(calls) == 2 and sleeps and 4 <= sleeps[-1] <= 5  # délai demandé (3,2 s) + 1 s de marge
