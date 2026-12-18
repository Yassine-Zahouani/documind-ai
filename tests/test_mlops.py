"""Tests de la chaîne MLOps : métriques Prometheus et entraînement suivi par MLflow."""

import json

import joblib
import pytest
from prometheus_client import REGISTRY

FACTURE = (
    "Atlas Distribution SA\nFACTURE N° : FA-2025-0042\nDate : 12/03/2025\nClient : Salma Tazi\n"
    "Total HT : 500,00 MAD\nTVA (20 %) : 100,00 MAD\nTotal TTC : 600,00 MAD\n"
)


def _counter(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# ------------------------------------------------------------------ métriques
def test_metrics_endpoint_exposes_http_and_business_metrics(client):
    client.get("/api/health")
    body = client.get("/metrics").text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds_bucket" in body
    assert "documind_documents_processed_total" in body
    assert "documind_model_info" in body


def test_upload_updates_business_metrics(client):
    before_docs = _counter("documind_documents_processed_total", doc_type="facture", status="processed")
    before_cls = _counter("documind_classifications_total", doc_type="facture", method="ml")
    r = client.post("/api/documents/upload", files=[("files", ("f.txt", FACTURE.encode(), "text/plain"))])
    assert r.status_code == 200
    assert _counter("documind_documents_processed_total", doc_type="facture", status="processed") == before_docs + 1
    assert _counter("documind_classifications_total", doc_type="facture", method="ml") == before_cls + 1
    assert _counter("documind_processing_seconds_count", ocr_method="plain_text") >= 1


def test_corrections_and_validation_are_counted(client):
    doc = client.post("/api/documents/upload", files=[("files", ("g.txt", FACTURE.encode(), "text/plain"))]).json()[0]
    before = _counter("documind_corrections_total", field="client")
    before_val = _counter("documind_documents_validated_total")
    r = client.put(f"/api/documents/{doc['id']}", json={"data": {"client": "Imane Alaoui"}, "validate_document": True})
    assert r.status_code == 200
    assert _counter("documind_corrections_total", field="client") == before + 1
    assert _counter("documind_documents_validated_total") == before_val + 1


def test_health_reports_classifier(client):
    h = client.get("/api/health").json()
    assert "classifier" in h and "model" in h["classifier"]


# ------------------------------------------------------------------ entraînement MLflow
@pytest.fixture
def small_training(monkeypatch, tmp_path):
    """Jeux de données réduits et deux candidats rapides, suivi MLflow dans un dossier temporaire."""
    from backend.app.ml import train as tr
    from backend.app.ml.synthetic import generate_dataset

    def small():
        def xy(rows):
            return [r["text"] for r in rows], [r["label"] for r in rows]

        return {
            "train": xy(generate_dataset(n_per_class=25, seed=1)),
            "val": xy(generate_dataset(n_per_class=8, seed=2, noise=0.03)),
            "test": xy(generate_dataset(n_per_class=8, seed=3, noise=0.03)),
        }

    full = tr.candidates()
    monkeypatch.setattr(tr, "load_datasets", small)
    monkeypatch.setattr(tr, "candidates", lambda: {k: full[k] for k in ("LogisticRegression", "ComplementNB")})
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}")
    monkeypatch.chdir(tmp_path)  # les artefacts MLflow restent dans le dossier temporaire
    return tr, tmp_path


def test_training_selects_validates_and_saves_best_model(small_training):
    tr, tmp = small_training
    out = tmp / "classifier.joblib"
    report = tr.train(min_f1=0.80, output=str(out), register=False)

    assert report["model"] in {"LogisticRegression", "ComplementNB"}
    assert report["test_f1_macro"] >= 0.80
    model = joblib.load(out)
    assert model.predict([FACTURE])[0] == "facture"
    saved = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert saved["run_id"] == report["run_id"] and len(saved["confusion_matrix_test"]) == 5


def test_training_blocks_model_below_threshold(small_training):
    tr, tmp = small_training
    out = tmp / "rejected.joblib"
    with pytest.raises(ValueError, match="Validation du modèle échouée"):
        tr.train(min_f1=1.01, output=str(out), register=False)
    assert not out.exists()  # un modèle refusé n'est jamais sauvegardé


def test_training_cli_returns_error_code_on_failure(small_training):
    tr, tmp = small_training
    assert tr.main(["--min-f1", "1.01", "--output", str(tmp / "x.joblib"), "--no-register"]) == 1
