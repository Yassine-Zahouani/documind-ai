"""Extraction du texte : couche texte native des PDF, sinon OCR Tesseract."""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from ..config import settings

log = logging.getLogger(__name__)

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
MIN_NATIVE_CHARS = 40  # en dessous : PDF considéré comme scanné


@dataclass
class OCRResult:
    text: str
    method: str  # pdf_text | tesseract
    confidence: float | None  # moyenne Tesseract (0-1) ; 1.0 pour du texte natif
    page_count: int


def _tesseract():
    import pytesseract

    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
    return pytesseract


@lru_cache
def ocr_lang() -> str:
    """Garde uniquement les langues réellement installées (ex. 'fra' absent -> 'eng')."""
    wanted = [lang for lang in settings.ocr_lang.split("+") if lang]
    try:
        available = set(_tesseract().get_languages(config=""))
    except Exception:  # pragma: no cover - tesseract absent
        return settings.ocr_lang
    kept = [lang for lang in wanted if lang in available] or (["eng"] if "eng" in available else wanted)
    if kept != wanted:
        log.warning("Langues OCR manquantes, utilisation de %s", "+".join(kept))
    return "+".join(kept)


def preprocess(img: Image.Image) -> Image.Image:
    """Prétraitement : niveaux de gris, débruitage, agrandissement des petites images, contraste.

    Le filtre médian 3x3 supprime le bruit « poivre et sel » des scans de mauvaise qualité
    (sur nos scans dégradés : ~80 -> ~600 caractères reconnus) sans dégrader les scans propres.
    """
    img = ImageOps.exif_transpose(img).convert("L").filter(ImageFilter.MedianFilter(3))
    if img.width < 1500:
        ratio = 1500 / img.width
        img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
    return ImageOps.autocontrast(img)


def ocr_image(img: Image.Image) -> tuple[str, float | None]:
    pt = _tesseract()
    img = preprocess(img)
    lang = ocr_lang()
    data = pt.image_to_data(img, lang=lang, config="--psm 3", output_type=pt.Output.DICT)
    confs = [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
    text = pt.image_to_string(img, lang=lang, config="--psm 3")
    conf = round(sum(confs) / len(confs) / 100, 3) if confs else None
    return text, conf


def _pdf_native_text(data: bytes) -> tuple[str, int]:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
    return "\n\n".join(pages), len(pages)


def _pdf_to_images(data: bytes, scale: float = 300 / 72):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    for i in range(len(pdf)):
        yield pdf[i].render(scale=scale).to_pil()


def extract_text(data: bytes, filename: str) -> OCRResult:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        text, pages = _pdf_native_text(data)
        if len(text.strip()) >= MIN_NATIVE_CHARS:
            return OCRResult(text=text, method="pdf_text", confidence=1.0, page_count=pages)
        texts, confs = [], []
        for img in _pdf_to_images(data):
            t, c = ocr_image(img)
            texts.append(t)
            if c is not None:
                confs.append(c)
        conf = round(sum(confs) / len(confs), 3) if confs else None
        return OCRResult("\n\n".join(texts), "tesseract", conf, max(pages, len(texts)))
    if ext in IMAGE_EXT:
        img = Image.open(io.BytesIO(data))
        t, c = ocr_image(img)
        return OCRResult(t, "tesseract", c, 1)
    if ext == ".txt":
        return OCRResult(data.decode("utf-8", errors="replace"), "plain_text", 1.0, 1)
    raise ValueError(f"Format non supporté : {ext}")
