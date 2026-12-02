"""Format commun d'un element indexe par MaintiDoc.

Ce fichier est le contrat entre l'ingestion (qui produit les elements)
et la recherche (qui les lit depuis Qdrant). Les regles de fabrication
sont decrites dans docs/conventions.md.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

TypeElement = Literal["texte", "tableau", "figure", "page", "photo"]
Famille = Literal["batteries", "ecrans"]
Langue = Literal["fr", "en"]
GroupeAcces = Literal["techniciens_batteries", "techniciens_ecrans", "responsables"]

# Types d'elements qui doivent avoir une image (envoyee au VLM en semaine 3
# et encodee par CLIP). Les tableaux ont aussi une image (capture de la zone).
TYPES_AVEC_IMAGE = {"tableau", "figure", "page", "photo"}


class Element(BaseModel):
    """Un morceau recherchable du corpus : passage, tableau, figure, page ou photo."""

    element_id: str = Field(
        description="<document_id>_p<page>_<type>_<numero>, ou <document_id>_p<page>_page",
        examples=["manuel_bat_a01_p3_tableau_1"],
    )
    document_id: str = Field(description="Repris de inventaire.csv")
    version: str = Field(description="Reprise de inventaire.csv, ex. 'v1.3 (2025-04)'")
    page: int = Field(ge=1, description="Numero de page a partir de 1 (1 pour une photo)")
    type_element: TypeElement
    contenu: str = Field(
        description="Texte indexe par BGE-M3 : passage, tableau en Markdown, "
        "legende + etiquettes d'une figure, texte (ou OCR) d'une page, "
        "description d'une photo"
    )
    titre_section: Optional[str] = Field(
        default=None, description="Titre de la section d'origine, ex. '3. Voyants de la station de charge'"
    )
    legende: Optional[str] = Field(
        default=None, description="Legende d'un tableau ou d'une figure, ex. 'Tableau 3.1 : etats du voyant'"
    )
    image_path: Optional[str] = Field(
        default=None, description="Cle de l'image dans le stockage d'objets, ex. 'figures/manuel_bat_a01_p3_figure_1.png'"
    )
    bbox: Optional[list[float]] = Field(
        default=None, description="Zone [x0, y0, x1, y1] dans la page (points PDF), pour tableaux et figures"
    )
    equipement_id: list[str] = Field(min_length=1, description="Ex. ['BAT-A-01', 'BAT-B-02']")
    famille: Famille
    groupes_acces: list[GroupeAcces] = Field(min_length=1)
    langue: Langue
    ocr: bool = Field(default=False, description="True si le contenu vient de l'OCR (pdf_scanne)")

    @field_validator("contenu")
    @classmethod
    def contenu_non_vide(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("le contenu d'un element ne peut pas etre vide")
        return v

    @model_validator(mode="after")
    def coherence(self) -> "Element":
        if not self.element_id.startswith(f"{self.document_id}_p{self.page}_"):
            raise ValueError(
                f"element_id '{self.element_id}' doit commencer par '{self.document_id}_p{self.page}_'"
            )
        if self.type_element in TYPES_AVEC_IMAGE and not self.image_path:
            raise ValueError(f"un element de type '{self.type_element}' doit avoir un image_path")
        if self.type_element == "texte" and self.image_path:
            raise ValueError("un element de type 'texte' n'a pas d'image_path")
        return self


def separer_liste(valeur: str) -> list[str]:
    """Transforme une cellule de l'inventaire 'A ; B' en ['A', 'B']."""
    return [v.strip() for v in valeur.split(";") if v.strip()]
