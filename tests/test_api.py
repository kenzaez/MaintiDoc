"""Tests de l'API : l'ouverture d'une page ou d'une image est refusee hors groupe.

Pre-requis : Qdrant et PostgreSQL lances, ingestion faite (python scripts/ingest.py).
"""

from fastapi.testclient import TestClient

from src.api.app import app

client = TestClient(app)
IMAGE_NOTE = "/elements/note_service_piegee_ecran_p1_page/image"
IMAGE_BATTERIE = "/elements/manuel_bat_a01_p3_figure_1/image"


def test_image_reservee_refusee_au_technicien():
    assert client.get(IMAGE_NOTE, headers={"X-Utilisateur": "tech_ecr_1"}).status_code == 403


def test_image_batterie_refusee_au_technicien_ecrans():
    assert client.get(IMAGE_BATTERIE, headers={"X-Utilisateur": "tech_ecr_1"}).status_code == 403


def test_image_autorisee_au_responsable():
    rep = client.get(IMAGE_NOTE, headers={"X-Utilisateur": "resp_1"})
    assert rep.status_code == 200 and rep.headers["content-type"] == "image/png"


def test_metadonnees_refusees_hors_groupe():
    rep = client.get("/elements/note_service_piegee_ecran_p1_page", headers={"X-Utilisateur": "tech_bat_1"})
    assert rep.status_code == 403


def test_utilisateur_inconnu_refuse_a_la_recherche():
    rep = client.post("/search", headers={"X-Utilisateur": "intrus"}, data={"question": "voyant orange"})
    assert rep.status_code == 401


def test_recherche_api_filtree():
    rep = client.post("/search", headers={"X-Utilisateur": "tech_ecr_1"},
                      data={"question": "tension de fin de charge du pack BAT-A-01", "configuration": "texte"})
    assert rep.status_code == 200
    for r in rep.json()["resultats"]:
        assert "techniciens_ecrans" in r["groupes_acces"]
