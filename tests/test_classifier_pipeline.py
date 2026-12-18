"""Tests du classifieur ML et du pipeline d'analyse (sans LLM)."""

from backend.app.ml.synthetic import generate_dataset
from backend.app.services.categories import DOC_TYPES, fields_for
from backend.app.services.classifier import classify_ml
from backend.app.services.pipeline import analyze_text, merge


def test_classifier_on_unseen_synthetic():
    rows = generate_dataset(n_per_class=10, seed=31337, noise=0.03)
    ok = sum(classify_ml(r["text"]).doc_type == r["label"] for r in rows)
    assert ok / len(rows) >= 0.95


def test_classifier_scores_are_probabilities():
    c = classify_ml("FACTURE N° 12\nTotal TTC : 120,00 €")
    assert set(c.scores) == set(DOC_TYPES)
    assert abs(sum(c.scores.values()) - 1) < 1e-3
    assert c.doc_type == "facture"
    assert c.method == "ml"


def test_empty_text_is_autre():
    c = classify_ml("   ")
    assert c.doc_type == "autre" and c.confidence == 0.0


def test_merge_llm_overrides_rules_but_keeps_gaps():
    rules = {"a": "r", "b": "r", "c": None}
    llm = {"a": "l", "b": None, "c": ""}
    assert merge(rules, llm) == {"a": "l", "b": "r", "c": None}


def test_analyze_text_returns_all_fields():
    text = generate_dataset(n_per_class=1, seed=1)[0]["text"]
    res = analyze_text(text, use_llm=False)
    assert res.extraction_method == "rules"
    assert list(res.data) == list(fields_for(res.doc_type))
    assert 0 <= res.type_confidence <= 1
