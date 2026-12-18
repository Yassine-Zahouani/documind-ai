"""Générateur de documents synthétiques annotés (texte + vérité terrain).

Sert à : (1) entraîner le classifieur, (2) produire des PDF/images de démonstration,
(3) évaluer quantitativement l'extraction (on connaît les valeurs attendues).
"""

from __future__ import annotations

import random
from datetime import date, timedelta

FIRST = [
    "Yassine",
    "Salma",
    "Karim",
    "Fatima",
    "Youssef",
    "Imane",
    "Mehdi",
    "Nadia",
    "Omar",
    "Leila",
    "Julien",
    "Claire",
    "Thomas",
    "Sophie",
    "Hamza",
    "Sara",
    "Adam",
    "Ines",
    "Rachid",
    "Amina",
]
LAST = [
    "El Amrani",
    "Benali",
    "Martin",
    "Dubois",
    "Tazi",
    "Alaoui",
    "Bernard",
    "Chraibi",
    "Lefèvre",
    "Idrissi",
    "Moreau",
    "Bennani",
    "Laurent",
    "Ouazzani",
    "Garcia",
    "Fassi",
]
COMPANIES = [
    "TechNova SARL",
    "Atlas Distribution SA",
    "Maghreb Services",
    "Société Générale d'Études",
    "Bureau Plus",
    "Cloudify SAS",
    "Imprimerie Al Andalous",
    "Green Energy Maroc",
    "Datalink Solutions",
    "Optima Conseil",
    "Café Central SARL",
    "Transports Rapides",
]
SCHOOLS = [
    "Université Hassan II",
    "École Nationale Supérieure d'Informatique",
    "Lycée Victor Hugo",
    "Faculté des Sciences de Rabat",
    "Institut Supérieur de Gestion",
]
CITIES = ["Casablanca", "Rabat", "Marrakech", "Fès", "Tanger", "Paris", "Lyon", "Agadir"]
STREETS = ["rue des Lilas", "avenue Mohammed V", "boulevard Zerktouni", "rue de la Paix", "avenue Hassan II"]
ITEMS = [
    "Licence logicielle",
    "Maintenance serveur",
    "Ramette papier A4",
    "Prestation de conseil",
    "Formation Python",
    "Écran 27 pouces",
    "Abonnement cloud",
    "Cartouche d'encre",
    "Audit sécurité",
]
FORMS = [
    "Formulaire d'inscription",
    "Demande de bourse",
    "Fiche de renseignements",
    "Formulaire de demande de carte",
    "Demande d'adhésion",
    "Formulaire de réclamation",
]
ATTEST = [
    ("travail", "ATTESTATION DE TRAVAIL"),
    ("scolarité", "ATTESTATION DE SCOLARITÉ"),
    ("domicile", "ATTESTATION DE DOMICILE"),
    ("stage", "ATTESTATION DE STAGE"),
    ("salaire", "ATTESTATION DE SALAIRE"),
]
CONTRACTS = [
    ("travail", "CONTRAT DE TRAVAIL À DURÉE INDÉTERMINÉE"),
    ("prestation", "CONTRAT DE PRESTATION DE SERVICES"),
    ("bail", "CONTRAT DE BAIL D'HABITATION"),
    ("stage", "CONVENTION DE STAGE"),
]
MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def _person(r):
    return f"{r.choice(FIRST)} {r.choice(LAST)}"


def _date(r, start=2023, end=2026):
    d0 = date(start, 1, 1)
    return d0 + timedelta(days=r.randint(0, (date(end, 12, 31) - d0).days))


def _fmt_date(r, d: date) -> str:
    style = r.randint(0, 2)
    if style == 0:
        return d.strftime("%d/%m/%Y")
    if style == 1:
        return d.strftime("%d-%m-%Y")
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def _fmt_amount(r, x: float) -> str:
    s = f"{x:,.2f}"  # 1,234.56
    if r.random() < 0.7:  # format français 1 234,56
        s = s.replace(",", " ").replace(".", ",")
    return s


def _ref(r, prefix):
    return f"{prefix}-{r.randint(2023, 2026)}-{r.randint(100, 99999):05d}"


def _address(r):
    return f"{r.randint(1, 250)} {r.choice(STREETS)}, {r.choice(CITIES)}"


def gen_facture(r):
    supplier, client = r.choice(COMPANIES), r.choice(COMPANIES + [_person(r)])
    num = _ref(r, r.choice(["FAC", "F", "INV"]))
    d = _date(r)
    due = d + timedelta(days=r.choice([15, 30, 45, 60]))
    cur = r.choice(["EUR", "MAD"])
    sym = "€" if cur == "EUR" else "MAD"
    lines, ht = [], 0.0
    for _ in range(r.randint(1, 4)):
        q, pu = r.randint(1, 10), round(r.uniform(20, 2500), 2)
        ht += q * pu
        lines.append(f"{r.choice(ITEMS):<28} {q:>3}  {_fmt_amount(r, pu):>12} {sym}  {_fmt_amount(r, q*pu):>12} {sym}")
    ht = round(ht, 2)
    rate = r.choice([0.20, 0.20, 0.10, 0.14])
    tva = round(ht * rate, 2)
    ttc = round(ht + tva, 2)
    fiscal = f"ICE : {r.randint(10**14, 10**15-1)}" if cur == "MAD" else f"SIRET : {r.randint(10**13, 10**14-1)}"
    text = f"""{supplier}
{_address(r)}
{fiscal}

{r.choice(['FACTURE', 'Facture', 'FACTURE CLIENT'])}
{r.choice(['Facture N°', 'N° facture', 'Facture n°'])} : {num}
Date de facturation : {_fmt_date(r, d)}
Date d'échéance : {_fmt_date(r, due)}

Client : {client}
{_address(r)}

Désignation                   Qté   Prix unitaire        Total
{chr(10).join(lines)}

Total HT : {_fmt_amount(r, ht)} {sym}
TVA ({int(rate*100)}%) : {_fmt_amount(r, tva)} {sym}
Total TTC : {_fmt_amount(r, ttc)} {sym}

Conditions de paiement : virement bancaire à {r.choice([15, 30, 45])} jours.
Merci pour votre confiance."""
    fields = {
        "numero_facture": num,
        "date_facture": d.isoformat(),
        "date_echeance": due.isoformat(),
        "fournisseur": supplier,
        "client": client,
        "montant_ht": ht,
        "montant_tva": tva,
        "montant_ttc": ttc,
        "devise": cur,
        "identifiant_fiscal": fiscal.split(": ")[1],
    }
    return text, fields


def gen_attestation(r):
    kind, title = r.choice(ATTEST)
    person, signer = _person(r), _person(r)
    org = r.choice(SCHOOLS) if kind == "scolarité" else r.choice(COMPANIES)
    city, d, ref = r.choice(CITIES), _date(r), _ref(r, "ATT")
    body = {
        "travail": f"est employé(e) au sein de notre société en qualité de {r.choice(['développeur', 'comptable', 'technicien', 'chargé de clientèle'])} depuis le {_fmt_date(r, _date(r, 2015, 2022))}.",
        "scolarité": f"est régulièrement inscrit(e) en {r.choice(['1ère', '2ème', '3ème'])} année {r.choice(['Licence', 'Master', 'Cycle ingénieur'])} pour l'année universitaire 2025-2026.",
        "domicile": f"réside à l'adresse suivante : {_address(r)}.",
        "stage": f"a effectué un stage au sein de notre organisme du {_fmt_date(r, _date(r))} au {_fmt_date(r, _date(r))}.",
        "salaire": f"perçoit un salaire mensuel brut de {_fmt_amount(r, r.uniform(4000, 30000))} MAD.",
    }[kind]
    text = f"""{org}
{_address(r)}
Réf : {ref}

{title}

Je soussigné(e), {signer}, {r.choice(['Directeur des Ressources Humaines', 'Directeur', 'Responsable administratif', 'Gérant'])} de {org},
atteste par la présente que M./Mme {person} {body}

La présente attestation est délivrée à l'intéressé(e) sur sa demande pour servir et valoir ce que de droit.

Fait à {city}, le {_fmt_date(r, d)}

Signature et cachet
{signer}"""
    fields = {
        "type_attestation": kind,
        "beneficiaire": person,
        "organisme": org,
        "signataire": signer,
        "date_emission": d.isoformat(),
        "lieu": city,
        "reference": ref,
    }
    return text, fields


def gen_formulaire(r):
    title = r.choice(FORMS)
    first, last = r.choice(FIRST), r.choice(LAST)
    birth, d = _date(r, 1970, 2005), _date(r)
    email = f"{first.lower()}.{last.lower().replace(' ', '')}@{r.choice(['gmail.com', 'outlook.fr', 'yahoo.fr'])}"
    phone = f"+212 6{r.randint(10, 99)} {r.randint(10, 99)} {r.randint(10, 99)} {r.randint(10, 99)}"
    addr, ref = _address(r), _ref(r, "DOS")
    text = f"""{title.upper()}
N° de dossier : {ref}

Veuillez remplir ce formulaire en lettres capitales.

Nom : {last}
Prénom : {first}
Date de naissance : {_fmt_date(r, birth)}
Adresse : {addr}
Email : {email}
Téléphone : {phone}
Situation : [{r.choice(['X', ' '])}] Étudiant  [{r.choice(['X', ' '])}] Salarié  [ ] Autre

Pièces jointes : copie CIN, photo d'identité
Je certifie l'exactitude des informations ci-dessus.

Date : {_fmt_date(r, d)}          Signature du demandeur"""
    fields = {
        "titre_formulaire": title,
        "nom": last,
        "prenom": first,
        "date_naissance": birth.isoformat(),
        "adresse": addr,
        "email": email,
        "telephone": phone,
        "date_formulaire": d.isoformat(),
        "reference": ref,
    }
    return text, fields


def gen_contrat(r):
    kind, title = r.choice(CONTRACTS)
    p1, p2 = r.choice(COMPANIES), _person(r) if kind in ("travail", "stage", "bail") else r.choice(COMPANIES)
    sign, start = _date(r), _date(r)
    dur = r.choice(["12 mois", "24 mois", "6 mois", "durée indéterminée", "3 ans"])
    amount = round(r.uniform(3000, 50000), 2)
    ref = _ref(r, "CTR")
    text = f"""{title}
Référence : {ref}

ENTRE LES SOUSSIGNÉS :
{p1}, dont le siège est situé {_address(r)}, ci-après dénommé « la Première Partie »,
ET
{p2}, demeurant {_address(r)}, ci-après dénommé « la Seconde Partie ».

IL A ÉTÉ CONVENU CE QUI SUIT :

Article 1 – Objet
Le présent contrat a pour objet de définir les conditions de la collaboration entre les parties.

Article 2 – Durée
Le contrat est conclu pour une {dur if dur.startswith('durée') else 'durée de ' + dur} et prend effet à compter du {_fmt_date(r, start)}.

Article 3 – Rémunération
En contrepartie, une somme de {_fmt_amount(r, amount)} MAD sera versée selon les modalités convenues.

Article 4 – Résiliation
Chaque partie peut résilier le présent contrat moyennant un préavis d'un mois.

Fait en deux exemplaires à {r.choice(CITIES)}, le {_fmt_date(r, sign)}

Lu et approuvé — Signatures des parties"""
    fields = {
        "type_contrat": kind,
        "partie_1": p1,
        "partie_2": p2,
        "date_signature": sign.isoformat(),
        "date_debut": start.isoformat(),
        "duree": dur,
        "montant": amount,
        "reference": ref,
    }
    return text, fields


def gen_autre(r):
    templates = [
        f"""Compte rendu de réunion
Date : {_fmt_date(r, _date(r))}
Participants : {_person(r)}, {_person(r)}, {_person(r)}
Ordre du jour : point d'avancement du projet, planning, questions diverses.
Décisions : la prochaine réunion est fixée à la semaine prochaine.""",
        f"""Bonjour {_person(r)},
Suite à notre échange téléphonique, je vous transmets les éléments demandés.
Je reste à votre disposition pour tout complément d'information.
Cordialement,
{_person(r)} — {r.choice(COMPANIES)}""",
        f"""Note de service
Objet : fermeture exceptionnelle des locaux
Les bureaux de {r.choice(CITIES)} seront fermés le {_fmt_date(r, _date(r))} pour travaux de maintenance.
La Direction""",
        f"""Menu du restaurant {r.choice(['Le Jardin', 'Chez Omar', 'La Table'])}
Entrée : salade marocaine
Plat : tajine de poulet aux olives
Dessert : cornes de gazelle""",
        f"""Article : l'intelligence artificielle dans les entreprises
Publié le {_fmt_date(r, _date(r))} par {_person(r)}
De plus en plus d'organisations adoptent des outils d'automatisation pour gagner en productivité.""",
    ]
    return r.choice(templates), {}


GENERATORS = {
    "facture": gen_facture,
    "attestation": gen_attestation,
    "formulaire": gen_formulaire,
    "contrat": gen_contrat,
    "autre": gen_autre,
}

OCR_CONFUSIONS = {"o": "0", "l": "1", "e": "c", "a": "à", "i": "l", "m": "rn", "S": "5"}


def add_ocr_noise(text: str, r: random.Random, rate: float = 0.02) -> str:
    """Simule des erreurs OCR (substitutions de caractères proches)."""
    out = []
    for ch in text:
        if ch in OCR_CONFUSIONS and r.random() < rate:
            out.append(OCR_CONFUSIONS[ch])
        else:
            out.append(ch)
    return "".join(out)


def generate_dataset(n_per_class: int = 60, seed: int = 42, noise: float = 0.0) -> list[dict]:
    r = random.Random(seed)
    rows = []
    for label, gen in GENERATORS.items():
        for _ in range(n_per_class):
            text, fields = gen(r)
            if noise:
                text = add_ocr_noise(text, r, noise)
            rows.append({"text": text, "label": label, "fields": fields})
    r.shuffle(rows)
    return rows
