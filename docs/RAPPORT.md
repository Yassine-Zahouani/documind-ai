# Rapport d'expérimentation — DocuMind AI

Configuration de mesure : Tesseract 5.5 avec la langue `eng` uniquement (le pack `fra` n'était pas
installé sur la machine de test) ; LLM : `gemini-3.5-flash-lite` (offre gratuite Google AI Studio,
15 requêtes/minute) et `openai/gpt-oss-20b` via Groq (offre gratuite, 8 000 jetons/minute). Sections 3.1 à 3.4 : mode **ML + règles** ; section 3.5 : apport du LLM.

## 1. Jeux de données

| Jeu | Contenu | Rôle |
|---|---|---|
| Synthétique (`backend/app/ml/synthetic.py`) | Documents générés aléatoirement pour les 5 catégories (noms, sociétés, dates, montants, mises en forme variées), avec vérité terrain champ par champ, bruit OCR simulé optionnel | Entraînement du classifieur ; évaluation sur graines jamais vues |
| PDF + scans | 30 documents en PDF natif **et** en image scannée simulée (rotation, flou, bruit) : 10 de qualité bonne, 10 moyenne, 10 mauvaise | Évaluation bout en bout OCR → classification → extraction |
| Réalistes | 8 documents rédigés à la main, **hors gabarit** (mise en page et formulations différentes) | Mesure de la généralisation |

## 2. Indicateurs

- **Accuracy / F1 macro** de la classification.
- **Taux de champs exacts** : champ extrait == vérité terrain (comparaison normalisée : casse, accents, montants à ±0,01).
- **Confiance OCR** : moyenne des confiances mot à mot de Tesseract.
- **Temps de traitement** moyen et p95.
- En production : **précision des champs** = 1 − champs corrigés / champs extraits, calculée à partir des corrections des utilisateurs (tableau de bord).

## 3. Résultats

### 3.1 Classification

| Évaluation | Résultat |
|---|---|
| Validation croisée 5 plis (synthétique, bruit 3 %) | 100 % |
| Test indépendant synthétique, bruit OCR 5 % (n = 200) | 100 % (F1 macro 100 %) |
| Scans de mauvaise qualité (après prétraitement) | 100 % |
| **Documents réalistes hors gabarit (n = 8)** | **75 %** |

Les deux erreurs sur les documents réalistes sont des formulaires (demande de congé, bulletin
d'adhésion) classés « autre » avec une confiance faible (0,34–0,36). C'est précisément le cas où le
pipeline délègue la décision à Gemini (seuil 0,6).

### 3.2 Extraction par règles sur texte

| Bruit OCR simulé | Champs exacts |
|---|---|
| 0 % | 100 % |
| 2 % | 93,7 % |
| 5 % | 85,0 % |

Champs les plus fragiles au bruit : organisme (57 %), signataire (60 %), partie_1 (67 %), date de
naissance (67 %) — ce sont des champs repérés par des formulations (« Je soussigné… », « Entre les
soussignés… ») qu'une seule faute OCR suffit à casser.

### 3.3 Bout en bout et effet du prétraitement OCR

Le premier pipeline (niveaux de gris + contraste) échouait sur les scans bruités : Tesseract ne
renvoyait presque rien sur une image pourtant lisible à l'œil nu (bruit « poivre et sel »). L'ajout
d'un **filtre médian 3×3** avant l'OCR a été évalué sur le même jeu :

| Source | Classification avant → après | Champs exacts avant → après | Confiance OCR avant → après |
|---|---|---|---|
| PDF natif | 100 % → 100 % | 100 % → 100 % | 1,00 → 1,00 |
| Scan bonne qualité | 100 % → 100 % | 91 % → 88 % | 0,92 → 0,90 |
| Scan qualité moyenne | 100 % → 100 % | **24 % → 88 %** | 0,58 → 0,90 |
| Scan mauvaise qualité | **20 % → 100 %** | **0 % → 78 %** | — → 0,83 |

Le filtre coûte 3 points sur les scans propres (il adoucit légèrement les petits caractères) mais
rend exploitables les scans dégradés. Temps moyen : ~30 ms pour un PDF natif, ~1,1 s par page scannée (p95 ≈ 1,5 s).

![Impact de la qualité](img/quality_impact.png)

### 3.4 Généralisation : documents réalistes

Les règles retrouvent **67 %** des 49 champs. Principales erreurs :

- formulations absentes des règles (« Invoice / Facture », « N° : 2025/0457 » sur une autre ligne) ;
- montants en tableau : « Total » capte le total HT au lieu du TTC ;
- organisme pris sur l'en-tête (« ROYAUME DU MAROC ») au lieu de l'établissement ;
- seconde partie d'un contrat introduite par une formule non prévue.

Ces cas motivent l'extraction par LLM : le modèle lit le document comme un humain et n'est pas lié
à un gabarit (section suivante).

### 3.5 Apport du LLM (mode hybride ML + règles + LLM), Gemini et Groq comparés

Même jeu de données, même vérité terrain ; seul le mode change. Sur ~130 appels par fournisseur,
**1 seul** a échoué avec Gemini et **aucun** avec Groq (en cas d'échec, repli automatique sur les règles).

| Évaluation | ML + règles | + Gemini (`gemini-3.5-flash-lite`) | + Groq (`openai/gpt-oss-20b`) |
|---|---|---|---|
| **Documents réalistes : classification** | 75 % | **100 %** | **100 %** |
| **Documents réalistes : champs exacts** (49) | 67 % | **86 %** | 84 % |
| PDF natifs : champs exacts | **100 %** | 97 % | 98 % |
| Scans bonne qualité | 88 % | 93 % | **97 %** |
| Scans qualité moyenne | 88 % | 90 % | **97 %** |
| Scans mauvaise qualité | 78 % | **91 %** | 88 % |
| Temps moyen par document | 0,04 s (PDF) – 1,0 s (scan) | ~7,7 s* | ~4,3 s* |

\* L'essentiel est l'attente imposée par les quotas gratuits : 15 requêtes/minute pour Gemini,
8 000 jetons/minute (~8 documents/minute) pour Groq. Hors quota, un appel Groq répond en 0,6 à 1,7 s.

Lecture des résultats :

- **Le LLM corrige précisément les faiblesses des règles** : les deux formulaires classés « autre »
  sont reconnus, et les champs hors gabarit (numéro « 2025/0457 », total TTC dans un tableau,
  signataire, seconde partie d'un contrat) sont retrouvés.
- **Il résiste mieux aux scans dégradés** (+10 à +13 points) : il reconstitue un libellé abîmé par
  l'OCR là où une expression régulière échoue.
- **Sur les PDF propres il fait légèrement moins bien** (97–98 % contre 100 %) : la fusion donne la
  priorité au LLM, qui remplace parfois une valeur exacte des règles par une variante.
- **Les deux fournisseurs sont équivalents** (écarts de 2 à 7 points dans les deux sens, sur de
  petits échantillons). Groq est presque deux fois plus rapide ; il a toutefois commis une vraie
  erreur de valeur (date 03/02 lue 02/03, inversion jour/mois) là où Gemini ne fait que des
  différences de format.
- **Les erreurs restantes sont surtout des différences de format**, pas des valeurs fausses :
  « Monsieur Hicham Berrada » au lieu de « Hicham Berrada », « Pr. Ahmed Naciri », « DH » au lieu
  de « MAD », « bail commercial » au lieu de « bail ». Une normalisation après extraction
  (civilités, devises) les ferait disparaître.

Conclusion : le mode hybride est le bon choix pour des documents variés ou scannés ; Groq est le
fournisseur par défaut recommandé (plus rapide, qualité équivalente). Pour des PDF générés par un
logiciel (gabarit stable), les règles seules suffisent et sont 100 fois plus rapides.

## 4. Limites identifiées

1. **Corpus d'entraînement synthétique** : les 100 % en validation croisée reflètent la régularité
   du générateur, pas la réalité. Le chiffre honnête est celui des documents réalistes (75 % / 67 %),
   sur un échantillon encore petit (8 documents).
2. **Règles liées aux formulations** : chaque nouvelle mise en page peut demander une nouvelle règle.
3. **OCR** : le pack de langue `fra` n'était pas installé pendant les mesures (accents moins bien
   reconnus) ; les tableaux complexes, l'écriture manuscrite et les tampons ne sont pas gérés.
4. **LLM** : latence (et quota de l'offre gratuite) par document, dépendance à un service externe, envoi du contenu du
   document à l'API (à considérer pour des données personnelles). Il reste optionnel et n'est appelé
   que lorsqu'il est utile (classification incertaine) ou explicitement activé.
5. **Traitement synchrone** : l'import attend la fin de l'analyse ; pour de gros volumes, une file
   de tâches (ou l'ingestion n8n) serait préférable.
6. **Pas d'authentification** sur l'API ni l'interface (prototype).

## 5. Pistes d'amélioration

- Réentraîner le classifieur avec les documents **validés** par les utilisateurs (les corrections
  sont déjà stockées : la boucle d'apprentissage est prête côté données).
- Redressement automatique (OSD Tesseract) et binarisation adaptative pour les photos de smartphone.
- Extraction des tableaux (lignes de facture) ; envoi direct de l'image/PDF à Gemini (multimodal) pour
  les documents à mise en page complexe.
- Fusion règles/LLM pondérée par la confiance : garder la valeur des règles quand elle est validée
  par un format strict (date, montant, identifiant), et normaliser les sorties du LLM (civilités, devises).
- Traitement asynchrone et authentification.
