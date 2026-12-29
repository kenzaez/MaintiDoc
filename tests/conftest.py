"""Outils communs aux tests de l'agent : faux modele, base isolee, vrai serveur MCP."""

import json
import socket
import threading
import time

import psycopg
import pytest
import uvicorn
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from src import config
from src.agent import graphe
from src.generation import reponse as rep
from src.generation import suivi
from src.generation.verification import Source
from src.schema import Element
from src.stockage import atelier, metadonnees

SCHEMA_TEST = "test_atelier"  # schema PostgreSQL jetable : les vrais tickets ne sont jamais touches


class FauxModele:
    """Rejoue des sorties ecrites a l'avance et garde les messages recus."""

    def __init__(self, *sorties):
        self.sorties = list(sorties)
        self.recus = []

    def invoke(self, messages, **options):
        self.recus.append(messages)
        s = self.sorties.pop(0)
        if isinstance(s, Exception):
            raise s
        return AIMessage(s if isinstance(s, str) else json.dumps(s))


def _connexion_test():
    return psycopg.connect(**config.POSTGRES, options=f"-c search_path={SCHEMA_TEST}")


@pytest.fixture(scope="session")
def serveur_mcp():
    """Vrai serveur MCP, en HTTP, sur un port libre."""
    from src.mcp_server.serveur import mcp

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    serveur = uvicorn.Server(uvicorn.Config(mcp.streamable_http_app(), port=port, log_level="error"))
    threading.Thread(target=serveur.run, daemon=True).start()
    while not serveur.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    serveur.should_exit = True


@pytest.fixture
def base(monkeypatch, serveur_mcp):
    """Tables d'atelier neuves dans un schema a part."""
    with psycopg.connect(**config.POSTGRES) as cnx:
        cnx.execute(f"DROP SCHEMA IF EXISTS {SCHEMA_TEST} CASCADE")
        cnx.execute(f"CREATE SCHEMA {SCHEMA_TEST}")
    monkeypatch.setattr(metadonnees, "connexion", _connexion_test)
    monkeypatch.setattr(config, "MCP_URL", serveur_mcp)
    atelier.initialiser()

    def lire(sql, *parametres):
        with _connexion_test() as cnx:
            return cnx.execute(sql, parametres).fetchall()

    yield lire
    with psycopg.connect(**config.POSTGRES) as cnx:
        cnx.execute(f"DROP SCHEMA {SCHEMA_TEST} CASCADE")


MANUEL = Element(element_id="manuel_station_charge_bat_p2_texte_1", document_id="manuel_station_charge_bat", version="v2.1",
                 page=2, type_element="texte", famille="batteries", equipement_id=["BAT-A-01"], langue="fr",
                 groupes_acces=["techniciens_batteries", "responsables"],
                 contenu="Rouge fixe : défaut BMS. Tout pack ayant déclenché un voyant rouge doit faire l'objet d'un ticket.")
REDACTION = {"status": "answered", "affirmations": [
    {"texte": "Un pack ayant déclenché un voyant rouge doit faire l'objet d'un ticket.", "nature": "source",
     "sources": ["S1"]}]}
VERDICT = {"verdicts": [{"numero": 1, "soutenue": True}]}
TICKET = {"title": "BAT-A-01 : voyant rouge fixe", "a_verifier": ["Lire le code BMS affiché"]}


@pytest.fixture
def agent(base, monkeypatch):
    """agent(sorties..., sources=[...]) : agent complet, seul le modele et la recherche sont simules."""

    def _agent(*sorties, sources=(MANUEL,)):
        elements = {e.element_id: e for e in sources}
        monkeypatch.setattr(metadonnees, "lire_element", elements.get)
        monkeypatch.setattr(rep, "rechercher_sources",
                            lambda *a, **k: [Source(f"S{n}", e) for n, e in enumerate(sources, 1)])
        monkeypatch.setattr(rep, "equipements_inaccessibles", lambda *a: set())
        monkeypatch.setattr(suivi, "version_index", lambda: "test")
        monkeypatch.setattr(suivi, "enregistrer", lambda **k: None)
        return graphe.Agent(modele=FauxModele(*sorties), sauvegarde=InMemorySaver())

    return _agent
