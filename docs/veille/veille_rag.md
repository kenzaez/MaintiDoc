# Veille : bonnes pratiques RAG multimodal pour MaintiDoc

Équipe ELFATIMI-EZZAHED : Oumnia EL FATIMI, Kenza EZZAHED. Livrable 2, semaine 2.

## 1. Méthode

**Questions que nous nous sommes posées.** Comment découper des manuels courts mais riches en tableaux et schémas ? Faut-il combiner plusieurs listes de résultats, et comment ? Comment retrouver une figure à partir d'une question en français ou d'une photo ? Où appliquer le filtrage par groupe pour qu'aucun document interdit ne fuie ? Comment mesurer simplement la qualité de la recherche dès cette semaine ?

**Outils.** Documentation officielle des outils (Qdrant, PyMuPDF, Ragas, fiches des modèles sur Hugging Face), articles scientifiques sur arXiv, un rapport technique d'Anthropic, et un assistant IA (Claude) pour proposer des pistes et résumer. Chaque source retenue a été ouverte et lue par l'équipe (colonnes `consulte_le` et `verifie_par` de `sources_veille.csv`).

**Période.** Semaine 2 du projet (fin novembre 2026). 12 sources, dont 7 primaires : articles [S1], [S6], [S7], [S8] et documentation officielle [S2], [S3], [S5].

## 2. Fiches thématiques

### Fiche 1 : Découpage des documents

**Problème résolu.** Un passage trop long mélange plusieurs sujets et dilue l'embedding ; trop court, il perd son contexte (« il signale soit une attente… » sans dire de quel voyant on parle). Le découpage détermine aussi ce que l'on pourra citer (page, tableau, figure).

**Approches courantes.** Blocs de taille fixe avec chevauchement ; découpage selon la structure (titres, paragraphes) ; extraction séparée des tableaux et figures ; ajout d'un contexte au passage avant l'embedding. [S4] indique des passages de « quelques centaines de tokens » et montre que contextualiser chaque passage réduit les échecs de recherche (de 5,7 % à 3,7 % dans le top 20). [S5] fournit `find_tables()` (tableaux) et `cluster_drawings()` (zones de dessins vectoriels).

**Avantages et limites.** La taille fixe est simple mais coupe tableaux et sections ; le découpage structurel suit le sens du document mais dépend de la mise en page. Le contexte généré par un LLM [S4] coûte un appel de modèle par passage.

**Ce que nous retenons pour MaintiDoc.** Découpage **par section numérotée** (nos manuels sont organisés en « 1. », « 2. »…, une section par page), coupure par paragraphes au-delà de ~300 mots avec une phrase de chevauchement ; **un tableau = un élément** en Markdown avec sa légende ; **une figure = un élément** avec son image (nos schémas sont vectoriels, invisibles pour `get_images()`, d'où `cluster_drawings()`). Chaque passage est **préfixé par le titre du document et de la section** : version simple et gratuite du contexte de [S4].

### Fiche 2 : Recherche hybride et fusion des résultats

**Problème résolu.** Une seule méthode rate des cas : les embeddings denses comprennent les paraphrases mais distinguent mal des codes proches (E07 batterie / E-07 écran) ; les mots-clés font l'inverse. En multimodal, il faut aussi combiner la liste texte et la liste image.

**Approches courantes.** BM25 ou vecteurs creux + vecteurs denses ; fusion par rangs (Reciprocal Rank Fusion [S8]) ou par scores normalisés ; reclassement final (reranking). [S1] et [S12] : BGE-M3 produit en une passe des vecteurs denses, creux et multi-vecteurs, et recommande « recherche hybride + reranking ». [S3] : Qdrant enchaîne des sous-requêtes (`prefetch`) puis les fusionne (RRF, DBSF). [S4] : BM25 contextuel puis reranking font passer les échecs à 2,9 % puis 1,9 %.

**Avantages et limites.** RRF ne dépend que des rangs : pas besoin de rendre comparables des scores cosinus texte et image d'échelles différentes. Limite : le paramètre k règle le poids des premiers rangs (k = 60 dans [S8], k = 2 par défaut dans [S3]), et un élément présent dans plusieurs listes est favorisé.

**Ce que nous retenons.** **RRF appliqué** pour fusionner trois listes (texte BGE-M3, question → images, photo → images), k = 60, chacune déjà filtrée par groupe. Notre évaluation montre la limite citée ci-dessus : des photos présentes dans deux listes passent devant le bon passage texte ; une **pondération des listes** est à tester. La **recherche hybride mots-clés** (vecteurs creux de BGE-M3) est **reportée en semaine 5** pour les codes d'alarme, avec le reranker prévu par le cahier des charges.

### Fiche 3 : Recherche multimodale

**Problème résolu.** Le technicien pose une question en français (« face avant de la station de charge ») ou envoie une photo : il faut retrouver des schémas et photos, pas seulement du texte.

**Approches courantes.** (a) Encodeur texte-image de type CLIP, qui place texte et images dans le même espace [S10], [S6], [S11]. (b) Description de chaque image par un modèle vision-langage, puis recherche textuelle sur la description. (c) Recherche directe sur l'image de la page entière avec des multi-vecteurs, sans OCR (ColPali [S7], benchmark ViDoRe).

**Avantages et limites.** (a) est léger et rapide sur CPU, mais [S10] aligne un texte multilingue sur l'encodeur image CLIP d'origine : des schémas techniques sont loin des photos naturelles d'entraînement. (b) est précis mais coûte un appel au VLM par image. (c) est le plus performant sur des documents visuels mais lourd (multi-vecteurs, GPU).

**Ce que nous retenons.** (a) **appliqué**, comme le fixe le cahier des charges, après un benchmark de deux encodeurs multilingues : clip-ViT-B-32-multilingual-v1 [S10] contre SigLIP 2 [S6], [S11]. Qualité égale (14/15 requêtes), CLIP 5 fois plus rapide : retenu (`eval/benchmark_outils.csv`). En complément, chaque figure est aussi indexée **en texte** (légende et étiquettes extraites du PDF). (b) **reporté en semaine 3** avec l'intégration du VLM. (c) **écarté** pour ce livrable : coût GPU et encodeur de type CLIP imposé.

### Fiche 4 : Métadonnées et contrôle d'accès

**Problème résolu.** Un technicien écrans ne doit jamais voir un document batteries ni la note réservée aux responsables, même si sa question la cible directement.

**Approches courantes.** Filtrer après la recherche (on retire les résultats interdits), collections séparées par groupe, ou **filtre sur les métadonnées dans la requête vectorielle**. [S2] : Qdrant combine des conditions `must` / `should` / `must_not` sur le payload et recommande de créer des index de payload sur les champs filtrés.

**Avantages et limites.** Filtrer après coup peut renvoyer moins de k résultats et laisse passer des documents interdits dans les traitements intermédiaires ; les collections séparées dupliquent les données. Le filtre dans la requête garantit que seuls les éléments autorisés sont candidats, mais repose sur des métadonnées exactes.

**Ce que nous retenons.** **Filtre `groupes_acces` dans chaque requête Qdrant** (texte, image, photo) avec index de payload ; métadonnées reprises de `inventaire.csv` par le code ; utilisateur inconnu refusé avant toute recherche ; ouverture d'une image par l'API, qui relit les droits dans PostgreSQL. 12 tests automatiques le vérifient.

### Fiche 5 : Évaluation de la recherche

**Problème résolu.** Savoir si la recherche trouve les bons éléments et comparer des réglages sans se fier à quelques exemples.

**Approches courantes.** Métriques de recherche sur un jeu de questions annotées (Recall@k, MRR, nDCG) ; métriques des réponses générées (fidélité aux sources, pertinence) proposées par des outils comme Ragas [S9], y compris des variantes multimodales. [S4] mesure le taux d'échec dans le top 20.

**Avantages et limites.** Les métriques de recherche sont simples et reproductibles mais dépendent du jeu de questions ; celles des réponses demandent un générateur (semaine 3) et souvent un LLM juge.

**Ce que nous retenons.** Semaine 2 : **Recall@5 et MRR@10** sur 20 questions annotées (dont 5 avec photo, des cas ambigus et contradictoires du corpus et 2 accès refusés), en comparant texte seul et texte + images. Les métriques de réponses sont **reportées** aux semaines 3 et 5.

## 3. Tableau de synthèse

| Bonne pratique | Sources | Décision | Justification pour MaintiDoc |
|---|---|---|---|
| Découper selon la structure (sections) plutôt qu'en blocs fixes | [S4], [S5] | Appliquée | Manuels en sections numérotées, une section par page |
| Garder chaque tableau entier, en Markdown, avec sa légende | [S5] | Appliquée | Codes d'alarme et voyants sont dans des tableaux |
| Ajouter le contexte (titre du document et de la section) à chaque passage | [S4] | Appliquée (sans LLM) | Évite les passages ambigus entre équipements |
| Filtrer par métadonnées dans la requête vectorielle, avec index de payload | [S2] | Appliquée | Aucun document interdit ne peut être candidat |
| Fusionner les listes par RRF plutôt que par scores | [S3], [S8] | Appliquée (k = 60) | Scores texte et image non comparables |
| Choisir l'encodeur texte-image par benchmark | [S6], [S10], [S11] | Appliquée | Questions en français, figures et photos |
| Indexer aussi la légende des figures en texte | [S4], [S5] | Appliquée | CLIP comprend mal les schémas techniques |
| Pondérer les listes dans la fusion (RRF pondéré) | [S3] | Reportée (semaine 5) | Les images dégradent les questions purement textuelles |
| Recherche hybride mots-clés + dense (vecteurs creux BGE-M3) | [S1], [S4], [S12] | Reportée (semaine 5) | Codes proches E07 / E-07, à mesurer avec le reranker |
| Reclassement (reranking) des candidats | [S4], [S12] | Reportée (semaine 5) | Prévu par le cahier des charges (reranker adapté) |
| Recherche directe sur l'image des pages (ColPali) | [S7] | Écartée | Coût GPU, encodeur de type CLIP imposé |
| Recall@5 / MRR@10 sur un jeu annoté | [S9] | Appliquée | 20 questions, deux configurations |
| Métriques de réponses (fidélité, pertinence) | [S9] | Reportée (semaines 3 et 5) | Pas encore de génération de réponse |

## 4. Sources

Liste détaillée : `docs/veille/sources_veille.csv`.

- [S1] J. Chen et al., *M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation*, arXiv 2402.03216, 2024. https://arxiv.org/abs/2402.03216
- [S2] Qdrant, *Filtering* (documentation). https://qdrant.tech/documentation/concepts/filtering/
- [S3] Qdrant, *Hybrid and Multi-Stage Queries* (documentation). https://qdrant.tech/documentation/concepts/hybrid-queries/
- [S4] Anthropic, *Introducing Contextual Retrieval*, septembre 2024. https://www.anthropic.com/news/contextual-retrieval
- [S5] PyMuPDF, *Page* (documentation : `find_tables`, `cluster_drawings`). https://pymupdf.readthedocs.io/en/latest/page.html
- [S6] M. Tschannen et al., *SigLIP 2: Multilingual Vision-Language Encoders…*, arXiv 2502.14786, 2025. https://arxiv.org/abs/2502.14786
- [S7] M. Faysse et al., *ColPali: Efficient Document Retrieval with Vision Language Models*, ICLR 2025, arXiv 2407.01449. https://arxiv.org/abs/2407.01449
- [S8] G. Cormack, C. Clarke, S. Buettcher, *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*, SIGIR 2009 (texte fondateur de RRF). https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf
- [S9] Ragas, *List of available metrics* (documentation). https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/
- [S10] sentence-transformers, fiche du modèle *clip-ViT-B-32-multilingual-v1*. https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1
- [S11] Google, fiche du modèle *siglip2-base-patch16-224*. https://huggingface.co/google/siglip2-base-patch16-224
- [S12] BAAI, fiche du modèle *bge-m3*. https://huggingface.co/BAAI/bge-m3
