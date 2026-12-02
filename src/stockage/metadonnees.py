"""Metadonnees dans PostgreSQL : documents (inventaire) et elements (src/schema.py).

PostgreSQL est la source de verite pour l'ouverture d'un element : avant de renvoyer
une image ou une page, l'API y lit les groupes d'acces de l'element.
"""

import json

import psycopg

from src.config import POSTGRES
from src.schema import Element

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    document_id   TEXT PRIMARY KEY,
    fichier       TEXT NOT NULL,
    titre         TEXT NOT NULL,
    famille       TEXT NOT NULL,
    version       TEXT NOT NULL,
    format        TEXT NOT NULL,
    langue        TEXT NOT NULL,
    groupes_acces TEXT[] NOT NULL,
    usage_test    TEXT
);
CREATE TABLE IF NOT EXISTS elements (
    element_id    TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    page          INTEGER NOT NULL,
    type_element  TEXT NOT NULL,
    image_path    TEXT,
    groupes_acces TEXT[] NOT NULL,
    donnees       JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS elements_document ON elements(document_id);
"""


def connexion() -> psycopg.Connection:
    return psycopg.connect(**POSTGRES)


def enregistrer(inventaire: dict[str, dict], elements: list[Element]) -> None:
    """Remplace le contenu des tables par l'ingestion courante."""
    from src.schema import separer_liste

    ids_documents = {e.document_id for e in elements}
    with connexion() as cnx, cnx.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("TRUNCATE elements, documents")
        cur.executemany(
            "INSERT INTO documents VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (l["document_id"], l["fichier"], l["titre"], l["famille_equipement"], l["version"],
                 l["format"], l["langue"], separer_liste(l["groupe_acces"]), l["usage_test"])
                for d, l in inventaire.items() if d in ids_documents
            ],
        )
        cur.executemany(
            "INSERT INTO elements VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [
                (e.element_id, e.document_id, e.page, e.type_element, e.image_path,
                 e.groupes_acces, json.dumps(e.model_dump(), ensure_ascii=False))
                for e in elements
            ],
        )
    print(f"PostgreSQL : {len(ids_documents)} documents, {len(elements)} elements enregistres")


def lire_element(element_id: str) -> Element | None:
    with connexion() as cnx, cnx.cursor() as cur:
        cur.execute("SELECT donnees FROM elements WHERE element_id = %s", (element_id,))
        ligne = cur.fetchone()
    return Element(**ligne[0]) if ligne else None
