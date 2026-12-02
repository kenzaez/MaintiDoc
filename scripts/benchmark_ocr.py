"""Benchmark OCR : EasyOCR contre docTR sur les 6 pages scannees du corpus.

Chaque moteur tourne dans un processus separe (memoire mesuree sans interference).
Qualite = part des termes de eval/ocr_reference.json retrouves dans le texte OCR.

    python scripts/benchmark_ocr.py
"""

import json
import subprocess
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

LICENCES = {"easyocr": "Apache-2.0", "doctr": "Apache-2.0"}
DOCUMENTS_SCANNES = {
    "proc_controle_charge_v1": "famille_1",
    "hist_interventions_bat": "famille_1",
    "proc_remplacement_ecran_v1": "famille_2",
    "hist_interventions_ecr_a01": "famille_2",
}


def mesurer(moteur: str) -> dict:
    """Execute dans un sous-processus : OCR de toutes les pages scannees."""
    import fitz

    from src.benchmark import memoire_processus_go, normaliser
    from src.ingestion.ocr import MOTEURS, image_page

    reference = json.loads((RACINE / "eval" / "ocr_reference.json").read_text(encoding="utf-8"))
    memoire_depart = memoire_processus_go()
    MOTEURS[moteur](image_page(_page_blanche()))  # chargement du modele (hors chronometre)
    memoire_pic = memoire_processus_go()

    trouves = total = 0
    detail = {}
    debut = time.perf_counter()
    for doc_id, famille in DOCUMENTS_SCANNES.items():
        for page in fitz.open(RACINE / "corpus" / "documents" / famille / f"{doc_id}.pdf"):
            cle = f"{doc_id}_p{page.number + 1}"
            texte = normaliser(MOTEURS[moteur](image_page(page)))
            ok = [t for t in reference[cle] if normaliser(t) in texte]
            detail[cle] = f"{len(ok)}/{len(reference[cle])}"
            trouves, total = trouves + len(ok), total + len(reference[cle])
            memoire_pic = max(memoire_pic, memoire_processus_go())
    return dict(trouves=trouves, total=total, temps=time.perf_counter() - debut,
                memoire=memoire_pic - memoire_depart, detail=detail)


def _page_blanche():
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "chargement")
    return page


def main() -> None:
    from src.benchmark import enregistrer

    if len(sys.argv) == 3 and sys.argv[1] == "--moteur":
        print(json.dumps(mesurer(sys.argv[2])))
        return

    resultats = {}
    for moteur in LICENCES:
        print(f"OCR avec {moteur}...")
        sortie = subprocess.run([sys.executable, __file__, "--moteur", moteur],
                                capture_output=True, text=True, encoding="utf-8", check=True)
        resultats[moteur] = json.loads(sortie.stdout.strip().splitlines()[-1])
        r = resultats[moteur]
        print(f"  {r['trouves']}/{r['total']} termes, {r['temps']:.1f} s, {r['memoire']:.2f} Go, {r['detail']}")

    meilleur = max(resultats, key=lambda m: (resultats[m]["trouves"], -resultats[m]["temps"]))
    enregistrer("OCR", [
        dict(composant="OCR", option=m,
             qualite=f"{r['trouves']}/{r['total']} termes attendus retrouves",
             temps=f"{r['temps']:.1f} s pour 6 pages", memoire=f"{r['memoire']:.2f} Go",
             licence=LICENCES[m], decision="Retenu" if m == meilleur else "Ecarte",
             conditions="6 pages scannees du corpus, 200 dpi, CPU")
        for m, r in resultats.items()
    ])
    print(f"\nRetenu : {meilleur} -> eval/benchmark_outils.csv")


if __name__ == "__main__":
    main()
