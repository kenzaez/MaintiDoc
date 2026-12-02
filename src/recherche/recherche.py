"""Recherche multimodale filtree par groupe d'acces.

1. Le filtre d'acces de l'utilisateur est construit en premier (utilisateur inconnu = refus).
2. Recherche textuelle (BGE-M3) et recherche visuelle (question -> figures, encodeur texte-image),
   toutes deux avec le filtre dans la requete Qdrant.
3. Si une photo est fournie : recherche des figures et photos similaires a la photo.
4. Fusion des listes par Reciprocal Rank Fusion (RRF) et restitution des k meilleurs.
"""

from typing import Literal

from PIL import Image

from src.acces.utilisateurs import filtre_acces
from src.config import COLLECTION_IMAGE, COLLECTION_TEXTE, RRF_K
from src.indexation.index_texte import client_qdrant, encoder

Configuration = Literal["texte", "texte+images"]
CANDIDATS_PAR_LISTE = 20


def _chercher(collection: str, vecteur, filtre, limite: int) -> list:
    return client_qdrant().query_points(
        collection, query=list(vecteur), query_filter=filtre, limit=limite, with_payload=True,
    ).points


def fusion_rrf(listes: dict[str, list], k: int = RRF_K) -> list[dict]:
    """score(element) = somme sur les listes de 1 / (k + rang). Un element present dans
    plusieurs listes (ex. trouve par le texte ET par l'image) remonte."""
    scores: dict[str, dict] = {}
    for source, points in listes.items():
        for rang, p in enumerate(points, start=1):
            eid = p.payload["element_id"]
            entree = scores.setdefault(eid, {"payload": p.payload, "score": 0.0, "sources": {},
                                             "similarite": p.score})
            entree["score"] += 1 / (k + rang)
            entree["sources"][source] = rang
    return sorted(scores.values(), key=lambda e: e["score"], reverse=True)


def rechercher(question: str, utilisateur: str, k: int = 5, photo: Image.Image | None = None,
               configuration: Configuration = "texte+images") -> list[dict]:
    """Renvoie les k elements les plus pertinents que l'utilisateur a le droit de voir."""
    filtre = filtre_acces(utilisateur)  # leve UtilisateurInconnu avant toute recherche
    listes = {}

    if question.strip():
        listes["texte"] = _chercher(COLLECTION_TEXTE, encoder([question])[0], filtre, CANDIDATS_PAR_LISTE)

    if configuration == "texte+images":
        from src.indexation.index_image import encodeur_image

        enc = encodeur_image()
        if question.strip():
            listes["visuel"] = _chercher(COLLECTION_IMAGE, enc.textes([question])[0], filtre,
                                         CANDIDATS_PAR_LISTE)
        if photo is not None:
            listes["photo"] = _chercher(COLLECTION_IMAGE, enc.images([photo.convert("RGB")])[0],
                                        filtre, CANDIDATS_PAR_LISTE)

    resultats = []
    for rang, e in enumerate(fusion_rrf(listes)[:k], start=1):
        p = e["payload"]
        resultats.append({
            "rang": rang,
            # Une seule liste : score = similarite cosinus ; plusieurs listes : score RRF
            "score": round(e["similarite"] if len(listes) == 1 else e["score"], 4),
            "sources": e["sources"],  # rang de l'element dans chaque liste avant fusion
            "document_id": p["document_id"],
            "page": p["page"],
            "type_element": p["type_element"],
            "element_id": p["element_id"],
            "extrait": p["contenu"][:200],
            "image_path": p["image_path"],
            "groupes_acces": p["groupes_acces"],
        })
    return resultats
