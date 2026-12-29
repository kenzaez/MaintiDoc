"""Demonstration sans attente : rejoue les reponses ENREGISTREES pendant l'evaluation (eval/sorties/).

    docker compose up -d qdrant postgres
    python scripts/demo.py            # puis ouvrir http://localhost:8501

Seul le texte du modele est rejoue. Restent reels : le workflow, l'arret avant approbation, le jeton signe,
le serveur MCP, les droits et la creation du ticket. L'interface affiche un bandeau « demonstration ».
Une question hors de eval/scenarios_test.csv n'a pas de reponse enregistree.
"""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import uvicorn  # noqa: E402

from src.agent import graphe  # noqa: E402
from src.api import app as api  # noqa: E402
from src.generation import reponse as rep  # noqa: E402
from src.generation import suivi  # noqa: E402
from src.mcp_server.serveur import mcp  # noqa: E402


def enregistree(etat: dict) -> dict | None:
    for f in (RACINE / "eval" / "sorties").glob("S*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        s = d["scenario"]
        if (s["question"], s["utilisateur"]) == (etat["question"].strip(), etat["utilisateur"]):
            return d["premiere_reponse"]["reponse"]
    return None


class AgentDemo(graphe.Agent):
    def analyser_demande(self, etat, gen):
        return super().analyser_demande({**etat, "photo": None}, gen)

    def rechercher_sources(self, etat, gen):
        return {"sources": []}

    def construire_reponse(self, etat, gen):
        r = enregistree(etat)
        if r is None:
            return {"reponse": rep.abstention("Démonstration : aucune réponse enregistrée pour cette question.").model_dump()}
        if r["proposed_action"]:
            r = {**r, "status": "answered", "proposed_action": None}
        return {"reponse": r}

    def preparer_ticket(self, etat, gen):
        r = enregistree(etat)
        if r is None or not r["proposed_action"]:
            return {"erreur": "demo"}
        return graphe._proposer(etat, r["proposed_action"]["title"], r["proposed_action"]["description"])


def main() -> None:
    suivi.enregistrer = lambda **_: "demonstration"  # aucune mesure rejouee dans MLflow
    agent = AgentDemo()
    api.app.dependency_overrides[api.agent] = lambda: agent
    for app, port in ((mcp.streamable_http_app(), 8001), (api.app, 8000)):
        threading.Thread(target=uvicorn.Server(uvicorn.Config(app, port=port, log_level="error")).run, daemon=True).start()
    print("Demonstration : http://localhost:8501   (Ctrl+C pour arreter)", flush=True)
    subprocess.run([sys.executable, "-m", "streamlit", "run", "src/interface/app.py", "--server.port", "8501",
                    "--server.address", "127.0.0.1", "--server.headless", "true", "--theme.base", "light"], cwd=RACINE,
                   env={**os.environ, "MAINTIDOC_DEMO": "1"})


if __name__ == "__main__":
    main()
