"""Métriques Prometheus exposées sur /metrics.

Deux familles :
- métriques HTTP génériques (requêtes, statuts, latences par route), ajoutées par
  prometheus-fastapi-instrumentator dans main.py ;
- métriques métier ci-dessous : volume de documents, confiance du classifieur, durée du pipeline,
  appels LLM, corrections humaines. Elles permettent de surveiller la qualité du modèle en production,
  pas seulement la santé du serveur.
"""

from __future__ import annotations

import json
from pathlib import Path

from prometheus_client import Counter, Histogram, Info

DOCUMENTS = Counter(
    "documind_documents_processed_total",
    "Documents importés et analysés, par type et statut final",
    ["doc_type", "status"],
)
CLASSIFICATIONS = Counter(
    "documind_classifications_total",
    "Classifications réalisées, par type prédit et méthode (ml, llm, user)",
    ["doc_type", "method"],
)
CONFIDENCE = Histogram(
    "documind_classification_confidence",
    "Distribution de la confiance de classification",
    buckets=(0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0),
)
PROCESSING_SECONDS = Histogram(
    "documind_processing_seconds",
    "Durée totale de traitement d'un document (OCR + classification + extraction)",
    ["ocr_method"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)
LLM_CALLS = Counter(
    "documind_llm_calls_total",
    "Appels au LLM, par fournisseur et résultat",
    ["provider", "outcome"],
)
CORRECTIONS = Counter(
    "documind_corrections_total",
    "Champs corrigés par les utilisateurs (signal de qualité de l'extraction)",
    ["field"],
)
VALIDATIONS = Counter("documind_documents_validated_total", "Documents validés par un utilisateur")
MODEL_INFO = Info("documind_model", "Classifieur chargé par l'API")


def model_metadata(model_path: str) -> dict:
    """Lit le rapport écrit par l'entraînement (classifier.json), s'il existe."""
    meta = Path(model_path).with_suffix(".json")
    if not meta.exists():
        return {"model": "default", "source": "entraînement au démarrage"}
    try:
        return json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"model": "inconnu"}


def publish_model_info(model_path: str) -> dict:
    meta = model_metadata(model_path)
    MODEL_INFO.info({k: str(meta.get(k, "")) for k in ("model", "test_f1_macro", "trained_at", "git_sha", "sklearn")})
    return meta
