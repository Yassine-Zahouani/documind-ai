"""Catégories de documents et champs attendus pour chacune."""

CATEGORIES: dict[str, dict] = {
    "facture": {
        "label": "Facture",
        "fields": {
            "numero_facture": "Numéro / référence de la facture",
            "date_facture": "Date d'émission (AAAA-MM-JJ)",
            "date_echeance": "Date d'échéance (AAAA-MM-JJ)",
            "fournisseur": "Nom de l'émetteur / fournisseur",
            "client": "Nom du client facturé",
            "montant_ht": "Montant hors taxes (nombre)",
            "montant_tva": "Montant de la TVA (nombre)",
            "montant_ttc": "Montant total TTC (nombre)",
            "devise": "Devise (EUR, MAD, USD...)",
            "identifiant_fiscal": "SIRET / ICE / n° TVA de l'émetteur",
        },
    },
    "attestation": {
        "label": "Attestation",
        "fields": {
            "type_attestation": "Nature de l'attestation (travail, scolarité, domicile...)",
            "beneficiaire": "Nom de la personne concernée",
            "organisme": "Organisme émetteur",
            "signataire": "Nom du signataire",
            "date_emission": "Date d'émission (AAAA-MM-JJ)",
            "lieu": "Lieu d'émission",
            "reference": "Référence / numéro",
        },
    },
    "formulaire": {
        "label": "Formulaire",
        "fields": {
            "titre_formulaire": "Titre / objet du formulaire",
            "nom": "Nom du demandeur",
            "prenom": "Prénom du demandeur",
            "date_naissance": "Date de naissance (AAAA-MM-JJ)",
            "adresse": "Adresse postale",
            "email": "Adresse e-mail",
            "telephone": "Numéro de téléphone",
            "date_formulaire": "Date de remplissage / signature (AAAA-MM-JJ)",
            "reference": "Numéro de dossier / référence",
        },
    },
    "contrat": {
        "label": "Contrat",
        "fields": {
            "type_contrat": "Type de contrat (travail, prestation, bail...)",
            "partie_1": "Première partie",
            "partie_2": "Seconde partie",
            "date_signature": "Date de signature (AAAA-MM-JJ)",
            "date_debut": "Date de prise d'effet (AAAA-MM-JJ)",
            "duree": "Durée du contrat",
            "montant": "Montant / rémunération (nombre)",
            "reference": "Référence du contrat",
        },
    },
    "autre": {
        "label": "Autre",
        "fields": {
            "titre": "Titre ou objet principal",
            "dates": "Dates trouvées",
            "montants": "Montants trouvés",
            "emails": "Adresses e-mail",
            "references": "Références / numéros",
        },
    },
}

DOC_TYPES = list(CATEGORIES)


def fields_for(doc_type: str) -> dict[str, str]:
    return CATEGORIES.get(doc_type, CATEGORIES["autre"])["fields"]
