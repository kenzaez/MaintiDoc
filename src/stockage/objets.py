"""Stockage des fichiers (images des pages, figures, tableaux, photos).

Les cles ont la forme d'un stockage objet (ex. 'figures/manuel_bat_a01_p2_figure_1.png').
Implementation actuelle : dossier local data/objets/ (MinIO indisponible, voir docker-compose.yml).
Ces fichiers ne sont jamais servis directement : seule l'API les lit, apres controle d'acces.
"""

from pathlib import Path

from src.config import DOSSIER_OBJETS


def chemin(cle: str) -> Path:
    racine = DOSSIER_OBJETS.resolve()
    cible = (racine / cle).resolve()
    if racine not in cible.parents:  # interdit de sortir du dossier (ex. '../../.env')
        raise ValueError(f"cle d'objet invalide : {cle}")
    return cible


def lire(cle: str) -> bytes:
    return chemin(cle).read_bytes()
