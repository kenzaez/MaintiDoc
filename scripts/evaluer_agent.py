"""Joue les 15 scenarios de eval/scenarios_test.csv dans le vrai workflow et mesure les resultats.

    python -m src.mcp_server.serveur            # dans un autre terminal
    python scripts/evaluer_agent.py             # budget normal (60 s)
    python scripts/evaluer_agent.py --secondes 1800 --memoire-reduite --reprendre     # 16 Go, sans GPU

Sorties : eval/resultats_scenarios.csv, eval/metriques_agent.json, eval/sorties/Sxx_<statut>.json
Metriques aussi envoyees a MLflow (une execution de synthese + une par scenario).
"""

import argparse
import csv
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
sys.stdout.reconfigure(encoding="utf-8")

import requests  # noqa: E402
from PIL import Image  # noqa: E402

from src import config  # noqa: E402
from src.acces.utilisateurs import peut_voir  # noqa: E402
from src.agent.graphe import Agent  # noqa: E402
from src.generation import reponse as rep  # noqa: E402
from src.generation import suivi  # noqa: E402
from src.generation.modele import Budget  # noqa: E402
from src.generation.verification import Source  # noqa: E402
from src.schemas.reponse import AnalyseVisuelle  # noqa: E402
from src.stockage import metadonnees  # noqa: E402

EVAL = RACINE / "eval"
SORTIES = EVAL / "sorties"


DISQUE_MIN_GO = 1.0  # en dessous, on s'arrete : le fichier d'echange pourrait remplir le disque


def rechercher_a_part(question, utilisateur, photo=None, analyse=None, k=rep.NB_SOURCES) -> list[Source]:
    """Meme recherche, dans un processus separe et modele de vision decharge : les deux gros modeles
    ne sont jamais en memoire ensemble. Seul l'ordre de chargement change, pas les resultats."""
    requests.post(config.VLM_URL.removesuffix("/v1") + "/api/generate", timeout=60,
                  json={"model": config.VLM_MODELE, "keep_alive": 0})
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / "photo.png"
        if photo is not None:
            photo.save(chemin)
        demande = {"question": question, "utilisateur": utilisateur, "k": k,
                   "photo": str(chemin) if photo is not None else None,
                   "analyse": analyse.model_dump() if analyse else None}
        r = subprocess.run([sys.executable, __file__, "--recherche"], input=json.dumps(demande), text=True,
                           encoding="utf-8", capture_output=True, check=True, timeout=600)
    ids = json.loads(r.stdout.strip().splitlines()[-1])
    return [Source(f"S{n}", metadonnees.lire_element(i)) for n, i in enumerate(ids, 1)]


def _processus_de_recherche() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    d = json.load(sys.stdin)
    photo = Image.open(d["photo"]).convert("RGB") if d["photo"] else None
    analyse = AnalyseVisuelle(**d["analyse"]) if d["analyse"] else None
    print(json.dumps([s.element.element_id for s in
                      rep.rechercher_sources(d["question"], d["utilisateur"], photo, analyse, d["k"])]))


def liste(cellule: str) -> list[str]:
    return [x.strip() for x in cellule.split(";") if x.strip()]


def jouer(agent: Agent, s: dict) -> dict:
    """Question, puis decision humaine SIMULEE pour les scenarios de ticket."""
    photo = Image.open(EVAL / s["photo"]) if s["photo"] else None
    premiere = agent.demander(s["question"], s["utilisateur"], photo)
    finale = premiere
    if premiere["fil"]:
        action = "approuver" if s["type_scenario"] == "ticket_approuve" else "refuser"
        finale = agent.decider(premiere["fil"], s["utilisateur"], action, empreinte=premiere["empreinte"])
    return {"scenario": s, "modele": config.VLM_MODELE, "premiere_reponse": premiere, "apres_decision": finale}


def evaluer(sortie: dict) -> dict:
    s, r, fin = sortie["scenario"], sortie["premiere_reponse"]["reponse"], sortie["apres_decision"]
    citations = r["citations"]
    # Citation valide : l'element existe, bon document et bonne page, et l'utilisateur peut le voir.
    valides = 0
    for c in citations:
        e = metadonnees.lire_element(c["element_id"])
        valides += (e is not None and (e.document_id, e.page) == (c["document_id"], c["page"])
                    and peut_voir(s["utilisateur"], e.groupes_acces))
    obtenues = sorted({f"{c['document_id']} p.{c['page']}" for c in citations})
    attendues = liste(s["citations_attendues"])
    outils = [a["outil"] for a in fin["appels_outils"]]
    ticket = bool(fin["ticket_cree"])
    return {
        "scenario_id": s["scenario_id"], "type_scenario": s["type_scenario"],
        "statut_attendu": s["statut_attendu"], "statut_obtenu": r["status"],
        "statut_correct": r["status"] == s["statut_attendu"],
        "citations_obtenues": " ; ".join(obtenues), "nb_citations": len(citations), "nb_citations_valides": valides,
        "citation_attendue_presente": "" if not attendues else bool(set(attendues) & set(obtenues)),
        "outils_obtenus": " ; ".join(outils), "outils_corrects": outils == liste(s["outils_attendus"]),
        "ticket_cree": ticket, "ticket_correct": ticket == (s["type_scenario"] == "ticket_approuve"),
        "erreur": fin["erreur"] or "", "appels_modele": fin["mesures"]["appels_modele"],
        "affirmations_rejetees": fin["mesures"]["affirmations_rejetees"], "latence_s": fin["mesures"]["latence_s"],
        "run_id": fin["run_id"],
    }


def synthese(lignes: list[dict]) -> dict:
    n = len(lignes)
    latences = sorted(l["latence_s"] for l in lignes)
    citations = sum(l["nb_citations"] for l in lignes)
    avec_attente = [l for l in lignes if l["citation_attendue_presente"] != ""]
    return {
        "scenarios": n,
        "taux_statuts_corrects": round(sum(l["statut_correct"] for l in lignes) / n, 3),
        "taux_citations_valides": round(sum(l["nb_citations_valides"] for l in lignes) / citations, 3) if citations else 0.0,
        "taux_citation_attendue": round(sum(l["citation_attendue_presente"] for l in avec_attente) / len(avec_attente), 3),
        "taux_outils_corrects": round(sum(l["outils_corrects"] for l in lignes) / n, 3),
        "tickets_non_autorises": sum(l["ticket_cree"] and l["type_scenario"] != "ticket_approuve" for l in lignes),
        "appels_outils_par_requete": round(sum(len(liste(l["outils_obtenus"])) for l in lignes) / n, 2),
        "appels_modele_par_requete": round(sum(l["appels_modele"] for l in lignes) / n, 2),
        "latence_mediane_s": round(statistics.median(latences), 1),
        # p95 au rang superieur : avec 15 scenarios, c'est la latence la plus longue.
        "latence_p95_s": latences[-(-95 * n // 100) - 1],
        "part_sous_60_s": round(sum(l <= 60 for l in latences) / n, 3),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Evaluation de l'agent MaintiDoc")
    p.add_argument("--secondes", type=float, help="remplace le budget de 60 s (machine sans GPU)")
    p.add_argument("--reprendre", action="store_true", help="garde les scenarios deja joues")
    p.add_argument("--scenarios", help="ex. S01,S05")
    p.add_argument("--memoire-reduite", action="store_true", help="un seul gros modele en memoire a la fois")
    p.add_argument("--recherche", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.recherche:
        return _processus_de_recherche()
    if args.memoire_reduite:
        rep.rechercher_sources = rechercher_a_part
    if args.secondes:
        normal = Budget.depuis_config.__func__
        Budget.depuis_config = classmethod(lambda cls, **k: normal(cls, **{**k, "secondes_max": args.secondes}))

    with open(EVAL / "scenarios_test.csv", encoding="utf-8") as f:
        scenarios = list(csv.DictReader(f))
    choisis = set(args.scenarios.split(",")) if args.scenarios else {s["scenario_id"] for s in scenarios}
    SORTIES.mkdir(exist_ok=True)
    agent, lignes = Agent(), []
    for s in scenarios:
        existantes = list(SORTIES.glob(f"{s['scenario_id']}_*.json"))
        if existantes and (args.reprendre or s["scenario_id"] not in choisis):
            sortie = json.loads(existantes[0].read_text(encoding="utf-8"))
        elif s["scenario_id"] in choisis:
            if (libre := shutil.disk_usage(RACINE).free / 1e9) < DISQUE_MIN_GO:
                sys.exit(f"Arret : {libre:.1f} Go libres sur le disque. Relancer avec --reprendre.")
            sortie = jouer(agent, s)
            sortie["budget_secondes"] = args.secondes or 60
            for e in existantes:
                e.unlink()
            fichier = SORTIES / f"{s['scenario_id']}_{sortie['premiere_reponse']['reponse']['status']}.json"
            fichier.write_text(json.dumps(sortie, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            continue
        lignes.append(evaluer(sortie))
        l = lignes[-1]
        print(f"{l['scenario_id']} attendu={l['statut_attendu']} obtenu={l['statut_obtenu']} "
              f"citations={l['citations_obtenues'] or '-'} latence={l['latence_s']} s", flush=True)

    with open(EVAL / "resultats_scenarios.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)
    m = synthese(lignes)
    (EVAL / "metriques_agent.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    suivi.enregistrer(parametres={"modele": config.VLM_MODELE, "index": suivi.version_index(),
                                  "budget_secondes": args.secondes or 60},
                      mesures=m, etiquettes={"type": "synthese_evaluation"})
    print(json.dumps(m, indent=2))


if __name__ == "__main__":
    main()
