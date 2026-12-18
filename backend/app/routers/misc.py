"""Routes : export, statistiques, analyse directe de texte, catégories, santé."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Correction, Document
from ..monitoring import model_metadata
from ..schemas import Stats
from ..services.categories import CATEGORIES
from ..services.exporter import to_csv, to_json
from ..services.pipeline import analyze_text

router = APIRouter(prefix="/api", tags=["misc"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {
        "status": "ok",
        "llm_available": settings.llm_available,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "database": settings.database_url.split(":")[0],
        "classifier": {
            k: model_metadata(settings.classifier_path).get(k) for k in ("model", "test_f1_macro", "trained_at")
        },
    }


@router.get("/categories")
def categories():
    return CATEGORIES


@router.get("/export")
def export(
    fmt: str = Query("json", pattern="^(json|csv)$"),
    doc_type: str | None = None,
    status: str | None = None,
    ids: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Document).where(Document.status != "error").order_by(Document.id)
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if status:
        stmt = stmt.where(Document.status == status)
    if ids:
        stmt = stmt.where(Document.id.in_([int(i) for i in ids.split(",") if i.strip().isdigit()]))
    docs = db.scalars(stmt).all()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if fmt == "csv":
        return Response(
            to_csv(docs),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="documind_{stamp}.csv"'},
        )
    return Response(
        to_json(docs),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="documind_{stamp}.json"'},
    )


@router.get("/stats", response_model=Stats)
def stats(db: Session = Depends(get_db)):
    docs = db.scalars(select(Document)).all()
    corrections = db.scalars(select(Correction)).all()
    field_corr = Counter(c.field_name for c in corrections if c.field_name != "doc_type")

    # précision par champ = 1 - champs corrigés / champs extraits, sur les documents validés
    validated = [d for d in docs if d.status == "validated" and d.extracted_data]
    total_fields = sum(len(d.extracted_data) for d in validated)
    corrected_fields = sum(
        1 for c in corrections if c.field_name != "doc_type" and c.document_id in {d.id for d in validated}
    )
    ok = [d for d in docs if d.status != "error"]
    confs = [d.type_confidence for d in ok if d.type_confidence is not None]
    times = [d.processing_ms for d in docs if d.processing_ms is not None]
    return Stats(
        total=len(docs),
        by_status=dict(Counter(d.status for d in docs)),
        by_type=dict(Counter(d.doc_type or "inconnu" for d in ok)),
        avg_processing_ms=round(sum(times) / len(times), 1) if times else None,
        avg_type_confidence=round(sum(confs) / len(confs), 4) if confs else None,
        corrected_documents=db.scalar(select(func.count(func.distinct(Correction.document_id)))) or 0,
        total_corrections=len(corrections),
        field_accuracy=round(1 - corrected_fields / total_fields, 4) if total_fields else None,
        corrections_by_field=dict(field_corr.most_common()),
        low_confidence=sum(1 for c in confs if c < settings.low_confidence_threshold),
    )


class AnalyzeIn(BaseModel):
    text: str
    use_llm: bool | None = None


@router.post("/analyze")
def analyze(body: AnalyzeIn):
    """Analyse un texte brut sans le stocker (utile pour n8n ou les tests)."""
    if not body.text.strip():
        raise HTTPException(400, "Texte vide")
    r = analyze_text(body.text, use_llm=body.use_llm)
    return {
        "doc_type": r.doc_type,
        "type_confidence": r.type_confidence,
        "classifier_method": r.classifier_method,
        "scores": r.scores,
        "data": r.data,
        "extraction_method": r.extraction_method,
        "elapsed_ms": r.elapsed_ms,
    }
