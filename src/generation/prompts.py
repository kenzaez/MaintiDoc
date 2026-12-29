"""Prompts versionnes : un fichier YAML par usage dans prompts/, suivi par Git."""

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache

import yaml

from src.config import RACINE

DOSSIER = RACINE / "prompts"


@dataclass(frozen=True)
class Prompt:
    nom: str
    version: int
    systeme: str
    utilisateur: str
    max_tokens: int
    empreinte: str  # detecte un fichier modifie sans changement de version

    @property
    def reference(self) -> str:
        return f"{self.nom}_v{self.version}@{self.empreinte}"

    def remplir(self, **valeurs: str) -> str:
        """Remplace {champ} en UNE passe : une accolade presente dans une source ou une question
        n'est jamais interpretee."""
        attendus = set(re.findall(r"\{(\w+)\}", self.utilisateur))
        if attendus != set(valeurs):
            raise ValueError(f"{self.nom} : champs attendus {sorted(attendus)}, recus {sorted(valeurs)}")
        return re.sub(r"\{(\w+)\}", lambda m: str(valeurs[m.group(1)]), self.utilisateur)


@lru_cache(maxsize=None)
def charger(fichier: str) -> Prompt:
    """Ex. charger('answer_v1')."""
    brut = (DOSSIER / f"{fichier}.yaml").read_text(encoding="utf-8")  # fins de ligne normalisees
    d = yaml.safe_load(brut)
    if fichier != f"{d['nom']}_v{d['version']}":
        raise ValueError(f"prompts/{fichier}.yaml declare {d['nom']}_v{d['version']}")
    return Prompt(d["nom"], d["version"], d["systeme"].strip(), d["utilisateur"].strip(),
                  d["max_tokens"], hashlib.sha256(brut.encode()).hexdigest()[:8])
