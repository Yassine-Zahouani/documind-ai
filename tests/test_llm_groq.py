"""Tests du fournisseur Groq avec un client simulé (aucun appel réseau, aucune clé requise)."""

import json
from types import SimpleNamespace

import groq
import httpx
import pytest

from backend.app.config import DEFAULT_MODELS, Settings
from backend.app.services import llm
from backend.app.services.categories import fields_for
from backend.app.services.pipeline import analyze_text

FACTURE = "FACTURE N° : FA-1\nDate : 05/01/2025\nClient : Karim Idrissi\nTotal TTC : 1 200,00 MAD\n"


def _resp(payload):
    content = None if payload is None else json.dumps(payload)
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")])


class FakeCompletions:
    def __init__(self, payload, reject_schema=False):
        self.payload, self.reject_schema, self.calls = payload, reject_schema, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.reject_schema and kw["response_format"]["type"] == "json_schema":
            req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            raise groq.BadRequestError(
                "response_format json_schema is not supported by this model",
                response=httpx.Response(400, request=req),
                body=None,
            )
        return _resp(self.payload)


@pytest.fixture
def fake_groq(monkeypatch):
    monkeypatch.setattr(llm.settings, "llm_provider", "groq")
    monkeypatch.setattr(llm.settings, "llm_model", "openai/gpt-oss-20b")
    monkeypatch.setattr(llm, "_groq_strict_ok", True)

    def install(payload, reject_schema=False):
        comp = FakeCompletions(payload, reject_schema)
        monkeypatch.setattr(llm, "groq_client", lambda: SimpleNamespace(chat=SimpleNamespace(completions=comp)))
        return comp

    return install


def test_default_model_follows_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setenv("LLM_ENABLED", "true")
    s = Settings()
    assert s.llm_model == DEFAULT_MODELS["groq"] and s.llm_available
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    s = Settings(_env_file=None)
    assert s.llm_model == DEFAULT_MODELS["gemini"] and not s.llm_available  # clé du bon fournisseur requise


def test_groq_uses_strict_json_schema(fake_groq):
    comp = fake_groq({"numero_facture": "FA-1", "montant_ttc": 1200})
    assert llm.llm_extract(FACTURE, "facture")["numero_facture"] == "FA-1"
    kw = comp.calls[0]
    assert kw["model"] == "openai/gpt-oss-20b" and kw["temperature"] == 0
    assert kw["reasoning_effort"] == "low"
    fmt = kw["response_format"]["json_schema"]
    assert fmt["strict"] is True
    assert fmt["schema"]["additionalProperties"] is False
    assert fmt["schema"]["required"] == list(fields_for("facture"))
    assert kw["messages"][0]["role"] == "system" and "FA-1" in kw["messages"][1]["content"]


def test_groq_falls_back_to_json_mode(fake_groq):
    comp = fake_groq({"doc_type": "contrat", "confidence": 0.8}, reject_schema=True)
    assert llm.llm_classify(FACTURE) == ("contrat", 0.8)
    assert [c["response_format"]["type"] for c in comp.calls] == ["json_schema", "json_object"]
    assert "schéma" in comp.calls[1]["messages"][1]["content"]
    llm.llm_classify(FACTURE)  # ensuite, directement en mode JSON
    assert comp.calls[-1]["response_format"]["type"] == "json_object"


def test_groq_pipeline_hybrid_and_empty_fallback(fake_groq):
    fake_groq({"numero_facture": "FA-1", "client": None, "montant_ttc": "1 200,00"})
    res = analyze_text(FACTURE, use_llm=True)
    assert res.extraction_method == "hybrid"
    assert res.data["montant_ttc"] == 1200.0 and res.data["client"] == "Karim Idrissi"
    fake_groq(None)
    assert analyze_text(FACTURE, use_llm=True).extraction_method == "rules"


def test_retry_delay_reads_retry_after_header():
    req = httpx.Request("POST", "https://api.groq.com")
    exc = groq.RateLimitError(
        "rate limited", response=httpx.Response(429, request=req, headers={"retry-after": "7"}), body=None
    )
    assert llm._retry_delay(exc) == 8
