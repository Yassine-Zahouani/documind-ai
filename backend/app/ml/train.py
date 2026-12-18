"""Entraînement continu (CT) du classifieur de documents, suivi avec MLflow.

Plusieurs modèles candidats sont entraînés sur le corpus synthétique annoté, puis comparés sur un
jeu de validation indépendant (autre graine aléatoire, bruit OCR plus fort). Chaque candidat est une
« run » MLflow (hyperparamètres, métriques, modèle). Le meilleur selon le F1 macro est évalué une
dernière fois sur un jeu de test jamais vu ; s'il atteint le seuil, il est sauvegardé et devient le
modèle chargé par l'API.

Usage :
    python -m backend.app.ml.train                 # seuil F1 0,90, modèle -> backend/app/ml/classifier.joblib
    python -m backend.app.ml.train --min-f1 0.95
    mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5000
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, log_loss
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from ..config import settings
from ..services.classifier import normalize
from .synthetic import generate_dataset

EXPERIMENT = "DocuMind-Classifier"
REGISTERED_MODEL = "documind-classifier"
DEFAULT_MIN_F1 = 0.90


# ------------------------------------------------------------------ données
def _fragments(rows: list[dict], n_words: int, seed: int) -> list[dict]:
    """Extraits de n mots pris au hasard : simule un scan partiel ou une page tronquée."""
    rnd = random.Random(seed)
    out = []
    for r in rows:
        words = r["text"].split()
        start = rnd.randint(0, max(0, len(words) - n_words))
        out.append({"text": " ".join(words[start : start + n_words]), "label": r["label"]})
    return out


def load_datasets() -> dict[str, tuple[list[str], list[str]]]:
    """Trois jeux disjoints, générés avec des graines différentes.

    train : 80 docs/classe propres + 40 docs/classe avec 4 % de bruit OCR
    val   : 40 docs/classe complets (8 % de bruit) + 40 fragments/classe de 12 mots -> sélection du modèle
    test  : 40 docs/classe complets (12 % de bruit) + 40 fragments/classe de 15 mots -> évaluation finale

    Les documents complets sont faciles à séparer ; les fragments départagent réellement les modèles.
    """
    parts = {
        "train": generate_dataset(n_per_class=80, seed=7) + generate_dataset(n_per_class=40, seed=8, noise=0.04),
        "val": generate_dataset(n_per_class=40, seed=101, noise=0.08)
        + _fragments(generate_dataset(n_per_class=40, seed=102, noise=0.08), 12, seed=1),
        "test": generate_dataset(n_per_class=40, seed=201, noise=0.12)
        + _fragments(generate_dataset(n_per_class=40, seed=202, noise=0.12), 15, seed=2),
    }
    return {k: ([r["text"] for r in rows], [r["label"] for r in rows]) for k, rows in parts.items()}


# ------------------------------------------------------------------ modèles candidats
def _word_tfidf(**kw) -> TfidfVectorizer:
    return TfidfVectorizer(preprocessor=normalize, ngram_range=(1, 2), min_df=2, sublinear_tf=True, **kw)


def _char_tfidf() -> TfidfVectorizer:
    return TfidfVectorizer(
        preprocessor=normalize, analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True, max_features=30000
    )


def candidates() -> dict[str, tuple[Pipeline, dict]]:
    """Nom -> (pipeline scikit-learn, hyperparamètres résumés pour MLflow).

    Tous les modèles exposent predict_proba : l'API s'en sert comme score de confiance.
    """
    words_chars = lambda: FeatureUnion([("word", _word_tfidf()), ("char", _char_tfidf())])  # noqa: E731
    return {
        "LogisticRegression": (
            Pipeline([("features", words_chars()), ("clf", LogisticRegression(C=5.0, max_iter=2000, random_state=42))]),
            {"features": "tfidf mots(1-2) + caracteres(3-5)", "C": 5.0, "max_iter": 2000},
        ),
        "LinearSVC_calibrated": (
            Pipeline(
                [("features", words_chars()), ("clf", CalibratedClassifierCV(LinearSVC(C=1.0, random_state=42), cv=3))]
            ),
            {"features": "tfidf mots(1-2) + caracteres(3-5)", "C": 1.0, "calibration_cv": 3},
        ),
        "ComplementNB": (
            Pipeline([("features", _word_tfidf()), ("clf", ComplementNB(alpha=0.3))]),
            {"features": "tfidf mots(1-2)", "alpha": 0.3},
        ),
        "RandomForest": (
            Pipeline(
                [
                    ("features", _word_tfidf(max_features=5000)),
                    ("clf", RandomForestClassifier(n_estimators=200, random_state=42, n_jobs=-1)),
                ]
            ),
            {"features": "tfidf mots(1-2), 5000 max", "n_estimators": 200},
        ),
    }


# ------------------------------------------------------------------ évaluation
def evaluate(model: Pipeline, texts: list[str], labels: list[str]) -> dict:
    t0 = time.perf_counter()
    pred = model.predict(texts)
    elapsed = time.perf_counter() - t0
    proba = model.predict_proba(texts)
    return {
        "accuracy": accuracy_score(labels, pred),
        "f1_macro": f1_score(labels, pred, average="macro"),
        # qualité des probabilités : l'API s'en sert comme score de confiance (seuil de revue / repli LLM)
        "log_loss": log_loss(labels, proba, labels=model.classes_),
        "predict_ms_per_doc": elapsed * 1000 / len(texts),
        "_pred": pred,
    }


def _model_size_kb(model: Pipeline) -> float:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "m.joblib"
        joblib.dump(model, p)
        return p.stat().st_size / 1024


def _trusted_types(model: Pipeline) -> list[str]:
    """Types à déclarer « de confiance » pour la sérialisation skops utilisée par MLflow.

    skops refuse par défaut les types qu'il ne connaît pas (ici le prétraitement maison et les
    calibrateurs internes de scikit-learn). Ces modèles sortent de notre propre entraînement : on
    les autorise explicitement, modèle par modèle.
    """
    import skops.io

    return skops.io.get_untrusted_types(data=skops.io.dumps(model))


# ------------------------------------------------------------------ entraînement
def train(min_f1: float = DEFAULT_MIN_F1, output: str | None = None, register: bool = True) -> dict:
    import mlflow
    import mlflow.sklearn

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment(EXPERIMENT)

    data = load_datasets()
    (x_train, y_train), (x_val, y_val), (x_test, y_test) = data["train"], data["val"], data["test"]
    print(f"Données : {len(x_train)} train / {len(x_val)} validation / {len(x_test)} test")

    results = []
    for name, (model, params) in candidates().items():
        with mlflow.start_run(run_name=name) as run:
            t0 = time.perf_counter()
            model.fit(x_train, y_train)
            train_s = time.perf_counter() - t0
            m = evaluate(model, x_val, y_val)

            mlflow.log_param("model_type", name)
            mlflow.log_params(params)
            mlflow.log_params({"n_train": len(x_train), "n_val": len(x_val), "sklearn": sklearn.__version__})
            mlflow.log_metrics(
                {
                    "val_accuracy": m["accuracy"],
                    "val_f1_macro": m["f1_macro"],
                    "val_log_loss": m["log_loss"],
                    "train_seconds": train_s,
                    "predict_ms_per_doc": m["predict_ms_per_doc"],
                    "model_size_kb": _model_size_kb(model),
                }
            )
            mlflow.sklearn.log_model(model, name="model", skops_trusted_types=_trusted_types(model))
            print(f"  {name:<22} F1 val = {m['f1_macro']:.4f}  log-loss = {m['log_loss']:.3f}  ({train_s:.1f} s)")
            results.append({"name": name, "model": model, "run_id": run.info.run_id, **m})

    # meilleur F1 macro ; à égalité, les probabilités les mieux calibrées (log-loss la plus basse)
    best = max(results, key=lambda r: (round(r["f1_macro"], 3), -r["log_loss"]))
    test = evaluate(best["model"], x_test, y_test)
    labels = sorted(set(y_test))
    report = {
        "model": best["name"],
        "run_id": best["run_id"],
        "val_f1_macro": round(best["f1_macro"], 4),
        "test_f1_macro": round(test["f1_macro"], 4),
        "test_accuracy": round(test["accuracy"], 4),
        "min_f1": min_f1,
        "labels": labels,
        "confusion_matrix_test": confusion_matrix(y_test, test["_pred"], labels=labels).tolist(),
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": os.getenv("GITHUB_SHA", "local"),
        "sklearn": sklearn.__version__,
        "python": platform.python_version(),
    }

    with mlflow.start_run(run_id=best["run_id"]):
        mlflow.set_tag("selected", "true")
        mlflow.log_metrics(
            {"test_f1_macro": test["f1_macro"], "test_accuracy": test["accuracy"], "test_log_loss": test["log_loss"]}
        )
        mlflow.log_dict(report, "selection_report.json")
        mlflow.log_text(classification_report(y_test, test["_pred"], digits=4), "classification_report_test.txt")

    print(f"Meilleur modèle : {best['name']}  F1 validation = {report['val_f1_macro']}")
    print(f"Évaluation finale (test) : F1 = {report['test_f1_macro']}  accuracy = {report['test_accuracy']}")

    if test["f1_macro"] < min_f1:
        raise ValueError(f"Validation du modèle échouée : F1 test {test['f1_macro']:.4f} < seuil {min_f1}")

    out = Path(output or settings.classifier_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(best["model"], out)
    out.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Modèle validé et sauvegardé : {out}")

    if register:
        try:
            mv = mlflow.register_model(f"runs:/{best['run_id']}/model", REGISTERED_MODEL)
            print(f"Enregistré dans le Model Registry : {REGISTERED_MODEL} v{mv.version}")
        except Exception as exc:  # le registre est un bonus : ne bloque pas le pipeline
            print(f"Enregistrement dans le Model Registry ignoré : {exc}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entraîne, compare et valide le classifieur DocuMind.")
    parser.add_argument("--min-f1", type=float, default=float(os.getenv("MIN_F1", DEFAULT_MIN_F1)))
    parser.add_argument("--output", default=None, help="chemin du modèle (défaut : CLASSIFIER_PATH)")
    parser.add_argument("--no-register", action="store_true", help="ne pas utiliser le Model Registry MLflow")
    args = parser.parse_args(argv)
    try:
        train(args.min_f1, args.output, register=not args.no_register)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
