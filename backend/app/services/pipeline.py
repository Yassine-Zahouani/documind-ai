"""Orchestration : texte -> classification -> extraction (règles + LLM) -> fusion."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from ..config import settings
from ..monitoring import CLASSIFICATIONS, CONFIDENCE
from .categories import fields_for
from .classifier import classify
from .extractor import extract_rules, parse_amount, parse_date

log = logging.getLogger(__name__)


@dataclass
class AnalysisResult:
    doc_type: str
    type_confidence: float
    classifier_method: str
    data: dict
    extraction_method: str
    scores: dict = field(default_factory=dict)
    elapsed_ms: int = 0


def _normalize_llm(data: dict, doc_type: str) -> dict:
    out = {}
    for k in fields_for(doc_type):
        v = data.get(k)
        if isinstance(v, str) and (k.startswith("date") or k == "date_emission"):
            v = parse_date(v) or v
        elif isinstance(v, str) and ("montant" in k):
            v = parse_amount(v)
        elif isinstance(v, str) and k == "identifiant_fiscal":
            v = v.replace(" ", "")  # même format que l'extraction par règles
        out[k] = v
    return out


def merge(rules: dict, llm: dict) -> dict:
    """Le LLM prime quand il répond ; les règles complètent ses trous."""
    merged = dict(rules)
    for k, v in llm.items():
        if v not in (None, "", []):
            merged[k] = v
    return merged


def analyze_text(text: str, use_llm: bool | None = None, doc_type: str | None = None) -> AnalysisResult:
    """Analyse un texte. `doc_type` force la catégorie (ex. corrigée par l'utilisateur) et saute la classification."""
    t0 = time.perf_counter()
    use_llm = settings.llm_available if use_llm is None else use_llm

    if doc_type:
        from .classifier import Classification

        cls = Classification(doc_type, 1.0, "user", {})
    else:
        cls = classify(text, use_llm=use_llm)
    CLASSIFICATIONS.labels(cls.doc_type, cls.method).inc()
    if cls.method != "user":
        CONFIDENCE.observe(cls.confidence)
    rules = extract_rules(text, cls.doc_type)
    data, method = rules, "rules"

    if use_llm:
        from .llm import llm_extract

        try:
            llm = _normalize_llm(llm_extract(text, cls.doc_type), cls.doc_type)
            data, method = merge(rules, llm), "hybrid"
        except Exception as exc:
            log.warning("Extraction LLM échouée, repli sur les règles : %s", exc)

    # garantit la présence de tous les champs attendus
    data = {k: data.get(k) for k in fields_for(cls.doc_type)}
    return AnalysisResult(
        doc_type=cls.doc_type,
        type_confidence=round(cls.confidence, 4),
        classifier_method=cls.method,
        data=data,
        extraction_method=method,
        scores=cls.scores,
        elapsed_ms=int((time.perf_counter() - t0) * 1000),
    )
