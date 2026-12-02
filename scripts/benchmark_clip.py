"""Benchmark des encodeurs texte-image : clip-multilingue contre siglip2.

Memes conditions pour les deux : les 14 images de l'index visuel (6 figures + 8 photos),
10 questions en francais et 5 photos de test (eval/photos/). Pour chaque requete, on
regarde si une image attendue est dans le top 3. Chaque modele tourne dans un processus
separe pour mesurer sa memoire.

    python scripts/benchmark_clip.py
Pre-requis : data/elements.jsonl (python scripts/ingest.py).
"""

import json
import subprocess
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

TOP = 3
REQUETES_TEXTE = {
    "schéma interne du pack batterie avec les cellules et le BMS":
        ["manuel_bat_a01_p2_figure_1", "schema_pack_bat_a01_p1_figure_1"],
    "face avant de la station de charge avec les voyants vert, orange et rouge":
        ["manuel_bat_a01_p3_figure_1", "manuel_station_charge_bat_p1_figure_1"],
    "mire de test en grille avec un cercle au centre":
        ["manuel_ecr_a01_p2_figure_1", "photo_ecran_b_02_p1_photo"],
    "schéma de connexion entre la carte mère, la nappe, la dalle et le tactile":
        ["schema_module_ecran_p1_figure_1"],
    "écran entièrement bleu": ["photo_ecran_a_01_p1_photo"],
    "écran entièrement blanc": ["photo_ecran_a_02_p1_photo"],
    "photo d'un clavier posé sur un bureau":
        ["photo_ecran_a_03_p1_photo", "photo_ecran_a_04_p1_photo", "photo_ecran_b_01_p1_photo"],
    "image avec une forte dominante verte": ["photo_ecran_b_01_p1_photo"],
    "lecteur vidéo en écran partagé": ["photo_ecran_b_03_p1_photo"],
    "menu des paramètres du téléphone avec la liste des applications": ["photo_ecran_b_04_p1_photo"],
}
REQUETES_PHOTO = {
    "q14_station.jpg": ["manuel_station_charge_bat_p1_figure_1", "manuel_bat_a01_p3_figure_1"],
    "q15_schema_pack.jpg": ["schema_pack_bat_a01_p1_figure_1", "manuel_bat_a01_p2_figure_1"],
    "q16_mire_grille.jpg": ["manuel_ecr_a01_p2_figure_1", "photo_ecran_b_02_p1_photo"],
    "q17_schema_ecran.jpg": ["schema_module_ecran_p1_figure_1"],
    "q18_ecran_bleu.jpg": ["photo_ecran_a_01_p1_photo"],
}


def mesurer(nom: str) -> dict:
    import numpy as np
    from PIL import Image

    from src.benchmark import memoire_processus_go
    from src.indexation.index_image import TYPES_INDEX_VISUEL, EncodeurImage, ouvrir_image
    from src.schema import Element

    elements = [Element.model_validate_json(l) for l in
                (RACINE / "data" / "elements.jsonl").read_text(encoding="utf-8").splitlines()]
    visuels = [e for e in elements if e.type_element in TYPES_INDEX_VISUEL]
    ids = [e.element_id for e in visuels]

    memoire_depart = memoire_processus_go()
    enc = EncodeurImage(nom)
    debut = time.perf_counter()
    index = enc.images([ouvrir_image(e.image_path) for e in visuels])
    q_texte = enc.textes(list(REQUETES_TEXTE))
    q_photo = enc.images([Image.open(RACINE / "eval" / "photos" / p).convert("RGB") for p in REQUETES_PHOTO])
    duree = time.perf_counter() - debut
    memoire = memoire_processus_go() - memoire_depart

    def evaluer(requetes: np.ndarray, attendus: list[list[str]]) -> tuple[int, dict]:
        ok, detail = 0, {}
        for i, (vec, att) in enumerate(zip(requetes, attendus)):
            top = [ids[j] for j in np.argsort(-index @ vec)[:TOP]]
            trouve = any(a in top for a in att)
            ok += trouve
            detail[i] = top[0]
        return ok, detail

    ok_texte, _ = evaluer(q_texte, list(REQUETES_TEXTE.values()))
    ok_photo, _ = evaluer(q_photo, list(REQUETES_PHOTO.values()))
    return dict(texte=ok_texte, photo=ok_photo, temps=duree, memoire=memoire, n_images=len(ids))


def main() -> None:
    from src.benchmark import enregistrer
    from src.indexation.index_image import ENCODEURS

    if len(sys.argv) == 3 and sys.argv[1] == "--modele":
        print(json.dumps(mesurer(sys.argv[2])))
        return

    resultats = {}
    for nom in ENCODEURS:
        print(f"Encodeur {nom}...")
        sortie = subprocess.run([sys.executable, __file__, "--modele", nom], capture_output=True,
                                text=True, encoding="utf-8")
        if sortie.returncode != 0:
            sys.exit(sortie.stderr[-2000:])
        r = resultats[nom] = json.loads(sortie.stdout.strip().splitlines()[-1])
        print(f"  texte {r['texte']}/{len(REQUETES_TEXTE)}, photo {r['photo']}/{len(REQUETES_PHOTO)}, "
              f"{r['temps']:.1f} s, {r['memoire']:.2f} Go")

    total = lambda r: r["texte"] + r["photo"]  # noqa: E731
    meilleur = max(resultats, key=lambda n: (total(resultats[n]), -resultats[n]["temps"]))
    enregistrer("Encodeur texte-image", [
        dict(composant="Encodeur texte-image", option=f"{n} ({ENCODEURS[n]['image']})",
             qualite=(f"{total(r)}/{len(REQUETES_TEXTE) + len(REQUETES_PHOTO)} requetes avec une image "
                      f"attendue dans le top {TOP} (question FR {r['texte']}/{len(REQUETES_TEXTE)}, "
                      f"photo {r['photo']}/{len(REQUETES_PHOTO)})"),
             temps=f"{r['temps']:.1f} s ({r['n_images']} images + 15 requetes)",
             memoire=f"{r['memoire']:.2f} Go", licence=ENCODEURS[n]["licence"],
             decision="Retenu" if n == meilleur else "Ecarte",
             conditions="14 images du corpus (6 figures, 8 photos), 10 questions FR, 5 photos, CPU")
        for n, r in resultats.items()
    ])
    print(f"\nRetenu : {meilleur} -> eval/benchmark_outils.csv")


if __name__ == "__main__":
    main()
