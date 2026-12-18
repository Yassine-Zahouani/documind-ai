"""Schémas Pydantic exposés par l'API."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class CorrectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    field_name: str
    old_value: str | None
    new_value: str | None
    created_at: datetime | None


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    status: str
    doc_type: str | None
    type_confidence: float | None
    ocr_method: str | None
    extraction_method: str | None
    processing_ms: int | None
    created_at: datetime | None


class DocumentOut(DocumentSummary):
    mime_type: str
    file_size: int
    page_count: int
    error_message: str | None
    raw_text: str | None
    ocr_confidence: float | None
    classifier_method: str | None
    extracted_data: dict[str, Any] | None
    corrected_data: dict[str, Any] | None
    final_data: dict[str, Any]
    corrections: list[CorrectionOut] = []


class DocumentUpdate(BaseModel):
    """Corrections envoyées par l'utilisateur."""

    doc_type: str | None = None
    data: dict[str, Any] | None = None
    validate_document: bool = False


class Stats(BaseModel):
    total: int
    by_status: dict[str, int]
    by_type: dict[str, int]
    avg_processing_ms: float | None
    avg_type_confidence: float | None
    corrected_documents: int
    total_corrections: int
    field_accuracy: float | None
    corrections_by_field: dict[str, int]
    low_confidence: int
