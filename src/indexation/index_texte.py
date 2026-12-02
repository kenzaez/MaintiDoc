"""Index textuel : embeddings BGE-M3 des elements, stockes dans Qdrant.

Les metadonnees de chaque element sont stockees en payload : c'est ce qui permet
de filtrer par groupe d'acces AVANT la recherche.
"""

import time
import uuid
from functools import lru_cache

from qdrant_client import QdrantClient, models

from src.config import COLLECTION_TEXTE, DIMENSION_TEXTE, MODELE_TEXTE, QDRANT_URL
from src.schema import Element


@lru_cache(maxsize=1)
def modele_texte():
    """Charge BGE-M3 une seule fois (environ 2,3 Go telecharges au premier appel)."""
    from sentence_transformers import SentenceTransformer

    modele = SentenceTransformer(MODELE_TEXTE)
    # Nos elements font au plus ~320 tokens : inutile de garder la limite de 8192 tokens
    # de BGE-M3, qui augmente la memoire utilisee.
    modele.max_seq_length = 512
    return modele


def encoder(textes: list[str]) -> list[list[float]]:
    vecteurs = modele_texte().encode(textes, normalize_embeddings=True, batch_size=4)
    return vecteurs.tolist()


def client_qdrant() -> QdrantClient:
    return QdrantClient(url=QDRANT_URL)


def point_id(element_id: str) -> str:
    """Identifiant Qdrant stable, derive de element_id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, element_id))


def a_indexer(e: Element) -> bool:
    """Les pages d'un PDF texte repetent le texte deja indexe (texte, tableaux, figures) :
    on ne les indexe pas, pour ne pas avoir de doublons dans le top 5.
    Les pages OCR (PDF scannes) sont indexees, car ce sont leurs seuls elements."""
    return e.type_element != "page" or e.ocr


def indexer_texte(elements: list[Element]) -> None:
    a_encoder = [e for e in elements if a_indexer(e)]
    client = client_qdrant()

    # On recree la collection a chaque ingestion : l'index reflete toujours le corpus.
    if client.collection_exists(COLLECTION_TEXTE):
        client.delete_collection(COLLECTION_TEXTE)
    client.create_collection(
        COLLECTION_TEXTE,
        vectors_config=models.VectorParams(size=DIMENSION_TEXTE, distance=models.Distance.COSINE),
    )
    # Index sur les champs filtres : le filtrage par groupe reste rapide.
    for champ in ("groupes_acces", "document_id", "type_element", "famille"):
        client.create_payload_index(COLLECTION_TEXTE, champ, models.PayloadSchemaType.KEYWORD)

    print(f"\nIndexation texte : {len(a_encoder)} elements avec {MODELE_TEXTE}...")
    debut = time.perf_counter()
    vecteurs = encoder([e.contenu for e in a_encoder])
    client.upsert(
        COLLECTION_TEXTE,
        points=[
            models.PointStruct(id=point_id(e.element_id), vector=v, payload=e.model_dump())
            for e, v in zip(a_encoder, vecteurs)
        ],
    )
    print(f"Index texte pret : collection '{COLLECTION_TEXTE}', "
          f"{len(a_encoder)} points, {time.perf_counter() - debut:.1f} s")
