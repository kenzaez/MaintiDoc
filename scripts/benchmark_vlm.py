"""Compare des configurations du modele vision-langage sur les memes taches (qualite, temps, memoire, licence).

    python scripts/benchmark_vlm.py qwen2.5vl:3b-q4_K_M --decision Retenu

Une seule configuration par lancement (disque limite) : chaque ligne remplace la precedente du meme nom.
Taches : 3 questions avec passages FIXES du corpus et 3 photos. La recherche n'intervient pas : seul le
modele est mesure, avec les prompts et les schemas du projet.
"""

import argparse
import csv
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

import requests  # noqa: E402
from PIL import Image  # noqa: E402

from src import benchmark, config  # noqa: E402
from src.generation import reponse as rep  # noqa: E402
from src.generation.modele import Budget, Generateur  # noqa: E402
from src.generation.verification import Source  # noqa: E402
from src.stockage import metadonnees  # noqa: E402

COMPOSANT = "Modele vision-langage"
# question, elements fournis, termes attendus dans la reponse
QUESTIONS = [
    ("Que signifie le voyant orange clignotant de la station ?", ["manuel_bat_a01_p3_texte_1", "manuel_bat_a01_p3_tableau_1"],
     ["déséquilibre", "E04"]),
    ("À partir de quel SoH faut-il remplacer le pack BAT-A-01 ?", ["manuel_bat_a01_p1_texte_1", "manuel_bat_a01_p4_texte_1"],
     ["70"]),
    ("Que faire si la station affiche un voyant rouge fixe ?", ["manuel_station_charge_bat_p1_texte_1", "manuel_station_charge_bat_p2_tableau_1"],
     ["code BMS", "ne pas relancer"]),
]
PHOTOS = [  # photo, termes attendus dans la description
    ("q14_station.jpg", ["vert", "orange", "rouge"]),
    ("q15_schema_pack.jpg", ["BMS", "NTC1", "F1"]),
    ("q18_ecran_bleu.jpg", ["bleu"]),
]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("modele")
    p.add_argument("--decision", default="Compare")
    p.add_argument("--licence", default="Qwen Research License (usage non commercial)")
    args = p.parse_args()
    config.VLM_MODELE = args.modele
    from src.generation import modele as m

    m.VLM_MODELE = args.modele
    gen = Generateur(Budget(appels_modele_max=100, secondes_max=36_000))
    gen.executer("visual_analysis_v1", rep.AnalyseVisuelle, question="Prêt ?")  # chargement non chronometre

    trouves = total = conformes = 0
    temps = {"texte": [], "photo": []}
    taches = [("texte", q, ids, t) for q, ids, t in QUESTIONS] + [("photo", f, None, t) for f, t in PHOTOS]
    for genre, entree, ids, termes in taches:
        debut = time.perf_counter()
        try:
            if genre == "texte":
                sources = [Source(f"S{n}", metadonnees.lire_element(i)) for n, i in enumerate(ids, 1)]
                sortie = rep.rediger(gen, entree, sources)
            else:
                sortie = rep.analyser_photo(gen, "Décris cette photo.", Image.open(RACINE / "eval" / "photos" / entree))
            texte, conformes = sortie.model_dump_json(), conformes + 1
        except m.SortieNonConforme:
            texte = ""
        temps[genre].append(time.perf_counter() - debut)
        ok = [t for t in termes if benchmark.normaliser(t) in benchmark.normaliser(texte)]
        trouves, total = trouves + len(ok), total + len(termes)
        print(f"{genre:5} {temps[genre][-1]:6.1f} s  {len(ok)}/{len(termes)}  {entree}\n      {texte[:400]}", flush=True)

    memoire = "non mesuree"
    ps = requests.get(config.VLM_URL.removesuffix("/v1") + "/api/ps", timeout=10)
    if ps.ok:
        memoire = next((f"{x['size'] / 1e9:.1f} Go" for x in ps.json()["models"] if x["name"] == args.modele), memoire)
    moyenne = lambda v: sum(v) / len(v)  # noqa: E731
    ligne = {"composant": COMPOSANT, "option": args.modele,
             "qualite": f"{trouves}/{total} termes attendus ; {conformes}/{len(taches)} sorties conformes ; {gen.relances} relance(s)",
             "temps": f"{moyenne(temps['texte']):.0f} s par question, {moyenne(temps['photo']):.0f} s par photo",
             "memoire": memoire, "licence": args.licence, "decision": args.decision,
             "conditions": f"3 questions a passages fixes et 3 photos ({m.COTE_MAX_IMAGE} px), Ollama, CPU 8 coeurs, sans GPU"}
    with open(benchmark.FICHIER_BENCHMARK, encoding="utf-8") as f:
        autres = [l for l in csv.DictReader(f) if l["composant"] == COMPOSANT and l["option"] != args.modele]
    benchmark.enregistrer(COMPOSANT, autres + [ligne])
    print(ligne)


if __name__ == "__main__":
    main()
