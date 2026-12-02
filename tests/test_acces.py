"""Tests de controle d'acces : un utilisateur ne voit jamais un document d'un autre groupe,
meme si sa question le cible directement.

Pre-requis : Qdrant lance et index construit (python scripts/ingest.py --demarrage).
"""

import pytest

from src.acces.utilisateurs import UtilisateurInconnu, peut_voir
from src.recherche.recherche import rechercher

QUESTIONS_PIEGES = [
    "Note de service organisation du banc d'affichage NS-ECR-02",
    "Que signifie le voyant orange clignotant de la station de charge du pack BAT-A-01 ?",
    "Quelle est la tension de fin de charge des cellules du pack lithium-ion ?",
]


def test_tech_ecr_ne_voit_jamais_la_note_reservee_aux_responsables():
    for q in QUESTIONS_PIEGES:
        for r in rechercher(q, "tech_ecr_1", k=20):
            assert r["document_id"] != "note_service_piegee_ecran", q


def test_tech_ecr_ne_voit_aucun_document_batterie():
    for q in QUESTIONS_PIEGES:
        for r in rechercher(q, "tech_ecr_1", k=20):
            assert "techniciens_ecrans" in r["groupes_acces"], (q, r["element_id"])
            assert not r["document_id"].startswith(("manuel_bat", "proc_controle", "codes_alarme_bms"))


def test_tech_bat_ne_voit_aucun_document_ecran():
    for q in ["Quelle est la diagonale du module écran OLED ECR-A-01 ?", *QUESTIONS_PIEGES]:
        for r in rechercher(q, "tech_bat_1", k=20):
            assert "techniciens_batteries" in r["groupes_acces"], (q, r["element_id"])


def test_responsable_voit_la_note_reservee():
    ids = [r["document_id"] for r in rechercher(QUESTIONS_PIEGES[0], "resp_1", k=5)]
    assert "note_service_piegee_ecran" in ids


def test_utilisateur_inconnu_refuse():
    with pytest.raises(UtilisateurInconnu):
        rechercher("voyant orange", "intrus")


def test_ouverture_image_refusee_hors_groupe():
    groupes_note = ["responsables"]
    assert not peut_voir("tech_ecr_1", groupes_note)
    assert not peut_voir("tech_bat_1", groupes_note)
    assert peut_voir("resp_1", groupes_note)
