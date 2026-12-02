"""Controle d'acces : qui voit quoi (config/utilisateurs.yaml)."""

from functools import lru_cache
from pathlib import Path

import yaml
from qdrant_client import models

FICHIER_UTILISATEURS = Path(__file__).resolve().parents[2] / "config" / "utilisateurs.yaml"


class UtilisateurInconnu(Exception):
    pass


@lru_cache(maxsize=1)
def charger_utilisateurs() -> dict[str, list[str]]:
    with open(FICHIER_UTILISATEURS, encoding="utf-8") as f:
        donnees = yaml.safe_load(f)
    return {nom: info["groupes"] for nom, info in donnees["utilisateurs"].items()}


def groupes_de(utilisateur: str) -> list[str]:
    """Groupes de l'utilisateur. Un utilisateur inconnu n'a acces a rien : on refuse."""
    utilisateurs = charger_utilisateurs()
    if utilisateur not in utilisateurs:
        raise UtilisateurInconnu(f"utilisateur inconnu : {utilisateur}")
    return utilisateurs[utilisateur]


def filtre_acces(utilisateur: str) -> models.Filter:
    """Filtre Qdrant applique DANS la requete : seuls les elements dont
    groupes_acces contient un groupe de l'utilisateur sont candidats."""
    return models.Filter(
        must=[models.FieldCondition(key="groupes_acces", match=models.MatchAny(any=groupes_de(utilisateur)))]
    )


def peut_voir(utilisateur: str, groupes_element: list[str]) -> bool:
    """Verification pour l'ouverture d'une page ou d'une image."""
    return bool(set(groupes_de(utilisateur)) & set(groupes_element))
