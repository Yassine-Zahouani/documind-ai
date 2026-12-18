"""Modèle de données relationnel."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(100))
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    page_count: Mapped[int] = mapped_column(Integer, default=1)

    # statut : processing | processed | validated | error
    status: Mapped[str] = mapped_column(String(20), default="processing", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    ocr_method: Mapped[str | None] = mapped_column(String(30), nullable=True)  # pdf_text | tesseract
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    doc_type: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    type_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classifier_method: Mapped[str | None] = mapped_column(String(30), nullable=True)  # ml | llm | hybrid

    extracted_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    corrected_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String(30), nullable=True)  # rules | llm | hybrid

    processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    corrections: Mapped[list["Correction"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="Correction.id"
    )

    @property
    def final_data(self) -> dict:
        return self.corrected_data if self.corrected_data is not None else (self.extracted_data or {})


class Correction(Base):
    """Trace de chaque correction utilisateur (sert à mesurer la qualité de l'extraction)."""

    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(100))
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="corrections")
