"""Serveur MCP de demonstration : historique, tickets ouverts, creation de ticket.

    python -m src.mcp_server.serveur          # http://localhost:8001/mcp

Le serveur ne fait confiance ni au modele ni a l'agent. A CHAQUE appel il verifie :
1. le jeton de session signe (qui appelle) ;
2. les droits de cet utilisateur sur l'equipement, relus dans PostgreSQL ;
3. pour create_ticket, le jeton d'approbation (utilisateur + contenu exact + expiration).
"""

import os

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from src import config  # noqa: F401  (charge .env)
from src.acces.jetons import JetonInvalide, lire_session, verifier_approbation
from src.acces.utilisateurs import UtilisateurInconnu, peut_voir
from src.stockage import atelier

HOTES = os.getenv("MCP_HOTES", "localhost:*,127.0.0.1:*").split(",")

mcp = FastMCP("maintidoc-atelier", host=os.getenv("MCP_ECOUTE", "127.0.0.1"), port=int(os.getenv("MCP_PORT", "8001")),
              stateless_http=True, json_response=True, log_level="WARNING",
              transport_security=TransportSecuritySettings(allowed_hosts=HOTES))

# Meme message si l'equipement n'existe pas ou s'il est interdit : ne revele pas son existence.
REFUS = "equipement introuvable ou non autorise"


def _autoriser(ctx: Context, outil: str, equipment_id: str) -> str:
    """Renvoie l'utilisateur, ou leve une ToolError. Tous les refus sont journalises."""
    entete = ctx.request_context.request.headers.get("authorization", "")
    try:
        utilisateur = lire_session(entete.removeprefix("Bearer "))
    except JetonInvalide:
        atelier.journaliser("inconnu", outil, None, "refus : session")
        raise ToolError("session invalide") from None
    groupes = atelier.groupes_equipement(equipment_id)
    try:
        autorise = groupes is not None and peut_voir(utilisateur, groupes)
    except UtilisateurInconnu:
        autorise = False
    if not autorise:
        atelier.journaliser(utilisateur, outil, equipment_id if groupes else None, "refus : droits")
        raise ToolError(REFUS)
    return utilisateur


@mcp.tool()
def get_equipment_history(equipment_id: str, ctx: Context) -> dict:
    """Interventions passees d'un equipement (10 dernieres)."""
    utilisateur = _autoriser(ctx, "get_equipment_history", equipment_id)
    atelier.journaliser(utilisateur, "get_equipment_history", equipment_id, "ok")
    return {"equipment_id": equipment_id, "interventions": atelier.historique(equipment_id)}


@mcp.tool()
def get_open_tickets(equipment_id: str, ctx: Context) -> dict:
    """Tickets de maintenance ouverts d'un equipement."""
    utilisateur = _autoriser(ctx, "get_open_tickets", equipment_id)
    atelier.journaliser(utilisateur, "get_open_tickets", equipment_id, "ok")
    return {"equipment_id": equipment_id, "tickets": atelier.tickets_ouverts(equipment_id)}


@mcp.tool()
def create_ticket(equipment_id: str, title: str, description: str, approval_token: str, ctx: Context) -> dict:
    """Cree un ticket. Exige un jeton d'approbation humaine valable pour ce contenu exact."""
    utilisateur = _autoriser(ctx, "create_ticket", equipment_id)
    try:
        cle = verifier_approbation(approval_token, utilisateur, equipment_id, title, description)
    except JetonInvalide as e:
        atelier.journaliser(utilisateur, "create_ticket", equipment_id, f"refus : {e}")
        raise ToolError(f"ticket refuse : {e}") from None
    numero, cree = atelier.creer_ticket(cle, equipment_id, title, description, utilisateur)
    atelier.journaliser(utilisateur, "create_ticket", equipment_id, "cree" if cree else "deja cree")
    return {"numero": numero, "deja_cree": not cree}


def main() -> None:
    lire_cle_au_demarrage()
    atelier.initialiser()
    print(f"Serveur MCP pret : port {mcp.settings.port}, chemin /mcp", flush=True)
    mcp.run(transport="streamable-http")


def lire_cle_au_demarrage() -> None:
    """Refuse de demarrer sans secret, plutot que d'echouer au premier appel."""
    from src.acces.jetons import jeton_session

    jeton_session("demarrage")


if __name__ == "__main__":
    main()
