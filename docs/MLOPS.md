# DocuMind AI — Chaîne MLOps (CI/CD, entraînement continu, monitoring)

Ce document décrit l'industrialisation de DocuMind AI : chaque `git push` sur `main` déclenche une chaîne
automatique qui vérifie le code, le teste, l'analyse, réentraîne et valide le modèle, mesure les
performances puis déploie l'API sur Azure. En production, Prometheus et Grafana surveillent l'API et le modèle.

```
git push ──► GitHub Actions
             ├─ 1. quality      Ruff + Black                      ┐ en parallèle
             ├─ 2. tests        Pytest + couverture (Tesseract)   ┘
             ├─ 3. sonarqube    analyse statique + Quality Gate
             ├─ 4. training     MLflow : 4 modèles comparés, seuil F1 ≥ 0,90
             ├─ 5. performance  JMeter : erreurs ≤ 1 %, P95 ≤ 500 ms  + paquet de déploiement
             └─ 6. deploy       Azure App Service (OIDC) + smoke tests
                                         │
                                  /metrics (Prometheus) ──► Grafana : tableau de bord + alertes
```

Un job ne démarre que si les précédents ont réussi : un code mal formaté, un test cassé, un modèle
trop faible ou une API trop lente **ne sont jamais déployés**.

---

## 1. Dépendances et outillage

| Fichier | Contenu | Utilisé par |
|---|---|---|
| `requirements.txt` | API : FastAPI, OCR, scikit-learn (version figée), LLM, Prometheus | production (Azure, image Docker backend) |
| `requirements-ui.txt` | Streamlit, pandas, plotly | interface locale, image Docker frontend |
| `requirements-dev.txt` | les deux précédents + MLflow, pytest, pytest-cov, ruff, black | développement et CI |
| `pyproject.toml` | règles Ruff / Black (120 caractères, règles E, F, I), configuration pytest et couverture | outils |

MLflow n'est **pas** installé en production : l'API n'a besoin que du fichier `classifier.joblib`.
scikit-learn est figé (`==1.7.2`) car un modèle sérialisé doit être rechargé avec la même version.

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS : source .venv/bin/activate
pip install -r requirements-dev.txt
```

## 2. Entraînement continu avec MLflow — `backend/app/ml/train.py`

**Données.** Trois jeux disjoints générés par `ml/synthetic.py` avec des graines différentes :

| Jeu | Composition | Rôle |
|---|---|---|
| train | 600 documents (dont 200 avec 4 % de bruit OCR) | apprentissage |
| validation | 200 documents complets bruités + 200 **fragments de 12 mots** | choix du modèle |
| test | 200 documents complets plus bruités + 200 fragments de 15 mots | évaluation finale, une seule fois |

Les documents complets sont trop faciles (tous les modèles obtiennent 100 %) ; les fragments simulent
un scan partiel ou une page tronquée et départagent réellement les modèles.

**Modèles candidats** (tous fournissent `predict_proba`, utilisé par l'API comme score de confiance) :
LogisticRegression, LinearSVC calibré, ComplementNB, RandomForest. Chaque candidat est une *run*
MLflow : hyperparamètres, métriques (`val_f1_macro`, `val_log_loss`, temps d'entraînement et de
prédiction, taille) et modèle sérialisé.

**Sélection.** Meilleur F1 macro sur la validation ; à égalité, la plus faible *log-loss* (probabilités
les mieux calibrées, car la confiance décide du passage en revue humaine et du repli LLM).

**Validation.** Le modèle retenu est évalué sur le jeu de test. Si `F1 test < 0,90`, le script échoue
(code de sortie 1) : le pipeline s'arrête et l'ancien modèle reste en production. Sinon il écrit
`classifier.joblib` + `classifier.json` (rapport : modèle, F1, matrice de confusion, date, commit)
et enregistre une nouvelle version dans le *Model Registry* (`documind-classifier`).

Résultat actuel :

| Modèle | F1 validation | log-loss |
|---|---|---|
| RandomForest | 0,633 | 0,801 |
| LogisticRegression | 0,925 | 0,269 |
| LinearSVC calibré | 0,973 | 0,183 |
| **ComplementNB** (retenu) | **1,000** | **0,024** |

Contrôle complémentaire sur 38 documents jamais vus (8 textes réalistes hors gabarit + 30 PDF) :
ComplementNB F1 = 1,000, contre 0,946 pour l'ancienne régression logistique.

```bash
python -m backend.app.ml.train                    # seuil 0,90
python -m backend.app.ml.train --min-f1 0.99      # seuil plus strict
mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5000   # http://localhost:5000
```

## 3. Métriques Prometheus — `backend/app/monitoring.py`

`GET /metrics` expose, au format texte Prometheus :

- **HTTP** (prometheus-fastapi-instrumentator) : `http_requests_total{handler, method, status}`,
  `http_request_duration_seconds_bucket` (histogramme des latences par route) ;
- **processus** : mémoire, CPU, descripteurs ouverts ;
- **métier** :

| Métrique | Type | Ce qu'elle surveille |
|---|---|---|
| `documind_documents_processed_total{doc_type, status}` | Counter | volume et répartition des documents |
| `documind_classifications_total{doc_type, method}` | Counter | classifications ML / LLM / utilisateur |
| `documind_classification_confidence` | Histogram | confiance du modèle (une baisse = dérive des données) |
| `documind_processing_seconds{ocr_method}` | Histogram | durée du pipeline par type de lecture |
| `documind_llm_calls_total{provider, outcome}` | Counter | succès, quotas atteints, erreurs du LLM |
| `documind_corrections_total{field}` | Counter | champs corrigés par les humains (qualité de l'extraction) |
| `documind_documents_validated_total` | Counter | documents validés |
| `documind_model_info` | Info | modèle chargé, F1, date d'entraînement, commit |

`GET /api/health` indique aussi le modèle chargé.

## 4. Qualité et tests

```bash
ruff check .                 # erreurs, imports inutilisés, tri des imports
black --check .              # formatage (black . pour corriger)
pytest --cov=backend --cov-report=xml --cov-report=term --junitxml=pytest-report.xml
```

53 tests, couverture **91 %**. `tests/test_mlops.py` vérifie `/metrics`, l'incrémentation des
métriques métier, la sélection du meilleur modèle et le **blocage** d'un modèle sous le seuil.
Les tests utilisent une base SQLite et un modèle temporaires, et deux documents d'exemple
(`tests/fixtures/`). Le test d'OCR d'image est ignoré si Tesseract n'est pas installé.

## 5. Analyse SonarQube Cloud — `sonar-project.properties`

Projet `Yassine-Zahouani_documind-ai` (organisation `yassine-zahouani`) sur sonarcloud.io.
Le scan lit `coverage.xml` et `pytest-report.xml` produits par le job de tests, puis attend la
**Quality Gate** (`sonar.qualitygate.wait=true`) : si elle échoue, le pipeline s'arrête.
Secrets GitHub : `SONAR_TOKEN`, `SONAR_HOST_URL` (`https://sonarcloud.io`).
L'analyse automatique de SonarQube Cloud doit être désactivée (analyse faite par la CI).

## 6. Tests de performance JMeter — `performance/`

`test.jmx` : 20 utilisateurs virtuels, montée en charge en 5 s, 10 itérations chacun (200 requêtes)
sur `POST /api/analyze` (classification + extraction d'une facture, sans LLM). Deux assertions :
code HTTP 200 et type `facture` reconnu. `check_results.py` lit `results.jtl` et échoue si le taux
d'erreur dépasse 1 % ou si le 95e percentile dépasse 500 ms.

```bash
jmeter -n -t performance/test.jmx -l results.jtl -e -o jmeter-report
python performance/check_results.py results.jtl
# autre cible : -Jprotocol=https -Jhost=documind-ai.azurewebsites.net -Jport=443
```

Mesure locale : 200 requêtes, 0 erreur, temps moyen 5 ms, P95 8 ms.

## 7. Déploiement Azure App Service

| Élément | Valeur |
|---|---|
| Groupe de ressources | `rg-documind-mlops` (Spain Central) |
| Plan | `plan-documind`, Linux, **F1 gratuit** |
| Application | `documind-ai`, Python 3.11 — https://documind-ai.azurewebsites.net |
| Démarrage | `bash startup.sh` (installe Tesseract puis lance uvicorn sur le port 8000) |
| Base de données | SQLite sur le stockage persistant `/home/data/documind.db` |
| Paramètres | `SCM_DO_BUILD_DURING_DEPLOYMENT=true` (pip install pendant le déploiement), `LLM_ENABLED=false` |

Seule l'API est déployée ; l'interface Streamlit et n8n restent locaux. Pour activer le LLM en
production : ajouter `GROQ_API_KEY`, `LLM_PROVIDER=groq` et `LLM_ENABLED=true` dans
*Configuration > Paramètres d'application* du portail Azure.

**Authentification sans mot de passe (OIDC).** GitHub Actions obtient un jeton éphémère auprès
d'Azure grâce à une identité managée (`id-github-documind`) qui fait confiance aux exécutions du
dépôt dans l'environnement `production` (sujet `repo:Yassine-Zahouani/documind-ai:environment:production`).
Cette identité a le rôle *Contributor* sur le seul groupe de ressources. Aucun secret Azure n'est
stocké : `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` et `AZURE_SUBSCRIPTION_ID` sont des identifiants.

**Smoke tests** après déploiement : `/api/health` (avec réessais pendant le démarrage), `/metrics`
contient `documind_model_info`, `/api/analyze` répond.

## 8. Monitoring Prometheus + Grafana — `monitoring/`

```bash
cd monitoring
docker compose up -d
```

- Prometheus (http://localhost:9090) collecte `/metrics` toutes les 15 s sur Azure (HTTPS) et sur
  l'API locale (`host.docker.internal:8000`).
- Grafana (http://localhost:3000, admin / admin) est configuré automatiquement : source de données,
  tableau de bord **« DocuMind – Production Monitoring »** et alertes.

Panneaux : disponibilité, documents traités, P95, taux d'erreur 5xx, requêtes par seconde et par
route, latence moyenne et P95, documents par type, confiance du classifieur, appels LLM, corrections
par champ, mémoire.

Alertes : API indisponible (`up == 0` pendant 1 min), P95 > 500 ms pendant 2 min, erreurs 5xx > 5 %
pendant 2 min.

Requêtes PromQL utiles :

```promql
up{job="documind-api-azure"}
sum(documind_documents_processed_total)
sum by (doc_type) (documind_documents_processed_total)
sum(rate(http_requests_total{handler="/api/analyze"}[1m]))
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{handler=~"/api/.*"}[5m])))
100 * sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))
```

## 9. Expériences de validation de la chaîne

| Modification | Job qui échoue |
|---|---|
| import inutilisé | quality (Ruff F401) |
| code mal formaté | quality (Black) |
| assertion fausse dans un test | tests |
| couverture trop faible / bug détecté | sonarqube (Quality Gate) |
| `--min-f1 1.01` dans le workflow | training (modèle refusé) |
| `--max-p95-ms 1` dans le workflow | performance |
| tout corrigé | déploiement + smoke tests |
| hyperparamètre modifié dans `train.py` | réentraînement et redéploiement automatiques |
| application arrêtée dans le portail Azure | alerte Grafana « API indisponible » |
