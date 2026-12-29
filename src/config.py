"""Parametres communs, lus depuis les variables d'environnement (voir .env.example)."""

import os
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]


def _charger_env(fichier: Path = RACINE / ".env") -> None:
    """Charge .env s'il existe (sans ecraser les variables deja definies)."""
    if not fichier.exists():
        return
    for ligne in fichier.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            cle, valeur = ligne.split("=", 1)
            os.environ.setdefault(cle.strip(), valeur.strip())


_charger_env()

QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:6333")
COLLECTION_TEXTE = os.getenv("COLLECTION_TEXTE", "maintidoc_texte")
COLLECTION_IMAGE = os.getenv("COLLECTION_IMAGE", "maintidoc_image")

MODELE_TEXTE = os.getenv("MODELE_TEXTE", "BAAI/bge-m3")
DIMENSION_TEXTE = 1024  # taille des vecteurs denses de BGE-M3

# Encodeur texte-image retenu apres benchmark (scripts/benchmark_clip.py)
MODELE_IMAGE = os.getenv("MODELE_IMAGE", "clip-multilingue")

# Stockage des objets (images) : sur disque, servis par l API apres controle d acces
DOSSIER_OBJETS = Path(os.getenv("DOSSIER_OBJETS", RACINE / "data" / "objets"))

# Fusion des listes de resultats (Reciprocal Rank Fusion)
RRF_K = int(os.getenv("RRF_K", "60"))

# PostgreSQL : metadonnees des documents et des elements
POSTGRES = dict(
    host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
    port=int(os.getenv("POSTGRES_PORT", "5433")),
    dbname=os.getenv("POSTGRES_DB", "maintidoc"),
    user=os.getenv("POSTGRES_USER", "maintidoc"),
    password=os.getenv("POSTGRES_PASSWORD", ""),
    connect_timeout=10,  # sans limite, une base injoignable bloque la demande indefiniment
)

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")

# Modele vision-langage : toute API compatible OpenAI (voir src/generation/modele.py)
VLM_URL = os.getenv("VLM_URL", "http://127.0.0.1:11434/v1")
VLM_MODELE = os.getenv("VLM_MODELE", "Qwen/Qwen2.5-VL-7B-Instruct")
VLM_CLE = os.getenv("VLM_CLE") or "non-requise"

# MLflow : versions et mesures de chaque execution (jamais le contenu des echanges)
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{(RACINE / 'mlruns' / 'mlflow.db').as_posix()}")
MLFLOW_EXPERIENCE = os.getenv("MLFLOW_EXPERIENCE", "maintidoc-agent")

# Serveur MCP (historique et tickets) et sauvegarde de l'etat de l'agent
MCP_URL = os.getenv("MCP_URL", "http://127.0.0.1:8001/mcp")
ETAT_AGENT = Path(os.getenv("ETAT_AGENT", RACINE / "data" / "agent" / "etat.db"))
