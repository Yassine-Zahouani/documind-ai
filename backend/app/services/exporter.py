"""Export CSV / JSON des résultats."""

from __future__ import annotations

import csv
import io
import json

from ..models import Document

BASE_COLS = ["id", "filename", "doc_type", "status", "type_confidence", "created_at"]


def _flat(v):
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return v


def document_record(doc: Document) -> dict:
    return {
        "id": doc.id,
        "filename": doc.filename,
        "doc_type": doc.doc_type,
        "status": doc.status,
        "type_confidence": doc.type_confidence,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "corrected": doc.corrected_data is not None,
        "data": doc.final_data,
    }


def to_json(docs: list[Document]) -> str:
    return json.dumps([document_record(d) for d in docs], ensure_ascii=False, indent=2, default=str)


def to_csv(docs: list[Document]) -> str:
    """Une ligne par document ; colonnes = champs de base + union des champs extraits."""
    field_cols: list[str] = []
    for d in docs:
        for k in d.final_data:
            if k not in field_cols:
                field_cols.append(k)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=BASE_COLS + field_cols, extrasaction="ignore")
    w.writeheader()
    for d in docs:
        rec = document_record(d)
        row = {c: rec.get(c) for c in BASE_COLS}
        row.update({k: _flat(v) for k, v in d.final_data.items()})
        w.writerow(row)
    return "﻿" + buf.getvalue()  # BOM : ouverture correcte dans Excel
