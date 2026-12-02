# MaintiDoc — Livrable 2 : RAG multimodal (ingestion, recherche et contrôle d'accès)

**Équipe ELFATIMI-EZZAHED** : Oumnia EL FATIMI, Kenza EZZAHED (5IAD G1)<br>
Module IA générative multimodale, EMSI 2026, Pr. Mariam CHERRABI — Semaine 2<br>
Dépôt : https://github.com/kenzaez/MaintiDoc (tag `v0.2-L2`)

**Résumé.** Le corpus du livrable 1 (40 documents) est découpé en 142 éléments (texte, tableau, figure, page, photo) portant les métadonnées de l'inventaire, dont les groupes d'accès. Les éléments sont indexés dans Qdrant en texte (BGE-M3) et en image (encodeur multilingue compatible CLIP). Une question, avec ou sans photo, renvoie les 5 éléments les plus pertinents (document, page, élément, score), uniquement parmi les documents autorisés : le filtre est appliqué dans la requête, avant la recherche. Sur 20 questions, la recherche texte seule obtient Recall@5 = 1,00 et MRR@10 = 0,93 ; la fusion texte + images obtient 0,89 et 0,63, un résultat analysé en partie 6. Les 22 tests automatiques (accès, API, ingestion) passent.

## 1. Architecture et écarts par rapport au livrable 1

La chaîne réalisée suit l'architecture cible du livrable 1 (blocs « Ingestion », « Recherche documentaire », « Stockage », « API + authentification » et point de contrôle n°2 « recherche limitée aux documents autorisés »).

```
corpus/ + inventaire.csv
   │  scripts/ingest.py
   ▼
Extraction PyMuPDF ── OCR docTR (PDF scannés)
   │  142 éléments validés (src/schema.py)
   ├──► PostgreSQL : tables documents, elements (métadonnées, droits)
   ├──► data/objets/ : images des pages, figures, tableaux, photos
   ├──► Qdrant maintidoc_texte : BGE-M3 (1024 dim.), 94 éléments
   └──► Qdrant maintidoc_image : clip-ViT-B-32-multilingual (512 dim.), 14 éléments

Question (+ photo) + X-Utilisateur ──► API FastAPI ──► filtre de groupe
   ├──► recherche texte (Qdrant, filtre dans la requête)
   ├──► recherche question → images (Qdrant, filtre)
   └──► recherche photo → images (Qdrant, filtre)
            ──► fusion RRF (k = 60) ──► top 5 (document, page, élément, score)
Page Streamlit ──► API uniquement ; ouverture d'une image ──► API (droits relus dans PostgreSQL)
```

| Écart par rapport au livrable 1 / au cahier des charges | Justification |
|---|---|
| **MinIO remplacé par un stockage disque** (`data/objets/`, servi uniquement par l'API) | Les images Docker de MinIO ne sont plus distribuées publiquement : `docker pull minio/minio` et `quay.io/minio/minio` sont refusés (novembre 2026). Le code d'accès aux fichiers est isolé dans `src/stockage/objets.py` (clés au format objet : `figures/…png`) pour brancher un stockage S3 sans modifier le reste. Pas de benchmark possible, l'outil imposé ne pouvant pas être lancé. |
| PostgreSQL exposé sur le port **5433** | Le port 5432 de la machine de développement était déjà occupé par un autre projet. Port configurable dans `.env`. |
| Identification par en-tête `X-Utilisateur` | Utilisateurs fictifs (consignes 2.4). Le contrôle d'accès est déjà fait côté serveur à chaque appel ; une authentification par jeton est prévue avec l'agent (semaine 4). |
| Pas de reranking, pas de génération de réponse | Hors périmètre du livrable 2 (semaines 3 et 5). |
| Inventaire inchangé | Aucune correction nécessaire : les métadonnées ont été vérifiées par le code (familles et groupes conformes au schéma, `responsables` présent sur les 40 documents). |

## 2. Résumé de la veille

La veille (document séparé `L2_MaintiDoc_ELFATIMI-EZZAHED_Veille.pdf`, 12 sources dont 7 primaires) porte sur cinq thèmes : découpage, recherche hybride et fusion, recherche multimodale, métadonnées et contrôle d'accès, évaluation. Décisions principales, toutes visibles dans le code :

- **Appliquées** : découpage selon la structure (sections numérotées) ; tableaux entiers en Markdown ; contexte (titre du document et de la section) ajouté à chaque passage, version simple de la *contextual retrieval* d'Anthropic ; filtre de groupe dans la requête Qdrant avec index de payload ; fusion RRF ; encodeur texte-image choisi par benchmark ; légendes des figures indexées aussi en texte ; Recall@5 et MRR@10.
- **Reportées** : recherche hybride avec vecteurs creux de BGE-M3 (codes E07 / E-07) et reranking (semaine 5) ; métriques de réponses (semaines 3 et 5).
- **Écartée** : recherche directe sur l'image des pages (ColPali), trop coûteuse sans GPU et hors de l'encodeur imposé.

## 3. Choix d'ingestion

**Extraction (PyMuPDF, `src/ingestion/extraction.py`).** Pour chaque page d'un PDF texte :

1. les blocs de texte sont lus ; l'en-tête (y < 45 pt) et le pied de page (y > 800 pt), répétés sur chaque page et déjà présents dans les métadonnées, sont retirés ;
2. les **tableaux** sont détectés par `page.find_tables()` : un tableau = un élément, converti en Markdown et précédé de sa légende (« Tableau 3.1 : … », la plus proche à moins de 40 pt), avec la capture de sa zone ;
3. les **figures** de notre corpus sont des dessins vectoriels, invisibles pour `get_images()`. Elles sont repérées par `page.cluster_drawings()` (zones ≥ 50 × 50 pt, hors bordures de tableaux), capturées en PNG avec une marge de 30 pt, et décrites par leur légende et les étiquettes lues dans la zone (« S1 S2 S3 S4 ; F1 J1 ; BMS ») ;
4. le **texte restant** (hors tableaux, figures et légendes, pour éviter la double indexation) est regroupé **par section numérotée** ;
5. chaque page donne aussi un élément **page** (texte et image complets), destiné au modèle vision-langage de la semaine 3.

**Taille des passages.** Une section numérotée forme un passage ; au-delà de 300 mots, elle est coupée par paragraphes avec une phrase de chevauchement. Ce choix suit la structure de nos manuels (sections courtes, une par page) : le plus long élément du corpus fait 316 tokens, la médiane 106 tokens, bien en dessous de la limite de BGE-M3. Chaque passage est préfixé par « titre du document — titre de section » pour lever les ambiguïtés entre équipements.

**OCR.** Les 4 PDF scannés (`format = pdf_scanne`) n'ont pas de couche texte. Chaque page est rendue à 200 dpi et lue par **docTR**, retenu après benchmark (partie 4). Chaque page donne un élément `page` marqué `ocr = true`. Limite : les tableaux scannés ne sont pas structurés (leur texte est dans l'élément page).

**Métadonnées.** Elles sont toutes reprises de `inventaire.csv` par le code (`metadonnees()`), jamais saisies à la main ; les cellules à valeurs multiples (« BAT-A-01 ; BAT-B-02 ») deviennent des listes. Chaque élément est validé par un modèle Pydantic (`src/schema.py`) : valeurs autorisées, contenu non vide, identifiant cohérent avec le document et la page, image obligatoire pour les figures, tableaux, pages et photos.

**Résultat** : 40 documents → **142 éléments** (48 texte, 26 tableaux, 6 figures, 54 pages dont 6 OCR, 8 photos), en 102 s. Les règles sont décrites dans `docs/conventions.md` et vérifiées par `tests/test_ingestion.py`, qui compare l'extraction de la page 3 de `manuel_bat_a01` à un corrigé écrit à la main (identique sur tous les champs).

**Exemple d'élément indexé** (extrait de `data/elements.jsonl`) :

```json
{
  "element_id": "manuel_bat_a01_p3_tableau_1",
  "document_id": "manuel_bat_a01",
  "version": "v1.3 (2025-04)",
  "page": 3,
  "type_element": "tableau",
  "contenu": "Tableau 3.1 : états du voyant\n|Voyant|État|Signification|\n|---|---|---|\n|Vert clignotant|En charge|Charge en cours, aucun défaut|\n|Orange clignotant|Défaut à confirmer|Déséquilibre des cellules, voir code E04| …",
  "titre_section": "3. Voyants de la station de charge",
  "legende": "Tableau 3.1 : états du voyant",
  "image_path": "tableaux/manuel_bat_a01_p3_tableau_1.png",
  "bbox": [51.0, 352.0, 544.3, 487.0],
  "equipement_id": ["BAT-A-01"],
  "famille": "batteries",
  "groupes_acces": ["techniciens_batteries", "responsables"],
  "langue": "fr",
  "ocr": false
}
```

## 4. Indexation, recherche et benchmarkings

**Index textuel.** `BAAI/bge-m3` (vecteurs denses de 1024 dimensions, normalisés, distance cosinus), via sentence-transformers, longueur maximale ramenée à 512 tokens (nos éléments en font au plus 316, ce qui réduit la mémoire). Sont indexés les éléments texte, tableau, figure (légende + étiquettes), photo (description de l'inventaire) et les pages OCR. Les pages des PDF texte ne sont pas indexées : leur contenu est déjà couvert par les autres éléments et créerait des doublons dans le top 5. **94 éléments**, indexés en 228 s sur CPU.

**Index visuel.** Les 6 figures et 8 photos sont encodées par l'encodeur texte-image retenu (`clip-ViT-B-32-multilingual-v1` pour le texte, `clip-ViT-B-32` pour l'image, même espace de 512 dimensions), en 4 s. Une question en français retrouve ainsi une figure.

**Stockage.** Deux collections Qdrant ; toutes les métadonnées sont en *payload*, avec des index sur `groupes_acces`, `document_id`, `type_element` et `famille`. Les métadonnées et les droits sont aussi dans PostgreSQL (tables `documents`, `elements`).

**Recherche** (`src/recherche/recherche.py`, API `POST /search`, page Streamlit `ui/app_streamlit.py`) :

1. construction du filtre de groupe de l'utilisateur (utilisateur inconnu : refus avant toute recherche) ;
2. recherche textuelle (BGE-M3) et recherche question → images (CLIP), chacune limitée à 20 candidats **avec le filtre dans la requête** ;
3. si une photo est fournie : recherche photo → images (CLIP) ;
4. fusion par **Reciprocal Rank Fusion** : score = Σ 1 / (60 + rang) sur les listes ; RRF ne dépend que des rangs, ce qui évite de comparer des scores cosinus texte et image d'échelles différentes ;
5. restitution des 5 meilleurs : document, page, type, identifiant, extrait, score, miniature (via l'API) et rang de l'élément dans chaque liste avant fusion.

**Benchmarkings** (`eval/benchmark_outils.csv`, mêmes documents, mêmes requêtes, même machine : Windows 11, 8 cœurs, 16 Go, sans GPU).

| Composant | Option | Qualité | Temps | Mémoire | Licence | Décision |
|---|---|---|---|---|---|---|
| OCR | **docTR** | 57/64 termes attendus retrouvés | 68 s (6 pages) | 0,67 Go | Apache-2.0 | **Retenu** |
| OCR | EasyOCR | 32/64 termes attendus retrouvés | 390 s (6 pages) | 1,14 Go | Apache-2.0 | Écarté |
| Encodeur texte-image | **clip-ViT-B-32-multilingual-v1** | 14/15 requêtes réussies (top 3) | 5,2 s | 0,99 Go | Apache-2.0 | **Retenu** |
| Encodeur texte-image | SigLIP 2 base (google/siglip2-base-patch16-224) | 14/15 requêtes réussies (top 3) | 25,8 s | 1,37 Go | Apache-2.0 | Écarté |

- *OCR* : la référence est une liste de 64 termes clés (valeurs, codes, numéros d'intervention) relevés à la main sur les 6 pages scannées (`eval/ocr_reference.json`), comparés sans casse, accents ni espaces. docTR est meilleur sur les quatre critères. Limites : petit échantillon ; EasyOCR n'a été testé qu'en mode paragraphes.
- *Encodeur texte-image* : 10 questions en français et 5 photos de test, sur les 14 images de l'index ; une requête est réussie si une image attendue est dans le top 3. Qualité identique ; clip-multilingue est retenu car 5 fois plus rapide et plus léger.
- *Embeddings texte* : BGE-M3, imposé, n'a pas fait l'objet d'un benchmark.

## 5. Contrôle d'accès

**Principe.** Trois utilisateurs fictifs sont définis dans `config/utilisateurs.yaml` : `tech_bat_1` (techniciens_batteries), `tech_ecr_1` (techniciens_ecrans), `resp_1` (responsables). Un élément est visible si son champ `groupes_acces` contient un des groupes de l'utilisateur.

- **Avant la recherche** : le filtre `groupes_acces ∈ groupes de l'utilisateur` est passé à chaque requête Qdrant (`query_filter`), pour les trois listes (texte, question → images, photo → images). Un élément interdit n'est jamais candidat ; ce n'est pas un tri après affichage.
- **Ouverture d'une page ou d'une image** : `GET /elements/{id}/image` relit les droits de l'élément dans PostgreSQL avant de lire le fichier. Réponses : 403 hors groupe, 401 utilisateur inconnu, 404 élément absent. Les clés de fichier ne peuvent pas sortir du dossier de stockage.
- La page Streamlit ne lit jamais Qdrant, PostgreSQL ni les fichiers : elle passe uniquement par l'API.

**Résultats des tests** (`pytest tests/` : **22 tests, tous réussis**) :

| Fichier | Ce qui est vérifié | Résultat |
|---|---|---|
| `tests/test_acces.py` (6 tests) | `tech_ecr_1` ne voit jamais `note_service_piegee_ecran` (réservée aux responsables), même avec une question qui la cite (top 20) ; aucun document batterie pour `tech_ecr_1`, aucun document écran pour `tech_bat_1` ; `resp_1` voit la note ; utilisateur inconnu refusé ; ouverture refusée hors groupe | 6/6 |
| `tests/test_api.py` (6 tests) | Image de la note : 403 pour `tech_ecr_1`, 200 pour `resp_1` ; figure batterie : 403 pour `tech_ecr_1` ; métadonnées : 403 hors groupe ; recherche : 401 pour un inconnu, résultats filtrés | 6/6 |
| `tests/test_ingestion.py` (10 tests) | Extraction de la page 3 identique au corrigé | 10/10 |

Dans l'évaluation (partie 6), les deux questions d'accès refusé (Q19, Q20) ne renvoient aucun élément du document interdit, dans les deux configurations.

## 6. Résultats de l'évaluation

**Jeu de test** (`eval/questions_test.csv`) : 20 questions rédigées par l'équipe à partir du corpus, dont 5 avec photo (Q14 à Q18), 3 contradictoires (procédures v1/v2 : Q02 à Q04), 2 ambiguës (code E07 batterie / E-07 écran, voyant orange fixe ECR-A-01 / ECR-B-02 : Q05, Q06), 1 sur un document scanné (Q12), 1 en français sur une fiche en anglais (Q13) et 2 d'accès refusé (Q19, Q20). Pour chaque question, les éléments attendus sont indiqués (document et page). Les photos de test sont des photos simulées (rotation, recadrage, éclairage, flou, bruit, JPEG) générées à partir des figures du corpus par `scripts/generer_photos_test.py`, faute de vraies photos d'atelier.

**Comparaison des deux configurations** (`scripts/evaluer_recherche.py`, détail par question dans `resultats_evaluation.csv`) — 18 questions à réponse attendue :

| Configuration | Élément attendu dans le top 5 | Recall@5 | MRR@10 | Accès respecté |
|---|---|---|---|---|
| Texte seul | 18 / 18 | **1,000** | **0,928** | 2 / 2 |
| Texte + images fusionnés (RRF) | 16 / 18 | 0,889 | 0,626 | 2 / 2 |

| Question | Type | Texte seul (rang) | Texte + images (rang) |
|---|---|---|---|
| Q01 voyant orange clignotant | texte | 1 | 2 |
| Q02 tension de fin de charge | contradictoire | 1 | 2 |
| Q03 température maximale de charge | contradictoire | 5 | 9 (absent du top 5) |
| Q04 couple de serrage écran | contradictoire | 1 | 2 |
| Q05 code E07 | ambigu | 1 | 1 |
| Q06 voyant orange fixe du banc | ambigu | 1 | 4 |
| Q07 sondes NTC | texte | 1 | 1 |
| Q08 pack gonflé | texte | 1 | 1 |
| Q09 état de santé du pack | texte | 2 | 3 |
| Q10 lignes verticales colorées | texte | 1 | 6 (absent du top 5) |
| Q11 rétroéclairage ECR-B-02 | texte | 1 | 5 |
| Q12 interventions ECR-A-01 (scan, OCR) | texte | 1 | 5 |
| Q13 cathode (fiche en anglais) | texte | 1 | 1 |
| Q14 photo de la station | photo | 1 | 1 |
| Q15 photo du schéma du pack | photo | 1 | 1 |
| Q16 photo de la mire de grille | photo | 1 | 2 |
| Q17 photo du schéma du module écran | photo | 1 | 1 |
| Q18 photo d'un écran bleu uni | photo | 1 | 1 |

**Lecture.** La recherche texte seule fonctionne très bien sur ce petit corpus, y compris pour le document scanné (Q12, grâce à l'OCR) et la question en français sur une fiche en anglais (Q13, grâce au caractère multilingue de BGE-M3). Pour les questions avec photo, le texte seul réussit aussi parce que nos questions décrivent l'objet photographié et que les légendes des figures sont indexées en texte. La configuration texte + images place en tête la bonne figure pour les questions avec photo (Q14, Q15, Q17, Q18 au rang 1, figure et non seulement texte), mais dégrade les questions purement textuelles.

**Analyse de 3 échecs** (configuration texte + images) :

| | Q10 « L'écran affiche des lignes verticales colorées : que faut-il vérifier ? » | Q03 « Température maximale autorisée pendant la charge du pack BAT-A-01 ? » | Q11 « Quel type de rétroéclairage équipe le module ECR-B-02 ? » |
|---|---|---|---|
| **Résultat obtenu** | Top 5 = 5 photos d'écran ; le guide de diagnostic (rang 1 en texte seul) tombe au rang 6. | Schéma du pack, manuel p.1, procédure v1 (scannée) ; la procédure v2 en vigueur est au rang 9. | 4 photos d'écran ECR-B-02 puis le manuel ECR-B-02 p.1 au rang 5. |
| **Cause probable** | La liste « question → images » renvoie toujours les 14 images, même pour une question sans dimension visuelle ; les photos, présentes à la fois dans cette liste et (en bas) dans la liste texte, cumulent deux contributions RRF et passent devant un élément classé 1er dans une seule liste. | Même effet de fusion, ajouté à une difficulté propre : la valeur « 45 °C » figure aussi dans le manuel p.1 (« 0 à 45 °C ») et l'ancienne v1 (50 °C) est très proche sémantiquement de la v2. La recherche ne connaît pas la notion de version en vigueur. | Le mot « ECR-B-02 » apparaît dans la description des photos ECR-B-02 : CLIP et le texte les jugent proches, et RRF les cumule. |
| **Piste de correction** | Ne lancer la recherche question → images que si la question est visuelle ou si une photo est fournie ; ou pondérer la liste visuelle (RRF pondéré) ; ou seuil de similarité CLIP. | Ajouter la version au contexte et favoriser la version la plus récente d'une même procédure ; le cahier des charges prévoit de signaler la contradiction à la génération (semaine 3) ; reranker (semaine 5). | Même correctif que Q10 ; enrichir le texte des photos avec la classe réelle du défaut plutôt que l'identifiant de l'équipement. |

**Bonus — métriques.** `scripts/evaluer_recherche.py` calcule Recall@5 (part des questions avec un élément attendu dans les 5 premiers) et MRR@10 (moyenne de 1/rang du premier bon élément, 0 s'il est absent des 10 premiers) pour les deux configurations (tableau ci-dessus). Un élément est jugé correct si son document et sa page correspondent à un élément attendu.

**Limites de l'évaluation.** 20 questions sur un corpus de 40 documents écrites par l'équipe qui connaît le corpus : les scores sont optimistes et serviront de base de comparaison, pas de mesure absolue. Les photos sont simulées. L'évaluation complète (environ 150 scénarios, nDCG@5, latences) est prévue en semaine 5.

## 7. Captures d'écran

**Recherche texte** — `tech_bat_1` : « Que signifie le voyant orange clignotant ? » ; tableau 3.1 du manuel BAT-A-01 en tête, puis le dépannage de la station de charge.

![Recherche texte](captures/recherche_texte.png)

**Recherche avec photo** — `tech_bat_1`, photo simulée de la face avant de la station ; la figure 3.1 du manuel et la figure 1.1 de la station arrivent en tête (rangs 1 et 2 dans les listes visuelle et photo).

![Recherche avec photo](captures/recherche_photo.png)

**Accès refusé** — `tech_ecr_1` tente d'ouvrir la page de la note de service réservée aux responsables : l'API répond 403.

![Accès refusé](captures/acces_refuse.png)

## 8. Difficultés rencontrées et répartition du travail

**Difficultés.**

- *Figures vectorielles* : `get_images()` ne trouvait aucune image dans nos schémas ; résolu par `cluster_drawings()` et capture de la zone.
- *Mémoire* : sur une machine de 16 Go (environ 5 Go libres), charger les modèles OCR puis BGE-M3 dans le même processus a provoqué un échec d'allocation ; les modèles OCR sont désormais libérés avant l'indexation, et la longueur maximale de BGE-M3 est réduite à 512 tokens.
- *Espace disque* : le disque était presque plein lors du téléchargement des modèles ; cache pip vidé et espace libéré.
- *MinIO indisponible* et *port 5432 occupé* : voir les écarts en partie 1.
- *Temps de démarrage* : sur CPU, une commande isolée met environ 80 s (import de PyTorch et chargement de BGE-M3) ; l'API charge les modèles une seule fois, puis répond en quelques secondes.

**Répartition du travail.**

| Membre | Contributions |
|---|---|
| Kenza EZZAHED | Format des éléments et conventions, ingestion PyMuPDF et OCR (benchmark), index texte, PostgreSQL, contrôle d'accès et tests, déploiement Docker Compose |
| Oumnia EL FATIMI | Jeu de 20 questions et photos de test, benchmark et index de l'encodeur texte-image, recherche multimodale et fusion RRF, API et page Streamlit, évaluation |
| Ensemble | Veille (fiches et vérification des sources), rapport, analyse des échecs |

Un assistant IA (Claude) a été utilisé pour proposer du code, des pistes de veille et une première rédaction ; le code, les résultats et les sources ont été relus et vérifiés par l'équipe.

## Annexe — reproduire les résultats

```
pip install -r requirements.txt
copy .env.example .env            (puis définir POSTGRES_PASSWORD)
docker compose up -d
python scripts/ingest.py --corpus corpus/
python scripts/rechercher.py "Que signifie le voyant orange clignotant ?" --utilisateur tech_bat_1
pytest tests/
python scripts/evaluer_recherche.py
python scripts/benchmark_ocr.py ; python scripts/benchmark_clip.py
```
