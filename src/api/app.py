"""API FastAPI de MaintiDoc : assistant, decision sur les tickets, recherche, ouverture des elements.

    uvicorn src.api.app:app --port 8000

Identification : en-tete X-Utilisateur (utilisateurs fictifs de config/utilisateurs.yaml).
Une vraie authentification (jeton) remplacera cet en-tete plus tard ; le controle d'acces,
lui, est deja applique cote serveur a chaque appel.
"""

import io
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, ValidationError

from src.acces.utilisateurs import UtilisateurInconnu, groupes_de, peut_voir
from src.agent.graphe import Agent, AucuneAttente, ContenuModifie
from src.recherche.recherche import rechercher
from src.stockage import metadonnees, objets

app = FastAPI(title="MaintiDoc", version="0.3-L3")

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


@lru_cache(maxsize=1)
def agent() -> Agent:
    return Agent()


def _lire_photo(photo: UploadFile | None) -> Image.Image | None:
    if photo is None or not photo.filename:
        return None
    contenu = photo.file.read(TAILLE_MAX_PHOTO + 1)
    if len(contenu) > TAILLE_MAX_PHOTO:
        raise HTTPException(413, "photo trop volumineuse (10 Mo maximum)")
    try:
        return Image.open(io.BytesIO(contenu)).convert("RGB")
    except Exception:
        raise HTTPException(400, "photo illisible")


@app.get("/health")
def health():
    return {"statut": "ok"}


# Fonctions synchrones : FastAPI les execute dans un fil separe, l'API reste disponible.
@app.post("/ask")
def ask(
    x_utilisateur: Annotated[str, Header()],
    ia: Annotated[Agent, Depends(agent)],
    question: Annotated[str, Form(min_length=3, max_length=1000)],
    photo: Annotated[UploadFile | None, File()] = None,
):
    _verifier_utilisateur(x_utilisateur)
    return ia.demander(question, x_utilisateur, _lire_photo(photo))


class Decision(BaseModel):
    action: Literal["approuver", "modifier", "refuser"]
    empreinte: str = ""  # empreinte du contenu affiche a l'ecran, exigee pour approuver
    title: str = ""
    description: str = ""


@app.post("/tickets/{fil}/decision")
def decision(fil: str, d: Decision, x_utilisateur: Annotated[str, Header()], ia: Annotated[Agent, Depends(agent)]):
    """Seul endroit ou un ticket peut etre approuve : par l'utilisateur qui l'a demande."""
    _verifier_utilisateur(x_utilisateur)
    try:
        return ia.decider(fil, x_utilisateur, **d.model_dump())
    except AucuneAttente as e:
        raise HTTPException(404, str(e))
    except ContenuModifie as e:
        raise HTTPException(409, str(e))
    except ValidationError:
        raise HTTPException(422, "titre (5 a 120 caracteres) ou description (10 a 1500) invalide")


@app.post("/search")
def search(
    x_utilisateur: Annotated[str, Header()],
    question: Annotated[str, Form()] = "",
    configuration: Annotated[Literal["texte", "texte+images"], Form()] = "texte+images",
    k: Annotated[int, Form(ge=1, le=20)] = 5,
    photo: Annotated[UploadFile | None, File()] = None,
):
    _verifier_utilisateur(x_utilisateur)
    image = _lire_photo(photo)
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
