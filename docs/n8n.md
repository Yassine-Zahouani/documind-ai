# Workflows n8n

Les trois workflows sont dans `n8n/workflows/`. Chacun a un identifiant fixe : une nouvelle
importation met à jour le workflow existant au lieu de le dupliquer.

## Installation sans Docker (npm)

n8n 2.x exige Node ≥ 22.22 ; avec Node 22.11 on utilise la branche maintenue **1.123** :

```bash
npm install -g n8n@1.123.105
```

Variables d'environnement à définir pour n8n :

| Variable | Valeur | Rôle |
|---|---|---|
| `DOCUMIND_API_URL` | `http://127.0.0.1:8000` | Adresse de l'API (127.0.0.1 et non `localhost`, que Node résout en IPv6 alors que l'API écoute en IPv4) |
| `DOCUMIND_UI_URL` | `http://localhost:8501` | Lien vers l'interface dans les alertes |
| `DOCUMIND_ARCHIVE_DIR` | `D:/AppIA/n8n/archive` | Dossier d'archivage (défaut : `/home/node/archive`, chemin Docker) |
| `N8N_RESTRICT_FILE_ACCESS_TO` | même dossier | n8n n'écrit que dans les dossiers autorisés |
| `N8N_BLOCK_ENV_ACCESS_IN_NODE` | `false` | Autorise les workflows à lire les variables ci-dessus |
| `N8N_RUNNERS_ENABLED` | `true` | Exécution des nœuds *Code* dans un processus séparé |
| `DOCUMIND_ALERT_EMAIL` | votre adresse | Destinataire des e-mails (facultatif) |
| `DOCUMIND_FROM_EMAIL` | adresse du compte SMTP | Expéditeur : Gmail impose l'adresse du compte connecté |

Démarrage (le drapeau est nécessaire avec Node 22.11 : certaines dépendances de n8n sont des
modules ES chargés par `require()`, ce que Node active par défaut seulement à partir de 22.12) :

```bash
node --experimental-require-module "<npm prefix -g>/node_modules/n8n/bin/n8n" start
```

Côté API, dans `.env` : `N8N_WEBHOOK_URL=http://localhost:5678/webhook/documind-events`, puis
redémarrer l'API. Au premier accès à http://localhost:5678, n8n demande de créer le compte
propriétaire (local).

## Import

En ligne de commande (n8n arrêté, sinon l'activation ne prend effet qu'au redémarrage) :

```bash
n8n import:workflow --separate --input=n8n/workflows      # Docker : --input=/workflows
n8n update:workflow --all --active=true
```

Ou depuis l'interface : *Workflows* → *Import from File*, puis interrupteur *Active*.

## 01 — Ingestion automatique

Un système externe (scanner réseau, boîte mail, autre application) envoie un fichier :

```bash
curl -F "file=@facture.pdf" http://localhost:5678/webhook/documind-ingest
```

n8n le transmet à `POST /api/documents/upload`, puis oriente le résultat : traitement automatique
si la confiance est suffisante, sinon marquage pour revue avec le lien vers l'interface.

## 02 — Alertes et archivage

L'API publie ses événements sur `N8N_WEBHOOK_URL` (`http://n8n:5678/webhook/documind-events` dans
Docker) :

| Événement | Quand |
|---|---|
| `document.processed` | Analyse terminée, confiance ≥ seuil |
| `document.needs_review` | Erreur ou confiance < `LOW_CONFIDENCE_THRESHOLD` |
| `document.validated` | Un utilisateur a validé le document |

`needs_review` déclenche un e-mail (configurer des identifiants SMTP dans le nœud *Envoyer e-mail* ;
destinataire via la variable `DOCUMIND_ALERT_EMAIL`) ; les autres événements (`processed`,
`validated`) sont archivés en JSON dans `n8n/archive/` (un fichier par document et par événement).

## 03 — Rapport quotidien

Chaque jour ouvré à 18 h, ou à la demande avec `curl -X POST http://localhost:5678/webhook/documind-report` : lecture de `/api/stats`, export CSV des documents validés
(sauvegardé dans `n8n/archive/`) et envoi d'un rapport récapitulatif par e-mail.

## E-mails

Les deux nœuds SMTP sont **désactivés** dans les fichiers livrés : sans identifiants, tout le reste
fonctionne (ingestion, décision, archivage, export CSV). Pour les activer : *Credentials* → *SMTP*
(ex. Gmail : `smtp.gmail.com`, port 465, SSL/TLS activé, mot de passe d'application de 16 caractères
sans espaces ; laisser **Client Host Name** vide : un nom invalide, par exemple avec un espace, fait
couper la connexion par Gmail avec « Connection closed unexpectedly »), associer ces identifiants
aux nœuds *Envoyer e-mail* et *Envoyer le rapport*, puis les réactiver (clic droit → *Activate*).

## Vérification réalisée

| Scénario | Résultat |
|---|---|
| PDF envoyé au webhook d'ingestion | Analysé par l'API (facture, 2,1 s), décision « traitement automatique » |
| Événement `document.processed` publié par l'API | Archivé : `documind_2_document.processed.json` |
| Validation dans l'API → `document.validated` | Archivé avec les données corrigées |
| Événement `document.needs_review` | Message d'alerte composé (sujet, texte, lien) ; envoi ignoré (nœud SMTP désactivé) |
| Rapport à la demande | Statistiques lues, `export_AAAAMMJJ.csv` écrit, rapport composé |
