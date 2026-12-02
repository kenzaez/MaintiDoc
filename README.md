# MaintiDoc

**Equipe ELFATIMI-EZZAHED** : Oumnia EL FATIMI, Kenza EZZAHED (5IAD G1)
Module IA generative multimodale, EMSI 2026, Pr. Mariam CHERRABI

MaintiDoc est un assistant documentaire multimodal et agentique pour un atelier de maintenance
d'appareils mobiles (batteries BAT-A-01, BAT-B-02 ; ecrans ECR-A-01, ECR-B-02). Il repond aux
questions des techniciens (texte et photo) avec des citations verifiables (document, page, element).

**Version actuelle : livrable 2 (tag `v0.2-L2`)** — ingestion du corpus, index texte et image,
recherche multimodale filtree par groupe d'acces. Pas encore de generation de reponse (semaine 3).

## Installation

Pre-requis : Python 3.13, Docker Desktop, environ 6 Go d'espace disque (modeles). Teste sur Windows 11, CPU.

```bash
pip install -r requirements.txt
copy .env.example .env          # Linux/macOS : cp .env.example .env
# editer .env : definir POSTGRES_PASSWORD ; apres le premier lancement, HF_HUB_OFFLINE=1 accelere le demarrage
docker compose up -d            # Qdrant (6333) et PostgreSQL (5433)
```

Tableau de bord Qdrant : http://localhost:6333/dashboard

## Commandes

| Etape | Commande |
|---|---|
| Ingestion complete (extraction, OCR, PostgreSQL, index texte et image) | `python scripts/ingest.py --corpus corpus/` |
| Ingestion des 5 documents de depart | `python scripts/ingest.py --corpus corpus/ --demarrage` |
| Reconstruire les index sans refaire l'extraction | `python scripts/ingest.py --reindexer` |
| Recherche en ligne de commande | `python scripts/rechercher.py "Que signifie le voyant orange clignotant ?" --utilisateur tech_bat_1` |
| API (POST /search, GET /elements/{id}/image) | `uvicorn src.api.app:app --port 8000` |
| Page de test | `streamlit run ui/app_streamlit.py` (l'API doit tourner) |
| Tests (acces, API, ingestion) | `pytest tests/` |
| Evaluation (Recall@5, MRR@10) | `python scripts/evaluer_recherche.py` |
| Benchmarks | `python scripts/benchmark_ocr.py` ; `python scripts/benchmark_clip.py` |
| Photos de test / captures / rendu | `python scripts/generer_photos_test.py` ; `python scripts/captures.py` ; `python scripts/preparer_rendu.py` |

Utilisateurs fictifs (`config/utilisateurs.yaml`) : `tech_bat_1` (batteries), `tech_ecr_1` (ecrans),
`resp_1` (responsables, voit tout). Dans l'API, l'utilisateur est passe dans l'en-tete `X-Utilisateur`.

## Modeles et outils

| Role | Modele / outil | Version | Remarque |
|---|---|---|---|
| Extraction PDF | PyMuPDF | 1.27.2.2 | `find_tables`, `cluster_drawings` |
| OCR | docTR (modeles pre-entraines par defaut) | 1.2.0 | retenu contre EasyOCR 1.7.2 (benchmark) |
| Embeddings texte | `BAAI/bge-m3` | sentence-transformers 6.3.0 | 1024 dim., cosinus, 512 tokens max |
| Encodeur texte-image | `sentence-transformers/clip-ViT-B-32-multilingual-v1` + `clip-ViT-B-32` | sentence-transformers 6.3.0 | 512 dim. ; retenu contre SigLIP 2 base (benchmark) |
| Base vectorielle | Qdrant | v1.20.2 (Docker) | collections `maintidoc_texte`, `maintidoc_image` |
| Metadonnees | PostgreSQL | 17.6 (Docker) | tables `documents`, `elements` |
| Fichiers | disque `data/objets/`, servi par l'API | — | MinIO indisponible (images Docker non distribuees) |
| API / interface | FastAPI 0.141.1, Streamlit 1.57.0 | | |

Temps mesures (CPU 8 coeurs, 16 Go, sans GPU) : extraction + OCR du corpus 102 s ; index texte
(94 elements) 228 s ; index visuel (14 elements) 4 s ; une commande isolee ~80 s (chargement des modeles).

## Structure

```
config/utilisateurs.yaml      utilisateurs fictifs et groupes
src/schema.py                 format d'un element (Pydantic)
src/ingestion/                extraction PyMuPDF, OCR
src/indexation/               index texte (BGE-M3) et image (CLIP)
src/recherche/                recherche filtree et fusion RRF
src/acces/                    filtre de groupe
src/stockage/                 PostgreSQL et fichiers
src/api/                      API FastAPI
ui/                           page Streamlit
scripts/                      ingestion, recherche, evaluation, benchmarks, rendu
tests/                        tests d'acces, d'API et d'ingestion
eval/                         questions, photos de test, benchmarks, resultats
docs/                         conventions, diagrammes, veille, rapport
corpus/                       40 documents, inventaire.csv, prompts_corpus.md (livrable 1)
```

Aucun secret n'est versionne : `.env` est ignore par Git, `.env.example` ne contient que des valeurs a definir.
