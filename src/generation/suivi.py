"""Tracabilite : versions et mesures de chaque execution dans MLflow, sans contenu brut."""

import hashlib
import logging
from functools import lru_cache
from pathlib import Path

from src import config
from src.stockage import metadonnees

journal = logging.getLogger("maintidoc")


@lru_cache(maxsize=1)
def version_index() -> str:
    """Empreinte du corpus indexe et des modeles d'indexation : change si l'un d'eux change."""
    h = hashlib.sha256(f"{config.MODELE_TEXTE}|{config.MODELE_IMAGE}".encode())
    with metadonnees.connexion() as cnx, cnx.cursor() as cur:
        cur.execute("SELECT element_id, md5(donnees::text) FROM elements ORDER BY element_id")
        for ligne in cur:
            h.update("|".join(ligne).encode())
    return h.hexdigest()[:12]


def enregistrer(parametres: dict, mesures: dict, etiquettes: dict) -> str | None:
    """Une panne de MLflow ne doit pas empecher de repondre : elle est seulement journalisee."""
    try:
        import mlflow

        if config.MLFLOW_TRACKING_URI.startswith("sqlite:///"):
            Path(config.MLFLOW_TRACKING_URI.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
        mlflow.set_tracking_uri(config.MLFLOW_TRACKING_URI)
        mlflow.set_experiment(config.MLFLOW_EXPERIENCE)
        with mlflow.start_run() as run:
            mlflow.log_params(parametres)
            mlflow.log_metrics(mesures)
            mlflow.set_tags(etiquettes)
        return run.info.run_id
    except Exception as e:
        journal.warning("MLflow indisponible (%s) : execution non tracee", type(e).__name__)
        return None
