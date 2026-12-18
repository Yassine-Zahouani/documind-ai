"""Routes de gestion des documents : import, consultation, correction, suppression."""

from __future__ import annotations

import logging
import mimetypes
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Correction, Document
from ..monitoring import CORRECTIONS, DOCUMENTS, PROCESSING_SECONDS, VALIDATIONS
from ..schemas import DocumentOut, DocumentSummary, DocumentUpdate
from ..services.categories import CATEGORIES, fields_for
from ..services.notifier import notify
from ..services.ocr import IMAGE_EXT, extract_text
from ..services.pipeline import analyze_text

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])

ALLOWED = IMAGE_EXT | {".pdf", ".txt"}
# extension -> constante du serveur : le nom stocké ne contient jamais de texte fourni par l'utilisateur
SAFE_EXT = {ext: ext for ext in sorted(ALLOWED)}
MAX_SIZE = 20 * 1024 * 1024


def _get(db: Session, doc_id: int) -> Document:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Document introuvable")
    return doc


def process_document(db: Session, doc: Document, data: bytes, use_llm: bool | None = None) -> Document:
    t0 = time.perf_counter()
    try:
        ocr = extract_text(data, doc.filename)
        doc.raw_text, doc.ocr_method, doc.ocr_confidence, doc.page_count = (
            ocr.text,
            ocr.method,
            ocr.confidence,
            ocr.page_count,
        )
        res = analyze_text(ocr.text, use_llm=use_llm)
        doc.doc_type, doc.type_confidence, doc.classifier_method = (
            res.doc_type,
            res.type_confidence,
            res.classifier_method,
        )
        doc.extracted_data, doc.extraction_method = res.data, res.extraction_method
        doc.corrected_data = None
        doc.status, doc.error_message = "processed", None
    except Exception as exc:
        log.exception("Échec du traitement de %s", doc.filename)
        doc.status, doc.error_message = "error", str(exc)
    doc.processing_ms = int((time.perf_counter() - t0) * 1000)
    DOCUMENTS.labels(doc.doc_type or "inconnu", doc.status).inc()
    PROCESSING_SECONDS.labels(doc.ocr_method or "aucune").observe(doc.processing_ms / 1000)
    db.commit()
    db.refresh(doc)

    payload = {
        "document_id": doc.id,
        "filename": doc.filename,
        "status": doc.status,
        "doc_type": doc.doc_type,
        "type_confidence": doc.type_confidence,
        "data": doc.extracted_data,
        "error": doc.error_message,
    }
    low = doc.status == "error" or (doc.type_confidence or 0) < settings.low_confidence_threshold
    notify("document.needs_review" if low else "document.processed", payload)
    return doc


def _safe_upload_path(upload_dir: Path, ext: str) -> Path:
    """Chemin de stockage : identifiant aléatoire + extension autorisée, toujours dans upload_dir."""
    root = upload_dir.resolve()
    stored = (root / f"{uuid.uuid4().hex}{ext}").resolve()
    if stored.parent != root:  # garde-fou contre toute traversée de répertoire
        raise HTTPException(400, "Nom de fichier invalide")
    return stored


@router.post("/upload", response_model=list[DocumentOut])
async def upload(
    files: list[UploadFile] = File(...), use_llm: bool | None = Query(None), db: Session = Depends(get_db)
):
    """Importe un ou plusieurs fichiers (PDF, image, txt) et les analyse immédiatement."""
    results = []
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        ext = SAFE_EXT.get(Path(f.filename or "").suffix.lower())
        if ext is None:
            raise HTTPException(400, f"Format non supporté : {f.filename}")
        data = await f.read()
        if len(data) > MAX_SIZE:
            raise HTTPException(413, f"Fichier trop volumineux : {f.filename}")
        stored = _safe_upload_path(upload_dir, ext)
        stored.write_bytes(data)
        doc = Document(
            filename=f.filename,
            stored_path=str(stored),
            file_size=len(data),
            mime_type=f.content_type or mimetypes.guess_type(f.filename)[0] or "application/octet-stream",
        )
        db.add(doc)
        db.commit()
        results.append(process_document(db, doc, data, use_llm))
    return results


@router.get("", response_model=list[DocumentSummary])
def list_documents(
    doc_type: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = Query(200, le=1000),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    stmt = select(Document).order_by(Document.created_at.desc(), Document.id.desc())
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if status:
        stmt = stmt.where(Document.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Document.filename.ilike(like) | Document.raw_text.ilike(like))
    return db.scalars(stmt.offset(offset).limit(limit)).all()


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    return _get(db, doc_id)


@router.get("/{doc_id}/file")
def get_file(doc_id: int, db: Session = Depends(get_db)):
    doc = _get(db, doc_id)
    if not Path(doc.stored_path).exists():
        raise HTTPException(404, "Fichier original absent")
    return FileResponse(doc.stored_path, media_type=doc.mime_type, filename=doc.filename)


@router.put("/{doc_id}", response_model=DocumentOut)
def update_document(doc_id: int, body: DocumentUpdate, db: Session = Depends(get_db)):
    """Enregistre les corrections de l'utilisateur et trace chaque champ modifié."""
    doc = _get(db, doc_id)
    if body.doc_type and body.doc_type != doc.doc_type:
        if body.doc_type not in CATEGORIES:
            raise HTTPException(400, "Type de document inconnu")
        db.add(Correction(document=doc, field_name="doc_type", old_value=doc.doc_type, new_value=body.doc_type))
        CORRECTIONS.labels("doc_type").inc()
        doc.doc_type = body.doc_type
        # nouvelle catégorie -> nouveaux champs (on conserve les valeurs communes)
        base = doc.final_data
        doc.corrected_data = {k: base.get(k) for k in fields_for(body.doc_type)}
    if body.data is not None:
        current = doc.final_data
        new = dict(current)
        for k, v in body.data.items():
            if str(current.get(k)) != str(v):
                db.add(
                    Correction(
                        document=doc,
                        field_name=k,
                        old_value=None if current.get(k) is None else str(current.get(k)),
                        new_value=None if v is None else str(v),
                    )
                )
                CORRECTIONS.labels(k).inc()
            new[k] = v
        doc.corrected_data = new
    if body.validate_document:
        doc.status = "validated"
        VALIDATIONS.inc()
        notify("document.validated", {"document_id": doc.id, "doc_type": doc.doc_type, "data": doc.final_data})
    db.commit()
    db.refresh(doc)
    return doc


@router.post("/{doc_id}/reprocess", response_model=DocumentOut)
def reprocess(doc_id: int, use_llm: bool | None = Query(None), db: Session = Depends(get_db)):
    doc = _get(db, doc_id)
    data = Path(doc.stored_path).read_bytes()
    doc.corrections.clear()
    return process_document(db, doc, data, use_llm)


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = _get(db, doc_id)
    Path(doc.stored_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
