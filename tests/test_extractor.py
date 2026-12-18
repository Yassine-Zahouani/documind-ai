"""Tests unitaires de l'extraction par règles et de la normalisation."""

import pytest

from backend.app.ml.synthetic import generate_dataset
from backend.app.services.extractor import extract_rules, find_all_dates, parse_amount, parse_date


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("12/03/2025", "2025-03-12"),
        ("12-03-25", "2025-03-12"),
        ("2025-03-12", "2025-03-12"),
        ("1er mars 2025", "2025-03-01"),
        ("15 décembre 2024", "2024-12-15"),
        ("31/02/2025", None),  # date impossible
        ("pas de date", None),
        (None, None),
    ],
)
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1 234,56 €", 1234.56),
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("12 000 MAD", 12000.0),
        ("99.9", 99.9),
        ("1.500", 1500.0),
        (42, 42.0),
        ("abc", None),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


def test_find_all_dates_dedup():
    assert find_all_dates("Le 01/02/2025, puis le 2025-02-01 et le 3 mars 2025") == ["2025-02-01", "2025-03-03"]


FACTURE = """SARL Atlas Informatique
ICE : 001525874000052
FACTURE N° : FA-2025-0142
Date : 14/02/2025
Échéance : 16/03/2025
Client : Société Nour Distribution

Total HT : 10 000,00 MAD
TVA (20 %) : 2 000,00 MAD
Total TTC : 12 000,00 MAD
"""


def test_extract_facture():
    d = extract_rules(FACTURE, "facture")
    assert d["numero_facture"] == "FA-2025-0142"
    assert d["date_facture"] == "2025-02-14"
    assert d["date_echeance"] == "2025-03-16"
    assert d["client"] == "Société Nour Distribution"
    assert d["montant_ht"] == 10000.0
    assert d["montant_tva"] == 2000.0
    assert d["montant_ttc"] == 12000.0
    assert d["devise"] == "MAD"
    assert d["identifiant_fiscal"] == "001525874000052"


def test_extract_formulaire_contacts():
    text = "FORMULAIRE D'INSCRIPTION\nNom : Alami\nPrénom : Sara\nEmail : sara.alami@mail.ma\nTél : 06 12 34 56 78\n"
    d = extract_rules(text, "formulaire")
    assert d["nom"] == "Alami"
    assert d["prenom"] == "Sara"
    assert d["email"] == "sara.alami@mail.ma"
    assert d["telephone"] == "06 12 34 56 78"


@pytest.mark.parametrize("label", ["facture", "attestation", "formulaire", "contrat"])
def test_rules_on_clean_synthetic(label):
    """Sur des documents propres du gabarit synthétique, les règles doivent tout retrouver."""
    rows = [r for r in generate_dataset(n_per_class=5, seed=2024) if r["label"] == label]
    from backend.app.services.categories import fields_for

    for r in rows:
        pred = extract_rules(r["text"], label)
        assert set(pred) == set(fields_for(label))
        for k, v in r["fields"].items():
            p = pred.get(k)
            if isinstance(v, (int, float)):
                assert p == pytest.approx(v, abs=0.01), k
            else:
                assert str(p).lower() == str(v).lower(), k
