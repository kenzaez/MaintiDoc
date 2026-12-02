"""OCR local des pages scannees. Deux moteurs, compares dans scripts/benchmark_ocr.py :
- EasyOCR (Apache-2.0)
- docTR (Apache-2.0)
Le moteur retenu est fixe par la variable d'environnement MOTEUR_OCR.
"""

import os
from functools import lru_cache

import fitz
import numpy as np

MOTEUR_OCR = os.getenv("MOTEUR_OCR", "doctr")
DPI_OCR = 200


def image_page(page: fitz.Page, dpi: int = DPI_OCR) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csRGB)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)


@lru_cache(maxsize=1)
def _easyocr():
    import easyocr

    return easyocr.Reader(["fr", "en"], gpu=False, verbose=False)


@lru_cache(maxsize=1)
def _doctr():
    from doctr.models import ocr_predictor

    return ocr_predictor(pretrained=True)


def ocr_easyocr(image: np.ndarray) -> str:
    # paragraph=True regroupe les mots en lignes / blocs, dans l'ordre de lecture
    return "\n".join(_easyocr().readtext(image, detail=0, paragraph=True))


def ocr_doctr(image: np.ndarray) -> str:
    resultat = _doctr()([image])
    lignes = []
    for bloc in resultat.pages[0].blocks:
        for ligne in bloc.lines:
            lignes.append(" ".join(mot.value for mot in ligne.words))
    return "\n".join(lignes)


MOTEURS = {"easyocr": ocr_easyocr, "doctr": ocr_doctr}


def ocr_page(page: fitz.Page, moteur: str = MOTEUR_OCR) -> str:
    return MOTEURS[moteur](image_page(page))
