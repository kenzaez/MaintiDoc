"""Premiere evaluation de la recherche (livrable 2).

Pour chaque question de eval/questions_test.csv et pour deux configurations
(texte seul / texte + images fusionnes) : un element attendu est-il dans le top 5 ?
Calcule aussi Recall@5 et MRR@10 (bonus).

    python scripts/evaluer_recherche.py
Sorties : eval/resultats_evaluation.csv (detail) et resume affiche.

Format de elements_attendus : "doc_id p.N" separes par " ; " (un seul suffit),
ou "aucun (acces refuse) : doc_id" : la question ne doit renvoyer AUCUN element de doc_id.
"""

import csv
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from PIL import Image  # noqa: E402

from src.recherche.recherche import rechercher  # noqa: E402

QUESTIONS = RACINE / "eval" / "questions_test.csv"
SORTIE = RACINE / "eval" / "resultats_evaluation.csv"
CONFIGURATIONS = ["texte", "texte+images"]
RE_ATTENDU = re.compile(r"([a-z0-9_]+)\s+p\.(\d+)")


def attendus(champ: str) -> set[tuple[str, int]]:
    return {(doc, int(page)) for doc, page in RE_ATTENDU.findall(champ)}


def rang_premier_bon(resultats: list[dict], cibles: set[tuple[str, int]]) -> int | None:
    for r in resultats:
        if (r["document_id"], r["page"]) in cibles:
            return r["rang"]
    return None


def main() -> None:
    with open(QUESTIONS, encoding="utf-8") as f:
        questions = list(csv.DictReader(f))

    lignes, bilan = [], {c: {"recall5": 0, "rr": 0.0, "n": 0, "acces_ok": 0, "n_acces": 0}
                         for c in CONFIGURATIONS}
    for q in questions:
        photo = Image.open(RACINE / "eval" / q["photo"]) if q["photo"] else None
        cibles = attendus(q["elements_attendus"])
        for config in CONFIGURATIONS:
            res = rechercher(q["question"], q["utilisateur"], k=10, photo=photo, configuration=config)
            top5 = res[:5]
            ligne = {
                "question_id": q["question_id"], "configuration": config,
                "type_question": q["type_question"], "utilisateur": q["utilisateur"],
                "photo": q["photo"], "elements_attendus": q["elements_attendus"],
                "top5": " | ".join(f"{r['document_id']} p.{r['page']} ({r['type_element']})" for r in top5),
            }
            if q["type_question"] == "acces":
                # Le document cible ne doit apparaitre nulle part dans les resultats
                doc_interdit = q["elements_attendus"].split(":")[-1].strip()
                fuite = any(r["document_id"] == doc_interdit for r in res)
                ligne.update(trouve_top5="", rang_premier_bon="", acces_respecte=not fuite)
                bilan[config]["n_acces"] += 1
                bilan[config]["acces_ok"] += not fuite
            else:
                rang = rang_premier_bon(res, cibles)
                dans_top5 = rang is not None and rang <= 5
                ligne.update(trouve_top5=dans_top5, rang_premier_bon=rang or "", acces_respecte="")
                b = bilan[config]
                b["n"] += 1
                b["recall5"] += dans_top5
                b["rr"] += 1 / rang if rang else 0.0
            lignes.append(ligne)
        print(f"{q['question_id']} ok")

    with open(SORTIE, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]))
        w.writeheader()
        w.writerows(lignes)

    print(f"\nDetail : {SORTIE}\n")
    print(f"{'Configuration':15s} {'Top 5':>10s} {'Recall@5':>9s} {'MRR@10':>8s} {'Acces respecte':>15s}")
    for config, b in bilan.items():
        print(f"{config:15s} {b['recall5']:>4d} / {b['n']:<3d} {b['recall5'] / b['n']:>9.3f} "
              f"{b['rr'] / b['n']:>8.3f} {b['acces_ok']:>8d} / {b['n_acces']}")


if __name__ == "__main__":
    main()
