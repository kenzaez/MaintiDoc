# MaintiDoc

**Equipe ELFATIMI-EZZAHED** : Oumnia EL FATIMI, Kenza EZZAHED (5IAD G1)
Module IA generative multimodale, EMSI 2026, Pr. Mariam CHERRABI

MaintiDoc est un assistant documentaire multimodal et agentique pour un atelier de maintenance
d'appareils mobiles (batteries BAT-A-01, BAT-B-02 ; ecrans ECR-A-01, ECR-B-02). Il repond aux
questions des techniciens (texte et photo) avec des citations verifiables (document, page, element).

**Livrable 3** : reponses sourcees et verifiees, agent LangGraph, serveur MCP (historique,
tickets), creation de ticket apres approbation humaine.

![Workflow genere par LangGraph](docs/diagrammes/graphe_agent.png)

Image generee par `python scripts/dessiner_graphe.py` a partir du graphe reel. Limites appliquees par le
code (`config/budgets.yaml`) : 6 appels au modele, 3 appels MCP, 60 s hors attente humaine.

## Installation

Pre-requis : Python 3.13, Docker Desktop, environ 20 Go d'espace disque (images Docker et modeles).
Developpe sur Windows 11, processeur seul, 16 Go de memoire.

```bash
pip install -r requirements.txt
copy .env.example .env          # Linux/macOS : cp .env.example .env
# editer .env : definir POSTGRES_PASSWORD, JETON_SECRET et l'adresse du modele (VLM_URL, VLM_MODELE)
docker compose up               # tout : bases, ingestion, MCP, MLflow, API, interface (http://localhost:8501)
```

### Modele vision-langage

Il est servi a part, par une API compatible OpenAI (`VLM_URL`, `VLM_MODELE` dans `.env`).

- **Avec GPU** : `vllm serve Qwen/Qwen2.5-VL-7B-Instruct`, puis `VLM_MODELE=Qwen/Qwen2.5-VL-7B-Instruct`.
- **Sans GPU (configuration evaluee)** : Ollama, modele 3B en 4 bits (3,2 Go). Plusieurs minutes par reponse :
  la limite de 60 s est alors depassee et l'assistant s'abstient, sauf si `config/budgets.yaml` est releve.

```bash
ollama pull qwen2.5vl:3b-q4_K_M
ollama create maintidoc-vl:q4 -f config/Modelfile     # fenetre de 8192 tokens
```

### Sans construire l'image

Pour developper sans construire l'image : `docker compose up -d qdrant postgres`, puis les commandes ci-dessous.

Tableau de bord Qdrant : http://localhost:6333/dashboard

## Commandes

| Etape | Commande |
|---|---|
| Ingestion complete (extraction, OCR, PostgreSQL, index texte et image) | `python scripts/ingest.py --corpus corpus/` |
| Ingestion des 5 documents de depart | `python scripts/ingest.py --corpus corpus/ --demarrage` |
| Reconstruire les index sans refaire l'extraction | `python scripts/ingest.py --reindexer` |
| Recherche en ligne de commande | `python scripts/rechercher.py "Que signifie le voyant orange clignotant ?" --utilisateur tech_bat_1` |
| API (POST /search, GET /elements/{id}/image) | `uvicorn src.api.app:app --port 8000` |
| Serveur MCP | `python -m src.mcp_server.serveur` |
| Question en ligne de commande (sans outils) | `python scripts/demander.py "Que signifie le code E04 ?" --utilisateur tech_bat_1` |
| Interface | `streamlit run src/interface/app.py` (l'API doit tourner) |
| Demonstration sans attente (reponses enregistrees, tickets reels) | `python scripts/demo.py` |
| Tests (acces, API, ingestion, generation, tickets, injections) | `pytest tests/` |
| Evaluation de l'agent, 15 scenarios (serveur MCP lance) | `python scripts/evaluer_agent.py` ; 16 Go sans GPU : `--secondes 1800 --memoire-reduite --reprendre` |
| Evaluation de la recherche (Recall@5, MRR@10) | `python scripts/evaluer_recherche.py` |
| Benchmarks | `python scripts/benchmark_ocr.py` ; `python scripts/benchmark_clip.py` ; `python scripts/benchmark_vlm.py maintidoc-vl:q4` |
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
| Vision-langage | Qwen2.5-VL-3B-Instruct, 4 bits (Q4_K_M) | Ollama | Qwen Research License (usage non commercial) ; le 7B est Apache 2.0 |
| Workflow / outils | LangGraph, serveur MCP (FastMCP) | voir `requirements.txt` | attente humaine sauvegardee dans SQLite |
| Suivi | MLflow | voir `requirements.txt` | versions et mesures, sans contenu |
| Base vectorielle | Qdrant | v1.20.2 (Docker) | collections `maintidoc_texte`, `maintidoc_image` |
| Metadonnees | PostgreSQL | 17.6 (Docker) | tables `documents`, `elements`, `equipements`, `interventions`, `tickets`, `journal_acces` |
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
src/generation/               prompts, appel du modele, verification des citations, MLflow
src/schemas/                  formats de sortie (Pydantic)
src/agent/                    workflow LangGraph et client MCP
src/mcp_server/               serveur MCP : historique, tickets
src/interface/                pages Streamlit (assistant, recherche)
prompts/                      prompts versionnes
scripts/                      ingestion, recherche, evaluation, benchmarks, rendu
tests/                        tests d'acces, d'API, d'ingestion, de generation, de tickets et d'injection
eval/                         questions, scenarios, photos de test, benchmarks, resultats, sorties JSON
docs/                         conventions, diagrammes, veille, rapport
corpus/                       40 documents, inventaire.csv, prompts_corpus.md (livrable 1)
```

Aucun secret n'est versionne : `.env` est ignore par Git, `.env.example` ne contient que des valeurs a definir.
