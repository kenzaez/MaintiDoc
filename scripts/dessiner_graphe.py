"""Genere l'image du workflow a partir du graphe LangGraph reel (docs/diagrammes/graphe_agent.*).

Le rendu PNG utilise le service public mermaid.ink : seuls les noms des etapes lui sont envoyes.
"""

import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from src.agent.graphe import Agent  # noqa: E402

dessin = Agent(sauvegarde=InMemorySaver()).graphe.get_graph()
dossier = RACINE / "docs" / "diagrammes"
(dossier / "graphe_agent.mmd").write_text(dessin.draw_mermaid(), encoding="utf-8")
(dossier / "graphe_agent.png").write_bytes(dessin.draw_mermaid_png())
print("docs/diagrammes/graphe_agent.png")
