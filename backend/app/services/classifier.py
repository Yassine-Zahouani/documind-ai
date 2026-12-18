"""Classification du type de document.

Modèle principal : TF-IDF (mots + n-grammes de caractères, robuste aux erreurs OCR)
+ régression logistique, entraîné sur le corpus synthétique annoté.
Si le modèle est peu confiant et qu'un LLM est disponible, la décision est confiée au LLM.
"""

from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from ..config import settings

log = logging.getLogger(__name__)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def build_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            ("word", TfidfVectorizer(preprocessor=normalize, ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            (
                "char",
                TfidfVectorizer(
                    preprocessor=normalize,
                    analyzer="char_wb",
                    ngram_range=(3, 5),
                    min_df=2,
                    sublinear_tf=True,
                    max_features=30000,
                ),
            ),
        ]
    )
    return Pipeline([("features", features), ("clf", LogisticRegression(max_iter=2000, C=5.0))])


def train(texts: list[str], labels: list[str]) -> Pipeline:
    model = build_pipeline()
    model.fit(texts, labels)
    return model


def train_default_model(path: str | None = None) -> Pipeline:
    from ..ml.synthetic import generate_dataset

    rows = generate_dataset(n_per_class=80, seed=7) + generate_dataset(n_per_class=40, seed=8, noise=0.04)
    model = train([r["text"] for r in rows], [r["label"] for r in rows])
    path = path or settings.classifier_path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    log.info("Classifieur entraîné et sauvegardé dans %s", path)
    return model


@lru_cache
def get_model() -> Pipeline:
    p = Path(settings.classifier_path)
    if p.exists():
        try:
            return joblib.load(p)
        except Exception:  # modèle corrompu / version sklearn différente
            log.warning("Impossible de charger %s, ré-entraînement", p)
    return train_default_model(str(p))


@dataclass
class Classification:
    doc_type: str
    confidence: float
    method: str  # ml | llm
    scores: dict[str, float]


def classify_ml(text: str) -> Classification:
    model = get_model()
    if not text.strip():
        return Classification("autre", 0.0, "ml", {})
    probs = model.predict_proba([text])[0]
    scores = {c: round(float(p), 4) for c, p in zip(model.classes_, probs)}
    best = max(scores, key=scores.get)
    return Classification(best, scores[best], "ml", scores)


def classify(text: str, use_llm: bool | None = None) -> Classification:
    result = classify_ml(text)
    use_llm = settings.llm_available if use_llm is None else use_llm
    if use_llm and result.confidence < settings.low_confidence_threshold:
        from .llm import llm_classify

        try:
            doc_type, conf = llm_classify(text)
            return Classification(doc_type, conf, "llm", result.scores)
        except Exception as exc:  # le LLM est un bonus : on garde le résultat ML
            log.warning("Classification LLM échouée : %s", exc)
    return result
