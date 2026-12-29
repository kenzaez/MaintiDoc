"""Schemas de sortie de l'assistant (Pydantic).

Deux niveaux, volontairement separes :

- `Brouillon...` : ce que le MODELE a le droit de produire. Il cite des etiquettes courtes
  (S1, S2...) et non des element_id : il ne peut donc pas inventer un identifiant plausible.
- `ReponseMaintiDoc` : ce que le CODE renvoie apres verification. Les citations y sont de vrais
  elements, retrouves, autorises et verifies.
"""

import re
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Statut = Literal["answered", "needs_clarification", "abstained", "ticket_proposed"]
Nature = Literal["source", "photo", "hypothese"]
Court = Annotated[str, Field(max_length=200)]  # borne les repetitions en boucle des petits modeles

# « confiance : 87 % », « sur a 90% »... : un chiffre de confiance produit par le modele
# n'a aucune valeur mesuree, il n'est jamais affiche.
_CONFIANCE = re.compile(
    r"(confiance|certitude|certaine?|probabilit\w+|s[uû]re?)\b[^.%\d]{0,25}\d+(?:[.,]\d+)?\s*%"
    r"|\d+(?:[.,]\d+)?\s*%\s*(?:de\s+)?(confiance|certitude|probabilit\w+)",
    re.IGNORECASE,
)


def contient_confiance_chiffree(texte: str) -> bool:
    return bool(_CONFIANCE.search(texte))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Sorties du modele ------------------------------------------------------------------------

class AnalyseVisuelle(Strict):
    """visual_analysis_v1 : ce qui se voit sur la photo, sans diagnostic."""

    lisible: bool = Field(description="false si la photo est trop floue, sombre ou coupee")
    observations: list[Court] = Field(default_factory=list, max_length=6)
    textes_lus: list[Court] = Field(default_factory=list, max_length=10)
    incertitudes: list[Court] = Field(default_factory=list, max_length=5)


class Affirmation(Strict):
    """Une phrase de la reponse, avec son origine."""

    texte: str = Field(min_length=3, max_length=600)
    nature: Nature = Field(description="source : dit par un document ; photo : vu sur la photo ; "
                                       "hypothese : non confirme")
    sources: list[str] = Field(default_factory=list, max_length=4, description="Etiquettes S1, S2...")

    @field_validator("sources")
    @classmethod
    def etiquettes(cls, v: list[str]) -> list[str]:
        propres = [s.strip().strip("[]").upper() for s in v]
        for s in propres:
            if not re.fullmatch(r"S\d{1,2}", s):
                raise ValueError(f"etiquette de source invalide : {s!r} (attendu : S1, S2...)")
        return list(dict.fromkeys(propres))


class BrouillonReponse(Strict):
    """answer_v1 : reponse du modele, avant verification."""

    status: Literal["answered", "needs_clarification", "abstained"]
    affirmations: list[Affirmation] = Field(default_factory=list, max_length=8)
    uncertainties: list[Court] = Field(default_factory=list, max_length=6)
    clarification_question: Optional[str] = None


class Verdict(Strict):
    numero: int = Field(ge=1)
    soutenue: bool


class ControlePreuves(Strict):
    """evidence_check_v1 : chaque affirmation est-elle soutenue par le passage cite ?"""

    verdicts: list[Verdict] = Field(default_factory=list, max_length=8)


class RedactionTicket(Strict):
    """ticket_draft_v1 : seule part du ticket ecrite par le modele. Le reste est compose par le code."""

    title: str = Field(min_length=5, max_length=120)
    a_verifier: list[str] = Field(default_factory=list, max_length=3)


class BrouillonTicket(Strict):
    """Contenu complet du ticket, tel que l'humain le voit et l'approuve."""

    title: str = Field(min_length=5, max_length=120)
    description: str = Field(min_length=10, max_length=1500)


# --- Sortie verifiee, renvoyee a l'utilisateur ------------------------------------------------

class Citation(Strict):
    document_id: str
    page: int = Field(ge=1)
    element_id: str


class AffirmationVerifiee(Strict):
    texte: str
    nature: Nature
    citations: list[Citation] = Field(default_factory=list)


class ActionProposee(Strict):
    type: Literal["create_ticket"] = "create_ticket"
    equipment_id: str
    title: str
    description: str


class ReponseMaintiDoc(Strict):
    """Contrat de sortie du livrable 3 (les six premiers champs sont imposes)."""

    status: Statut
    answer: str = Field(min_length=1)
    citations: list[Citation] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    clarification_question: Optional[str] = None
    proposed_action: Optional[ActionProposee] = None
    # Detail pour l'interface : separe sources / photo / hypotheses
    affirmations: list[AffirmationVerifiee] = Field(default_factory=list)

    @model_validator(mode="after")
    def coherence(self) -> "ReponseMaintiDoc":
        if self.status == "answered" and not self.citations:
            raise ValueError("une reponse 'answered' doit avoir au moins une citation verifiee")
        if self.status == "needs_clarification" and not self.clarification_question:
            raise ValueError("'needs_clarification' exige une clarification_question")
        if (self.status == "ticket_proposed") != (self.proposed_action is not None):
            raise ValueError("proposed_action est present si et seulement si status = 'ticket_proposed'")
        return self
