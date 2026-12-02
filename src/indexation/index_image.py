"""Index visuel : figures, schemas et photos encodes par un encodeur texte-image
multilingue (compatible CLIP), stockes dans Qdrant.

Deux encodeurs sont compares dans scripts/benchmark_clip.py :
- "clip-multilingue" : sentence-transformers/clip-ViT-B-32-multilingual-v1 (texte)
                       + clip-ViT-B-32 (image), meme espace de 512 dimensions
- "siglip2"          : google/siglip2-base-patch16-224 (texte et image multilingues, 768 dimensions)
"""

import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from qdrant_client import models

from src.config import COLLECTION_IMAGE, DOSSIER_OBJETS, MODELE_IMAGE
from src.indexation.index_texte import client_qdrant, point_id
from src.schema import Element

TYPES_INDEX_VISUEL = {"figure", "photo"}

ENCODEURS = {
    "clip-multilingue": {
        "texte": "sentence-transformers/clip-ViT-B-32-multilingual-v1",
        "image": "sentence-transformers/clip-ViT-B-32",
        "dimension": 512,
        "licence": "Apache-2.0",
    },
    "siglip2": {
        "texte": "google/siglip2-base-patch16-224",
        "image": "google/siglip2-base-patch16-224",
        "dimension": 768,
        "licence": "Apache-2.0",
    },
}


def _normaliser(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v, axis=1, keepdims=True)


class EncodeurImage:
    """Encode des textes et des images dans le meme espace vectoriel."""

    def __init__(self, nom: str):
        self.nom = nom
        self.info = ENCODEURS[nom]
        self.dimension = self.info["dimension"]
        if nom == "clip-multilingue":
            from sentence_transformers import SentenceTransformer

            self._texte = SentenceTransformer(self.info["texte"])
            self._image = SentenceTransformer(self.info["image"])
        else:
            from transformers import AutoModel, AutoProcessor

            self._modele = AutoModel.from_pretrained(self.info["image"]).eval()
            self._processeur = AutoProcessor.from_pretrained(self.info["image"])

    def textes(self, textes: list[str]) -> np.ndarray:
        if self.nom == "clip-multilingue":
            return _normaliser(self._texte.encode(textes))
        import torch

        entrees = self._processeur(text=textes, padding="max_length", max_length=64,
                                   truncation=True, return_tensors="pt")
        with torch.no_grad():
            sortie = self._modele.get_text_features(**entrees)
        return _normaliser(_tenseur(sortie))

    def images(self, images: list[Image.Image]) -> np.ndarray:
        if self.nom == "clip-multilingue":
            return _normaliser(self._image.encode(images))
        import torch

        entrees = self._processeur(images=images, return_tensors="pt")
        with torch.no_grad():
            sortie = self._modele.get_image_features(**entrees)
        return _normaliser(_tenseur(sortie))


def _tenseur(sortie) -> np.ndarray:
    """Selon la version de transformers, get_*_features renvoie un tenseur ou un objet."""
    if hasattr(sortie, "pooler_output"):
        sortie = sortie.pooler_output
    return sortie.detach().cpu().numpy()


@lru_cache(maxsize=2)
def encodeur_image(nom: str = MODELE_IMAGE) -> EncodeurImage:
    return EncodeurImage(nom)


def ouvrir_image(cle: str, dossier: Path = DOSSIER_OBJETS) -> Image.Image:
    return Image.open(dossier / cle).convert("RGB")


def indexer_images(elements: list[Element], nom_modele: str = MODELE_IMAGE,
                   collection: str = COLLECTION_IMAGE) -> None:
    visuels = [e for e in elements if e.type_element in TYPES_INDEX_VISUEL]
    enc = encodeur_image(nom_modele)
    client = client_qdrant()
    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection,
        vectors_config=models.VectorParams(size=enc.dimension, distance=models.Distance.COSINE),
    )
    for champ in ("groupes_acces", "document_id", "type_element", "famille"):
        client.create_payload_index(collection, champ, models.PayloadSchemaType.KEYWORD)

    print(f"\nIndexation visuelle : {len(visuels)} figures et photos avec {nom_modele}...")
    debut = time.perf_counter()
    vecteurs = enc.images([ouvrir_image(e.image_path) for e in visuels])
    client.upsert(collection, points=[
        models.PointStruct(id=point_id(e.element_id), vector=v.tolist(), payload=e.model_dump())
        for e, v in zip(visuels, vecteurs)
    ])
    print(f"Index visuel pret : collection '{collection}', {len(visuels)} points, "
          f"{time.perf_counter() - debut:.1f} s")
