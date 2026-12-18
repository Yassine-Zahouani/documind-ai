"""Tests d'intégration de l'API FastAPI (base SQLite temporaire)."""

import csv
import io
import json
import os
import shutil

import pytest
from conftest import FIXTURES

FACTURE_TXT = (
    "Garage Moderne SARL\nFACTURE N° : FA-2025-0009\nDate : 05/01/2025\nClient : Karim Idrissi\n"
    "Total HT : 1 000,00 MAD\nTVA (20 %) : 200,00 MAD\nTotal TTC : 1 200,00 MAD\n"
).encode("utf-8")


def _upload(client, name, data, mime="text/plain"):
    r = client.post("/api/documents/upload", files=[("files", (name, data, mime))])
    assert r.status_code == 200, r.text
    return r.json()[0]


def test_health_and_categories(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["llm_available"] is False
    cats = client.get("/api/categories").json()
    assert {"facture", "attestation", "formulaire", "contrat", "autre"} <= set(cats)


def test_reject_unsupported_format(client):
    r = client.post("/api/documents/upload", files=[("files", ("virus.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 400


def test_full_lifecycle(client):
    doc = _upload(client, "facture.txt", FACTURE_TXT)
    assert doc["status"] == "processed"
    assert doc["doc_type"] == "facture"
    assert doc["extracted_data"]["numero_facture"] == "FA-2025-0009"
    assert doc["extracted_data"]["montant_ttc"] == 1200.0
    doc_id = doc["id"]

    # historique + recherche plein texte
    assert any(d["id"] == doc_id for d in client.get("/api/documents").json())
    assert any(d["id"] == doc_id for d in client.get("/api/documents", params={"q": "Idrissi"}).json())

    # correction utilisateur tracée champ par champ, puis validation
    r = client.put(
        f"/api/documents/{doc_id}",
        json={"data": {"client": "Karim IDRISSI", "montant_ttc": 1200.0}, "validate_document": True},
    )
    d = r.json()
    assert d["status"] == "validated"
    assert d["final_data"]["client"] == "Karim IDRISSI"
    assert d["extracted_data"]["client"] == "Karim Idrissi"  # l'original est conservé
    assert [c["field_name"] for c in d["corrections"]] == ["client"]  # montant inchangé -> pas de correction

    # export JSON et CSV reflètent les données corrigées
    js = json.loads(client.get("/api/export", params={"fmt": "json", "ids": str(doc_id)}).content)
    assert js[0]["data"]["client"] == "Karim IDRISSI" and js[0]["corrected"] is True
    raw = client.get("/api/export", params={"fmt": "csv", "ids": str(doc_id)}).content.decode("utf-8-sig")
    row = next(csv.DictReader(io.StringIO(raw)))
    assert row["client"] == "Karim IDRISSI" and row["doc_type"] == "facture"

    # statistiques : 1 champ corrigé sur 10 -> 90 %
    s = client.get("/api/stats").json()
    assert s["by_status"]["validated"] >= 1
    assert s["total_corrections"] >= 1
    assert s["field_accuracy"] is not None and s["field_accuracy"] < 1

    # suppression
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_change_document_type(client):
    doc = _upload(client, "note.txt", "Bonjour,\nréunion le 12/05/2025.\n".encode())
    d = client.put(f"/api/documents/{doc['id']}", json={"doc_type": "formulaire"}).json()
    assert d["doc_type"] == "formulaire"
    assert "nom" in d["final_data"]  # champs de la nouvelle catégorie
    assert d["corrections"][0]["field_name"] == "doc_type"


def test_native_pdf_upload(client):
    pdf = FIXTURES / "facture_01.pdf"
    doc = _upload(client, pdf.name, pdf.read_bytes(), "application/pdf")
    assert doc["ocr_method"] == "pdf_text"
    assert doc["doc_type"] == "facture"
    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 200


HAS_TESSERACT = bool(shutil.which("tesseract") or os.getenv("TESSERACT_CMD"))


@pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract non installé")
def test_scanned_image_upload_uses_ocr(client):
    img = FIXTURES / "attestation_01.png"
    doc = _upload(client, img.name, img.read_bytes(), "image/png")
    assert doc["ocr_method"] == "tesseract"
    assert doc["raw_text"].strip()
    assert doc["doc_type"] == "attestation"


def test_analyze_endpoint(client):
    r = client.post("/api/analyze", json={"text": FACTURE_TXT.decode(), "use_llm": False})
    assert r.status_code == 200 and r.json()["doc_type"] == "facture"
    assert client.post("/api/analyze", json={"text": "  "}).status_code == 400


def test_upload_path_traversal_is_neutralised(client):
    """Un nom de fichier malveillant ne doit jamais sortir du dossier de stockage."""
    from pathlib import Path

    from backend.app.config import settings
    from backend.app.database import SessionLocal
    from backend.app.models import Document

    doc = _upload(client, "../../evil.txt", FACTURE_TXT)
    with SessionLocal() as db:
        stored = Path(db.get(Document, doc["id"]).stored_path)
    assert stored.parent == Path(settings.upload_dir).resolve()
    assert stored.suffix == ".txt" and "evil" not in stored.name
