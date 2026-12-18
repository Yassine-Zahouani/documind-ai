# 📄 DocuMind AI — Numérisation et analyse intelligente de documents

Application qui transforme des documents non structurés (PDF natifs, PDF scannés, photos/scans)
en **données structurées vérifiées** : OCR → classification du type de document → extraction des
champs propres à ce type → vérification humaine → export CSV/JSON, avec historique complet.

## 🎯 Problématique et utilisateurs

Les organisations (PME, services administratifs, cabinets comptables, scolarité, RH) reçoivent
quotidiennement factures, attestations, formulaires et contrats sur papier ou en PDF. La saisie
manuelle de ces informations est lente, répétitive et source d'erreurs.

| Utilisateur | Besoin |
|---|---|
| Agent administratif / comptable | Importer des lots de documents et récupérer les données sans ressaisie |
| Vérificateur | Contrôler rapidement les champs extraits, corriger, valider |
| Responsable | Suivre les volumes, la qualité de l'extraction, recevoir un rapport |

## ⚙️ Fonctionnalités

| Fonctionnalité | Implémentation |
|---|---|
| 📤 Import | PDF, PNG/JPG/TIFF/BMP/WebP, TXT — plusieurs fichiers à la fois (Streamlit + `POST /api/documents/upload`) |
| 🔎 OCR | Couche texte native du PDF (`pdfplumber`) ; sinon rendu 300 dpi (`pypdfium2`) + débruitage + **Tesseract** |
| 🧠 Classification | TF-IDF (mots + n-grammes de caractères, robuste aux fautes OCR) + régression logistique ; **LLM** (Groq ou Gemini) en arbitre si la confiance est faible |
| 📋 Extraction | Règles (regex + libellés, normalisation dates ISO / montants) **fusionnées** avec une extraction **LLM** contrainte par JSON Schema |
| ✏️ Vérification | Document original et texte OCR côte à côte, formulaire éditable, changement de type, validation ; chaque correction est tracée |
| 📊 Export | CSV (compatible Excel) ou JSON, filtrable par type / statut |
| 🗂️ Historique | Liste filtrable + recherche plein texte, ré-analyse, suppression |
| 📈 Tableau de bord | Volumes, confiance moyenne, temps de traitement, **précision mesurée à partir des corrections** |
| 🔁 Automatisation n8n | Ingestion par webhook, alertes de revue, archivage, rapport quotidien |

Catégories gérées : **facture, attestation, formulaire, contrat, autre**
(champs définis dans [`backend/app/services/categories.py`](backend/app/services/categories.py)).

## 🏗️ Architecture

```mermaid
flowchart LR
    U[Utilisateur] --> S[Streamlit<br/>frontend/app.py]
    S -- REST --> A[FastAPI<br/>backend/app]
    N[n8n] -- webhook ingestion / stats / export --> A
    A -- événements --> N
    A --> O[OCR<br/>pdfplumber · Tesseract]
    A --> C[Classifieur<br/>TF-IDF + LogReg]
    A --> X[Extraction<br/>règles + LLM]
    C -. confiance faible .-> L[(LLM : Groq / Gemini)]
    X -.-> L
    A --> P[(PostgreSQL<br/>documents · corrections)]
```

Pipeline d'un document :

1. **OCR** (`services/ocr.py`) — texte natif si le PDF en a une couche (≥ 40 caractères), sinon OCR page par page.
2. **Classification** (`services/classifier.py`) — modèle ML ; si confiance < `LOW_CONFIDENCE_THRESHOLD` et LLM disponible, le LLM décide.
3. **Extraction** (`services/extractor.py`, `services/llm.py`) — règles toujours exécutées ; le LLM (si activé) renvoie un JSON validé par schéma ; fusion : le LLM prime, les règles comblent ses trous.
4. **Stockage** (`models.py`) — texte brut, type, confiance, données extraites **et** corrigées, journal des corrections.
5. **Notification** (`services/notifier.py`) — événement `document.processed` / `document.needs_review` / `document.validated` vers n8n.

Le LLM est **optionnel** : sans clé API, l'application reste entièrement fonctionnelle (ML + règles).
Cela permet de mesurer l'apport réel du LLM (voir [Expérimentations](#-expérimentations)).

### Structure du dépôt

```
backend/app/
  main.py              point d'entrée FastAPI
  config.py            configuration (.env)
  models.py            tables documents / corrections (SQLAlchemy)
  routers/             documents.py (CRUD, upload, corrections) · misc.py (export, stats, analyze, health)
  services/            ocr · classifier · extractor · llm · pipeline · exporter · notifier · categories
  ml/synthetic.py      générateur de corpus annoté (entraînement + évaluation)
  ml/train.py          entraînement suivi par MLflow, sélection et validation du modèle
  monitoring.py        métriques Prometheus exposées sur /metrics
frontend/app.py        interface Streamlit (5 pages)
n8n/workflows/         3 workflows importables
tests/                 tests Pytest (API, pipeline, extraction, LLM, MLOps)
performance/           test de charge JMeter + vérification des seuils
monitoring/            Prometheus + Grafana (tableau de bord et alertes)
.github/workflows/     pipeline CI/CD (qualité, tests, SonarQube, entraînement, performance, Azure)
docs/                  rapport d'expérimentation, guide n8n, chaîne MLOps
```

## 🚀 Installation

### Option A — Docker (tout-en-un)

```bash
cp .env.example .env          # ajouter GROQ_API_KEY ou GEMINI_API_KEY pour activer le LLM (facultatif)
docker compose up --build
```

- Interface : http://localhost:8501
- API + documentation Swagger : http://localhost:8000/docs
- n8n : http://localhost:5678

### Option B — Local (Windows / Linux / macOS)

Prérequis : Python 3.11+, [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) avec le pack
**français** (`fra.traineddata`), PostgreSQL.

```bash
python -m venv .venv && .venv\Scripts\activate     # Linux/macOS : source .venv/bin/activate
pip install -r requirements-dev.txt                  # API + interface + outils (MLflow, tests, qualité)
cp .env.example .env
```

Créer la base (une fois, avec le compte administrateur `postgres`) :

```sql
-- psql -U postgres -h localhost   (Windows : "C:\Program Files\PostgreSQL\18\bin\psql.exe")
CREATE ROLE documind WITH LOGIN PASSWORD 'documind';
CREATE DATABASE documind OWNER documind ENCODING 'UTF8' TEMPLATE template0;
```

Les tables sont créées par l'API à son premier démarrage.

Lancer les deux services (deux terminaux, depuis la racine du projet) :

```bash
uvicorn backend.app.main:app --reload --port 8000
streamlit run frontend/app.py
```

> Test rapide sans PostgreSQL : `DATABASE_URL=sqlite:///./documind.db` dans `.env`.

### Activer le LLM (Groq ou Gemini, offres gratuites)

| `LLM_PROVIDER` | Clé gratuite | Variable | Modèle par défaut |
|---|---|---|---|
| `groq` (recommandé : rapide, quota plus large) | [console.groq.com/keys](https://console.groq.com/keys) | `GROQ_API_KEY` | `openai/gpt-oss-20b` |
| `gemini` | [Google AI Studio](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` (ou `GOOGLE_API_KEY`) | `gemini-3.5-flash-lite` |

Exemple de `.env` :

```
LLM_PROVIDER=groq
GROQ_API_KEY=votre_cle
```

`LLM_MODEL` permet de choisir un autre modèle du fournisseur ; `LLM_RPM` espace les appels pour
respecter un quota (15 pour l'offre gratuite Gemini). Les deux fournisseurs sont appelés via leur SDK
officiel (`groq`, `google-genai`) avec une **sortie contrainte par JSON Schema** : le JSON renvoyé
contient exactement les champs attendus ; température 0 pour des extractions stables. Une erreur 429
(quota) est réessayée après le délai indiqué par le fournisseur ; toute autre erreur, ou une réponse
vide, fait replier le pipeline sur ML + règles.

## 🔌 API REST (extrait)

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/api/documents/upload?use_llm=` | Importer et analyser un ou plusieurs fichiers |
| GET | `/api/documents?doc_type=&status=&q=` | Historique filtrable |
| GET | `/api/documents/{id}` · `/file` | Détail · fichier original |
| PUT | `/api/documents/{id}` | Corriger des champs / le type, valider |
| POST | `/api/documents/{id}/reprocess` | Ré-analyser |
| DELETE | `/api/documents/{id}` | Supprimer |
| GET | `/api/export?fmt=csv\|json` | Exporter |
| GET | `/api/stats` | Indicateurs du tableau de bord |
| POST | `/api/analyze` | Analyser un texte brut sans le stocker |

Documentation interactive complète : `/docs`.

## 🔁 Automatisation n8n

| Workflow | Déclencheur | Action |
|---|---|---|
| `01_ingestion_webhook` | Webhook `POST /webhook/documind-ingest` (fichier) | Envoie à l'API, route selon la confiance (auto / revue) |
| `02_alertes_revue` | Webhook `documind-events` (émis par l'API) | E-mail si revue nécessaire, sinon archivage JSON de l'événement |
| `03_rapport_quotidien` | Cron 18 h, jours ouvrés | Statistiques + export CSV des validés, rapport par e-mail |

Import et configuration : [docs/n8n.md](docs/n8n.md).

## ♻️ MLOps : CI/CD, entraînement continu et monitoring

Chaque push sur `main` déclenche GitHub Actions : Ruff + Black, Pytest (couverture 91 %), SonarQube Cloud,
réentraînement MLflow avec sélection du meilleur modèle (seuil F1 0,90), test de charge JMeter
(P95 ≤ 500 ms), puis déploiement sur Azure App Service. Prometheus et Grafana surveillent l'API en production.

API en production : https://documind-ai.azurewebsites.net/docs · Détails : **[docs/MLOPS.md](docs/MLOPS.md)**.

## 🧪 Expérimentations

Résultats principaux (champs exacts ; classification entre parenthèses quand elle diffère de 100 %) :

| Source | ML + règles | + Gemini | + Groq |
|---|---|---|---|
| PDF natif | **100 %** | 97 % | 98 % |
| Scan bonne qualité | 88 % | 93 % | **97 %** |
| Scan qualité moyenne | 88 % | 90 % | **97 %** |
| Scan mauvaise qualité | 78 % | **91 %** | 88 % |
| Documents réalistes hors gabarit | 67 % (classif. 75 %) | **86 %** (classif. 100 %) | 84 % (classif. 100 %) |

Analyse détaillée, effet du prétraitement OCR et limites : **[docs/RAPPORT.md](docs/RAPPORT.md)**.
