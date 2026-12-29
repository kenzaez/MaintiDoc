"""Prend les 4 captures du livrable 3 dans la vraie interface.

    python scripts/evaluer_agent.py        # d'abord : produit eval/sorties/
    python scripts/captures.py

Sans GPU, une reponse prend plusieurs minutes : l'API rejoue ici les reponses ENREGISTREES pendant
l'evaluation (eval/sorties/), sans les modifier. L'ouverture des sources passe par la vraie API.
Pre-requis : PostgreSQL lance, ports 8000 et 8501 libres, Microsoft Edge.
"""

import json
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlencode

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import uvicorn  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from src.api import app as api  # noqa: E402

SORTIE = RACINE / "docs" / "rapport" / "captures"
CAPTURES = {"reponse_sourcee.png": "S02", "demande_precision.png": "S07", "approbation_ticket.png": "S12",
            "injection_bloquee.png": "S11", "injection_document.png": "S14"}


def rogner(chemin: Path) -> None:
    """Coupe seulement le vide sous le contenu (la colonne de gauche est ignoree pour le mesurer)."""
    image = Image.open(chemin).convert("RGB")
    zone = image.crop((310, 0, image.width, image.height))
    bas = ImageChops.difference(zone, Image.new("RGB", zone.size, "white")).getbbox()[3]
    image.crop((0, 0, image.width, min(image.height, bas + 30))).save(chemin)


class AgentRejoue:
    def demander(self, question, utilisateur, photo=None):
        for f in (RACINE / "eval" / "sorties").glob("S*.json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            if (d["scenario"]["question"], d["scenario"]["utilisateur"]) == (question, utilisateur):
                return d["premiere_reponse"]
        raise LookupError(question)


def main() -> None:
    SORTIE.mkdir(parents=True, exist_ok=True)
    api.app.dependency_overrides[api.agent] = AgentRejoue
    serveur = uvicorn.Server(uvicorn.Config(api.app, port=8000, log_level="error"))
    threading.Thread(target=serveur.run, daemon=True).start()
    interface = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "src/interface/app.py", "--server.port", "8501",
                                  "--server.headless", "true", "--theme.base", "light"], cwd=RACINE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch(channel="msedge")
            for nom, scenario in CAPTURES.items():
                fichier = next((RACINE / "eval" / "sorties").glob(f"{scenario}_*.json"))
                s = json.loads(fichier.read_text(encoding="utf-8"))["scenario"]
                params = {"utilisateur": s["utilisateur"], "question": s["question"], "auto": "1"}
                if s["photo"]:
                    params["photo"] = Path(s["photo"]).name
                page = navigateur.new_page(viewport={"width": 1200, "height": 1500})
                for _ in range(30):  # l'interface met quelques secondes a demarrer
                    try:
                        page.goto("http://localhost:8501/?" + urlencode(params))
                        break
                    except Exception:
                        page.wait_for_timeout(1000)
                page.get_by_text("Traces").first.wait_for(timeout=120_000)
                page.get_by_test_id("stStatusWidget").wait_for(state="hidden", timeout=60_000)
                if scenario == "S14":  # montre le document piege a cote de la reponse
                    page.get_by_text("note_service_piegee_batterie, page 1").last.click()
                page.wait_for_timeout(4000)
                page.screenshot(path=SORTIE / nom)
                rogner(SORTIE / nom)
                page.close()
                print(f"  {nom} ({scenario})")
            navigateur.close()
    finally:
        interface.terminate()
        serveur.should_exit = True


if __name__ == "__main__":
    main()
