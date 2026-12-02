"""Outils communs aux benchmarks (OCR, encodeur texte-image)."""

import csv
import os
import unicodedata
from pathlib import Path

import psutil

FICHIER_BENCHMARK = Path(__file__).resolve().parents[1] / "eval" / "benchmark_outils.csv"
COLONNES = ["composant", "option", "qualite", "temps", "memoire", "licence", "decision", "conditions"]


def normaliser(texte: str) -> str:
    """Minuscules, sans accents ni espaces : compare le contenu, pas la mise en forme."""
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return "".join(sans_accents.lower().split())


def memoire_processus_go() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / 1024**3


def enregistrer(composant: str, lignes: list[dict]) -> None:
    """Remplace les lignes d'un composant dans eval/benchmark_outils.csv."""
    existantes = []
    if FICHIER_BENCHMARK.exists():
        with open(FICHIER_BENCHMARK, encoding="utf-8") as f:
            existantes = [l for l in csv.DictReader(f) if l["composant"] != composant]
    FICHIER_BENCHMARK.parent.mkdir(parents=True, exist_ok=True)
    with open(FICHIER_BENCHMARK, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLONNES)
        w.writeheader()
        w.writerows(existantes + lignes)
