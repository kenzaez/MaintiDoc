"""Compare l'extraction de la page 3 de manuel_bat_a01 au corrige ecrit a la main."""

import json
from pathlib import Path

import pytest

from src.ingestion.extraction import charger_inventaire, extraire_document

RACINE = Path(__file__).resolve().parents[1]
CORPUS = RACINE / "corpus"
CORRIGE = RACINE / "tests" / "fixtures" / "manuel_bat_a01_p3_attendu.json"


@pytest.fixture(scope="module")
def page3(tmp_path_factory):
    ligne = charger_inventaire(CORPUS)["manuel_bat_a01"]
    elements = extraire_document(CORPUS, ligne, tmp_path_factory.mktemp("objets"))
    return [e.model_dump() for e in elements if e.page == 3]


@pytest.fixture(scope="module")
def attendu():
    return json.loads(CORRIGE.read_text(encoding="utf-8"))


def test_memes_elements(page3, attendu):
    assert [e["element_id"] for e in page3] == [e["element_id"] for e in attendu]


@pytest.mark.parametrize("champ", ["type_element", "contenu", "legende", "titre_section",
                                   "image_path", "groupes_acces", "equipement_id", "famille"])
def test_champs_identiques(page3, attendu, champ):
    for obtenu, voulu in zip(page3, attendu):
        assert obtenu[champ] == voulu[champ], f"{obtenu['element_id']} : champ {champ}"


def test_pas_d_en_tete_ni_pied_de_page(page3):
    for e in page3:
        assert "Page 3 / 4" not in e["contenu"]
