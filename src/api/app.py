"""API FastAPI de MaintiDoc (livrable 2 : recherche et ouverture des elements).

    uvicorn src.api.app:app --port 8000

Identification : en-tete X-Utilisateur (utilisateurs fictifs de config/utilisateurs.yaml).
Une vraie authentification (jeton) remplacera cet en-tete plus tard ; le controle d'acces,
lui, est deja applique cote serveur a chaque appel.
"""

import io
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image

from src.acces.utilisateurs import UtilisateurInconnu, groupes_de, peut_voir
from src.recherche.recherche import rechercher
from src.stockage import metadonnees, objets

app = FastAPI(title="MaintiDoc", version="0.2-L2")

TAILLE_MAX_PHOTO = 10 * 1024 * 1024  # 10 Mo


def _verifier_utilisateur(utilisateur: str) -> None:
    try:
        groupes_de(utilisateur)
    except UtilisateurInconnu:
        raise HTTPException(401, "utilisateur inconnu")


def _element_autorise(element_id: str, utilisateur: str):
    """Lit l'element dans PostgreSQL et verifie les droits AVANT de renvoyer quoi que ce soit."""
    _verifier_utilisateur(utilisateur)
    element = metadonnees.lire_element(element_id)
    if element is None:
        raise HTTPException(404, "element introuvable")
    if not peut_voir(utilisateur, element.groupes_acces):
        raise HTTPException(403, "acces refuse : cet element n'est pas autorise pour votre groupe")
    return element


@app.get("/health")
def health():
    return {"statut": "ok"}


@app.post("/search")
async def search(
    x_utilisateur: Annotated[str, Header()],
    question: Annotated[str, Form()] = "",
    configuration: Annotated[Literal["texte", "texte+images"], Form()] = "texte+images",
    k: Annotated[int, Form(ge=1, le=20)] = 5,
    photo: Annotated[UploadFile | None, File()] = None,
):
    _verifier_utilisateur(x_utilisateur)
    image = None
    if photo is not None and photo.filename:
        contenu = await photo.read()
        if len(contenu) > TAILLE_MAX_PHOTO:
            raise HTTPException(413, "photo trop volumineuse (10 Mo maximum)")
        try:
            image = Image.open(io.BytesIO(contenu)).convert("RGB")
        except Exception:
            raise HTTPException(400, "photo illisible")
    if not question.strip() and image is None:
        raise HTTPException(400, "une question ou une photo est necessaire")

    resultats = rechercher(question, x_utilisateur, k=k, photo=image, configuration=configuration)
    for r in resultats:
        r["url_image"] = f"/elements/{r['element_id']}/image" if r["image_path"] else None
        del r["image_path"]
    return {"utilisateur": x_utilisateur, "question": question, "configuration": configuration,
            "photo": image is not None, "resultats": resultats}


@app.get("/elements/{element_id}")
def element(element_id: str, x_utilisateur: Annotated[str, Header()]):
    return _element_autorise(element_id, x_utilisateur).model_dump()


@app.get("/elements/{element_id}/image")
def element_image(element_id: str, x_utilisateur: Annotated[str, Header()]):
    e = _element_autorise(element_id, x_utilisateur)
    if not e.image_path:
        raise HTTPException(404, "cet element n'a pas d'image")
    media = "image/jpeg" if e.image_path.lower().endswith((".jpg", ".jpeg")) else "image/png"
    return Response(objets.lire(e.image_path), media_type=media)
