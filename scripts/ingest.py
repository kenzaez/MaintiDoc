"""Relance toute l'ingestion depuis le dossier du corpus.

Exemples :
    python scripts/ingest.py --corpus corpus/                 # tout le corpus
    python scripts/ingest.py --corpus corpus/ --demarrage     # les 5 documents de depart
    python scripts/ingest.py --corpus corpus/ --sans-index    # extraction seulement

Sorties :
    data/elements.jsonl   un element par ligne (format src/schema.py)
    data/objets/          images (tableaux/, figures/, pages/, photos/)
    PostgreSQL            tables documents et elements
    Qdrant                index texte (BGE-M3) et index visuel (encodeur texte-image)
"""

import argparse
import shutil
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from src.config import DOSSIER_OBJETS  # noqa: E402
from src.ingestion.extraction import charger_inventaire, extraire_document  # noqa: E402

DOCUMENTS_DEMARRAGE = [
    "manuel_bat_a01",
    "proc_controle_charge_v1",
    "manuel_ecr_a01",
    "note_service_piegee_ecran",
    "photo_ecran_a_01",
]


def _deja_indexe() -> bool:
    from src.config import COLLECTION_IMAGE, COLLECTION_TEXTE
    from src.indexation.index_texte import client_qdrant
    from src.stockage.metadonnees import connexion

    with connexion() as cnx:
        if cnx.execute("SELECT to_regclass('elements')").fetchone()[0] is None:
            return False
        if cnx.execute("SELECT count(*) FROM elements").fetchone()[0] == 0:
            return False
    client = client_qdrant()
    return DOSSIER_OBJETS.exists() and all(client.collection_exists(c) for c in (COLLECTION_TEXTE, COLLECTION_IMAGE))


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingestion du corpus MaintiDoc")
    parser.add_argument("--corpus", type=Path, default=RACINE / "corpus")
    parser.add_argument("--sortie", type=Path, default=RACINE / "data")
    parser.add_argument("--demarrage", action="store_true", help="seulement les 5 documents de depart")
    parser.add_argument("--documents", help="liste de document_id separes par des virgules")
    parser.add_argument("--sans-index", action="store_true", help="ni Qdrant ni PostgreSQL")
    parser.add_argument("--si-vide", action="store_true", help="ne fait rien si le corpus est deja indexe (Docker)")
    args = parser.parse_args()

    if args.si_vide and _deja_indexe():
        print("Corpus deja indexe : rien a faire.")
        return

    inventaire = charger_inventaire(args.corpus)
    if args.documents:
        ids = [d.strip() for d in args.documents.split(",")]
    elif args.demarrage:
        ids = DOCUMENTS_DEMARRAGE
    else:
        ids = list(inventaire)

    shutil.rmtree(DOSSIER_OBJETS, ignore_errors=True)  # repartir de zero a chaque ingestion
    args.sortie.mkdir(parents=True, exist_ok=True)

    debut = time.perf_counter()
    elements = []
    for doc_id in ids:
        if doc_id not in inventaire:
            sys.exit(f"document_id inconnu dans inventaire.csv : {doc_id}")
        els = extraire_document(args.corpus, inventaire[doc_id], DOSSIER_OBJETS)
        elements.extend(els)
        types = {}
        for e in els:
            types[e.type_element] = types.get(e.type_element, 0) + 1
        print(f"  {doc_id:32s} {len(els):3d} elements {types}")

    fichier = args.sortie / "elements.jsonl"
    with open(fichier, "w", encoding="utf-8") as f:
        for e in elements:
            f.write(e.model_dump_json() + "\n")
    print(f"\n{len(ids)} documents, {len(elements)} elements extraits en "
          f"{time.perf_counter() - debut:.1f} s -> {fichier}")

    if not args.sans_index:
        indexer(inventaire, elements)
    print(f"\nIngestion terminee en {time.perf_counter() - debut:.1f} s")


def indexer(inventaire: dict, elements: list) -> None:
    """PostgreSQL, index texte puis index visuel. Les modeles OCR sont liberes avant :
    sur une machine a 16 Go, OCR + BGE-M3 en meme temps depassent la memoire disponible."""
    import gc

    from src.ingestion import ocr

    ocr._doctr.cache_clear()
    ocr._easyocr.cache_clear()
    gc.collect()

    from src.indexation.index_image import indexer_images
    from src.indexation.index_texte import indexer_texte
    from src.stockage.metadonnees import enregistrer

    enregistrer(inventaire, elements)
    indexer_texte(elements)
    indexer_images(elements)


def reindexer() -> None:
    """Reconstruit les index depuis data/elements.jsonl, sans refaire l'extraction ni l'OCR.
        python scripts/ingest.py --reindexer"""
    from src.schema import Element

    corpus = RACINE / "corpus"
    elements = [Element.model_validate_json(l)
                for l in (RACINE / "data" / "elements.jsonl").read_text(encoding="utf-8").splitlines()]
    debut = time.perf_counter()
    indexer(charger_inventaire(corpus), elements)
    print(f"\nIndexation terminee en {time.perf_counter() - debut:.1f} s")


if __name__ == "__main__" and "--reindexer" in sys.argv:
    reindexer()
elif __name__ == "__main__":
    main()
