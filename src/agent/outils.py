"""Client du serveur MCP. Chaque appel consomme le budget et porte un jeton de session court."""

import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from src import config
from src.acces.jetons import jeton_session
from src.generation.modele import Budget, BudgetDepasse

DELAI_OUTIL = 10.0  # secondes


class OutilIndisponible(Exception):
    """Le serveur MCP ne repond pas."""


class OutilRefuse(Exception):
    """Le serveur MCP a refuse l'appel (droits, jeton)."""


async def _appeler(outil: str, arguments: dict, utilisateur: str):
    entetes = {"Authorization": f"Bearer {jeton_session(utilisateur)}"}
    async with (httpx.AsyncClient(headers=entetes, timeout=DELAI_OUTIL) as http,
                streamable_http_client(config.MCP_URL, http_client=http) as (lecture, ecriture, _),
                ClientSession(lecture, ecriture) as session):
        await session.initialize()
        return await session.call_tool(outil, arguments)


def appeler(outil: str, arguments: dict, utilisateur: str, budget: Budget) -> dict:
    budget.consommer_mcp()
    delai = min(DELAI_OUTIL, budget.restant())
    try:
        resultat = asyncio.run(asyncio.wait_for(_appeler(outil, arguments, utilisateur), delai))
    except Exception as e:  # reseau, delai, protocole : meme issue pour l'agent
        if budget.restant() <= 0:
            raise BudgetDepasse(f"temps maximal atteint ({budget.secondes_max:.0f} s)") from e
        raise OutilIndisponible(outil) from e
    texte = "".join(c.text for c in resultat.content if c.type == "text")
    if resultat.isError:
        raise OutilRefuse(texte)
    return json.loads(texte)
