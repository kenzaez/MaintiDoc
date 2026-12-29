"""Donnees fictives de l'atelier dans PostgreSQL : equipements, interventions, tickets, journal.

Seul le serveur MCP utilise ce module.
"""

import yaml

from src.config import RACINE
from src.stockage import metadonnees

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS equipements (
    equipement_id TEXT PRIMARY KEY,
    designation   TEXT NOT NULL,
    groupes_acces TEXT[] NOT NULL
);
CREATE TABLE IF NOT EXISTS interventions (
    intervention_id TEXT PRIMARY KEY,
    equipement_id   TEXT NOT NULL REFERENCES equipements,
    date            DATE NOT NULL,
    code            TEXT NOT NULL,
    description     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    numero          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cle_idempotence TEXT NOT NULL UNIQUE,
    equipement_id   TEXT NOT NULL REFERENCES equipements,
    titre           TEXT NOT NULL,
    description     TEXT NOT NULL,
    statut          TEXT NOT NULL DEFAULT 'ouvert',
    approuve_par    TEXT,
    cree_le         TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Evenements d'acces : metadonnees seulement, jamais le titre, la description ou un jeton.
CREATE TABLE IF NOT EXISTS journal_acces (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    moment        TIMESTAMPTZ NOT NULL DEFAULT now(),
    utilisateur   TEXT NOT NULL,
    outil         TEXT NOT NULL,
    equipement_id TEXT,
    resultat      TEXT NOT NULL
);
"""


def initialiser() -> None:
    """Cree les tables et charge config/atelier.yaml, sans toucher aux donnees existantes."""
    d = yaml.safe_load((RACINE / "config" / "atelier.yaml").read_text(encoding="utf-8"))
    with metadonnees.connexion() as cnx, cnx.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.executemany("INSERT INTO equipements VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                        [(i, e["designation"], e["groupes"]) for i, e in d["equipements"].items()])
        cur.executemany("INSERT INTO interventions VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                        d["interventions"])
        cur.executemany("INSERT INTO tickets (cle_idempotence, equipement_id, titre, description) "
                        "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", d["tickets_ouverts"])


def _lignes(sql: str, parametres: tuple) -> list[dict]:
    with metadonnees.connexion() as cnx, cnx.cursor() as cur:
        cur.execute(sql, parametres)
        colonnes = [c.name for c in cur.description]
        return [dict(zip(colonnes, ligne)) for ligne in cur]


def groupes_equipement(equipement_id: str) -> list[str] | None:
    lignes = _lignes("SELECT groupes_acces FROM equipements WHERE equipement_id = %s", (equipement_id,))
    return lignes[0]["groupes_acces"] if lignes else None


def historique(equipement_id: str) -> list[dict]:
    return _lignes("SELECT intervention_id, date::text, code, description FROM interventions "
                   "WHERE equipement_id = %s ORDER BY date DESC LIMIT 10", (equipement_id,))


def tickets_ouverts(equipement_id: str) -> list[dict]:
    return _lignes("SELECT numero, titre, description, cree_le::date::text AS cree_le FROM tickets "
                   "WHERE equipement_id = %s AND statut = 'ouvert' ORDER BY numero DESC LIMIT 10", (equipement_id,))


def creer_ticket(cle: str, equipement_id: str, titre: str, description: str, approuve_par: str) -> tuple[int, bool]:
    """(numero, cree). La contrainte UNIQUE garantit un seul ticket par approbation, meme en parallele."""
    with metadonnees.connexion() as cnx, cnx.cursor() as cur:
        cur.execute("INSERT INTO tickets (cle_idempotence, equipement_id, titre, description, approuve_par) "
                    "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (cle_idempotence) DO NOTHING RETURNING numero",
                    (cle, equipement_id, titre, description, approuve_par))
        if ligne := cur.fetchone():
            return ligne[0], True
        cur.execute("SELECT numero FROM tickets WHERE cle_idempotence = %s", (cle,))
        return cur.fetchone()[0], False


def journaliser(utilisateur: str, outil: str, equipement_id: str | None, resultat: str) -> None:
    with metadonnees.connexion() as cnx:
        cnx.execute("INSERT INTO journal_acces (utilisateur, outil, equipement_id, resultat) VALUES (%s, %s, %s, %s)",
                    (utilisateur, outil, equipement_id, resultat))
