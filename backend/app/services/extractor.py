"""Extraction d'informations par règles (expressions régulières + libellés).

Fonctionne sans aucune dépendance externe ; sert de base et de repli au LLM.
Toutes les dates sont normalisées en ISO (AAAA-MM-JJ), les montants en float.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

MONTHS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}

NAME = r"[A-ZÀ-Ý][\w'’\-]+(?:[ \t]+[A-ZÀ-Ý][\w'’\-]+)+"
DATE_NUM = r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b"
DATE_ISO = r"\b(\d{4})-(\d{2})-(\d{2})\b"
DATE_TXT = r"\b(\d{1,2})(?:er)?\s+([A-Za-zéûÉÛ]+)\s+(\d{4})\b"
DATE_ANY = f"(?:{DATE_ISO}|{DATE_NUM}|{DATE_TXT})"
AMOUNT = r"(-?\d{1,3}(?:[   .,]\d{3})*(?:[.,]\d{1,2})?|-?\d+(?:[.,]\d{1,2})?)"
EMAIL = r"[\w.+\-]+@[\w\-]+\.[\w.\-]+"
PHONE = r"(?:\+\d{2,3}[\s.]?|0)\d(?:[\s.\-]?\d{2}){4}"


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


# ----------------------------------------------------------------- normalisation
def parse_date(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip()
    try:
        if m := re.search(DATE_ISO, s):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := re.search(DATE_NUM, s):
            d, mo, y = int(m[1]), int(m[2]), int(m[3])
            y = y + 2000 if y < 100 else y
            return date(y, mo, d).isoformat()
        if m := re.search(DATE_TXT, s):
            mo = MONTHS.get(strip_accents(m[2].lower()))
            if mo:
                return date(int(m[3]), mo, int(m[1])).isoformat()
    except ValueError:
        return None
    return None


def parse_amount(s: str | None) -> float | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = re.sub(r"[^\d,.\-]", "", s.replace(" ", "").replace(" ", "").replace(" ", ""))
    if not s:
        return None
    if "," in s and "." in s:  # le dernier séparateur est le décimal
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = f"{head.replace(',', '')}.{tail}" if len(tail) <= 2 else s.replace(",", "")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3):
        s = s.replace(".", "")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def find_all_dates(text: str) -> list[str]:
    out = []
    for m in re.finditer(DATE_ANY, text):
        d = parse_date(m.group(0))
        if d and d not in out:
            out.append(d)
    return out


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = re.sub(r"\s+", " ", v).strip(" :;,.-\t")
    return v or None


def label_value(text: str, labels: list[str], pattern: str = r"[^\n]+") -> str | None:
    """Cherche « Libellé : valeur » (insensible à la casse et aux accents)."""
    plain = strip_accents(text)
    for lab in labels:
        rx = re.compile(rf"(?im)^[ \t]*{strip_accents(lab)}[^\n:]{{0,25}}?[:#]\s*({pattern})")
        m = rx.search(plain)
        if m:  # on renvoie le texte original (avec accents) à la même position
            return _clean(text[m.start(1) : m.end(1)])
    return None


def date_after(text: str, labels: list[str]) -> str | None:
    plain = strip_accents(text)
    for lab in labels:
        m = re.search(rf"(?i){strip_accents(lab)}[^\n\d]{{0,30}}({DATE_ANY})", plain)
        if m:
            return parse_date(text[m.start(1) : m.end(1)])
    return None


def amount_after(text: str, labels: list[str]) -> float | None:
    plain = strip_accents(text)
    for lab in labels:
        m = re.search(rf"(?im){strip_accents(lab)}[^\n\d]{{0,30}}{AMOUNT}", plain)
        if m:
            return parse_amount(m.group(1))
    return None


def first_line(text: str) -> str | None:
    for line in text.splitlines():
        if len(line.strip()) > 2:
            return _clean(line)
    return None


def currency(text: str) -> str | None:
    t = text.upper()
    if "€" in text or re.search(r"\bEUR(OS?)?\b", t):
        return "EUR"
    if re.search(r"\b(MAD|DHS?|DIRHAMS?)\b", t):
        return "MAD"
    if "$" in text or re.search(r"\bUSD\b", t):
        return "USD"
    return None


# ----------------------------------------------------------------- par catégorie
def extract_facture(text: str) -> dict:
    num = label_value(
        text,
        [
            "facture n°",
            "facture no",
            "n° facture",
            "no facture",
            "numéro de facture",
            "facture n",
            "invoice no",
            "invoice #",
            "référence",
        ],
        r"[A-Z0-9][\w\-/]*",
    )
    fiscal = label_value(text, ["ice", "siret", "siren", "n° tva", "tva intracommunautaire", "if"], r"[A-Z0-9 ]{6,}")
    ttc = amount_after(text, ["total ttc", "net à payer", "montant ttc", "total à payer", "total"])
    ht = amount_after(text, ["total ht", "montant ht", "sous-total", "total hors taxe"])
    tva = amount_after(
        text, [r"tva\s*\(\d+[.,]?\d*\s*%\)", r"tva\s*\d+[.,]?\d*\s*%", "montant tva", "total tva", "tva"]
    )
    if ht is not None and ttc is not None and tva is None:
        tva = round(ttc - ht, 2)
    dates = find_all_dates(text)
    return {
        "numero_facture": num,
        "date_facture": date_after(text, ["date de facturation", "date facture", "date d'émission", "date"])
        or (dates[0] if dates else None),
        "date_echeance": date_after(text, ["échéance", "date limite de paiement", "à payer avant"]),
        "fournisseur": label_value(text, ["fournisseur", "émetteur", "vendeur"]) or first_line(text),
        "client": label_value(text, ["client", "facturé à", "destinataire", "bill to"]),
        "montant_ht": ht,
        "montant_tva": tva,
        "montant_ttc": ttc,
        "devise": currency(text),
        "identifiant_fiscal": fiscal.replace(" ", "") if fiscal else None,
    }


def extract_attestation(text: str) -> dict:
    plain = strip_accents(text)
    kind = None
    if m := re.search(r"(?i)attestation\s+(?:de\s+|d')?([a-z]+)", plain):
        kind = m.group(1).lower()
        kind = {"scolarite": "scolarité"}.get(kind, kind)
    benef = None
    if m := re.search(rf"(?:M\./Mme|Monsieur|Madame|Mme|M\.|Mlle)\s+({NAME})", text):
        benef = _clean(m.group(1))
    signer = None
    if m := re.search(rf"(?i)je\s+soussign\S*\s*,?\s*({NAME})", text):
        signer = _clean(m.group(1))
    lieu, d = None, None
    if m := re.search(rf"(?i)fait\s+à\s+([A-ZÀ-Ýa-zà-ÿ\- ]+?),?\s+le\s+({DATE_ANY})", text):
        lieu, d = _clean(m.group(1)), parse_date(m.group(2))
    org = None
    if m := re.search(r"(?i)(?:directeur|directrice|responsable|gérant|président)[^,\n]*?\sde\s+(.+?)\s*,?\s*\n", text):
        org = _clean(m.group(1))
    return {
        "type_attestation": kind,
        "beneficiaire": benef,
        "organisme": org or first_line(text),
        "signataire": signer,
        "date_emission": d or (find_all_dates(text)[-1:] or [None])[0],
        "lieu": lieu,
        "reference": label_value(text, ["réf", "référence", "n°"], r"[A-Z0-9][\w\-/]*"),
    }


def extract_formulaire(text: str) -> dict:
    email = re.search(EMAIL, text)
    phone = re.search(PHONE, text)
    return {
        "titre_formulaire": first_line(text),
        "nom": label_value(text, ["nom de famille", "nom"]),
        "prenom": label_value(text, ["prénom", "prenom"]),
        "date_naissance": date_after(text, ["date de naissance", "né le", "née le", "né(e) le"]),
        "adresse": label_value(text, ["adresse", "domicile"]),
        "email": email.group(0) if email else None,
        "telephone": _clean(phone.group(0)) if phone else None,
        "date_formulaire": date_after(text, ["date :", "fait le", "date de la demande", "le "]),
        "reference": label_value(
            text, ["n° de dossier", "numéro de dossier", "dossier n°", "référence", "réf"], r"[A-Z0-9][\w\-/]*"
        ),
    }


def extract_contrat(text: str) -> dict:
    kind = None
    t = strip_accents(text.lower())
    for k, kw in [
        ("stage", "stage"),
        ("bail", "bail"),
        ("travail", "contrat de travail"),
        ("prestation", "prestation"),
        ("vente", "vente"),
    ]:
        if kw in t:
            kind = k
            break
    p1 = p2 = None
    if m := re.search(r"(?is)entre\s+les\s+soussign\S*\s*:?\s*\n?\s*(.+?),", text):
        p1 = _clean(m.group(1))
    if m := re.search(r"(?m)^\s*ET\s*:?\s*\n\s*(.+?),", text):
        p2 = _clean(m.group(1))
    dur = None
    m = re.search(r"(?i)pour\s+une\s+dur[ée]e\s+(?:de\s+)?(\d+\s+\w+|ind[ée]termin[ée]e)", text) or re.search(
        r"(?i)dur[ée]e\s+(?:de\s+)?(\d+\s+\w+)", text
    )
    if m:
        dur = _clean(m.group(1))
        if dur and dur.lower().startswith("ind"):
            dur = "durée indéterminée"
    sign = None
    if m := re.search(rf"(?i)fait\s.*?\sle\s+({DATE_ANY})", text):
        sign = parse_date(m.group(1))
    return {
        "type_contrat": kind,
        "partie_1": p1,
        "partie_2": p2,
        "date_signature": sign,
        "date_debut": date_after(text, ["à compter du", "prend effet le", "date de début", "à partir du"]),
        "duree": dur,
        "montant": amount_after(text, ["somme de", "rémunération", "salaire", "loyer", "montant"]),
        "reference": label_value(text, ["référence", "réf", "contrat n°"], r"[A-Z0-9][\w\-/]*"),
    }


def extract_autre(text: str) -> dict:
    amounts = [parse_amount(m.group(1)) for m in re.finditer(AMOUNT + r"\s*(?:€|EUR|MAD|DH)", text)]
    return {
        "titre": first_line(text),
        "dates": find_all_dates(text),
        "montants": [a for a in amounts if a is not None],
        "emails": sorted(set(re.findall(EMAIL, text))),
        "references": sorted(set(re.findall(r"\b[A-Z]{2,5}-\d{2,4}-\d{2,6}\b", text))),
    }


EXTRACTORS = {
    "facture": extract_facture,
    "attestation": extract_attestation,
    "formulaire": extract_formulaire,
    "contrat": extract_contrat,
    "autre": extract_autre,
}


def extract_rules(text: str, doc_type: str) -> dict:
    return EXTRACTORS.get(doc_type, extract_autre)(text)
