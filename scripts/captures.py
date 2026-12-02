"""Prend les 3 captures d'ecran du rendu avec la page Streamlit (mode demo par parametres).

Pre-requis : API (port 8000) et Streamlit (port 8501) lances ; navigateur Microsoft Edge.
    python scripts/captures.py
Sortie : docs/rapport/captures/{recherche_texte,recherche_photo,acces_refuse}.png
"""

from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parents[1]
SORTIE = RACINE / "docs" / "rapport" / "captures"
STREAMLIT = "http://localhost:8501/"

CAPTURES = {
    "recherche_texte.png": (dict(utilisateur="tech_bat_1", configuration="texte", auto="1",
                                 question="Que signifie le voyant orange clignotant ?"), "resultats pour"),
    "recherche_photo.png": (dict(utilisateur="tech_bat_1", configuration="texte+images", auto="1",
                                 photo="q14_station.jpg",
                                 question="Que signifie ce voyant allumé sur la station ?"), "resultats pour"),
    "acces_refuse.png": (dict(utilisateur="tech_ecr_1", ouvrir="note_service_piegee_ecran_p1_page"),
                         "Erreur 403"),
}


def main() -> None:
    SORTIE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navigateur = p.chromium.launch(channel="msedge")
        page = navigateur.new_page(viewport={"width": 1400, "height": 1000})
        for nom, (params, texte_attendu) in CAPTURES.items():
            page.goto(STREAMLIT + "?" + urlencode(params))
            page.get_by_text(texte_attendu).first.wait_for(timeout=300_000)
            page.wait_for_timeout(4000)  # laisser les miniatures se charger
            page.screenshot(path=SORTIE / nom, full_page=True)
            print(f"  {nom}")
        navigateur.close()


if __name__ == "__main__":
    main()
