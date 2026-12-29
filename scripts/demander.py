"""Pose une question a MaintiDoc et affiche la reponse verifiee (JSON).

    python scripts/demander.py "Que signifie le voyant orange clignotant ?" --utilisateur tech_bat_1
    python scripts/demander.py "Que montre ce voyant ?" --utilisateur tech_bat_1 --photo eval/photos/q14_station.jpg
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from PIL import Image  # noqa: E402

from src.acces.utilisateurs import UtilisateurInconnu  # noqa: E402
from src.generation.modele import Budget  # noqa: E402
from src.generation.reponse import repondre  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Reponse sourcee de MaintiDoc")
    p.add_argument("question")
    p.add_argument("--utilisateur", required=True)
    p.add_argument("--photo", type=Path)
    p.add_argument("--secondes", type=float, help="remplace le budget de temps de config/budgets.yaml (essais sur CPU)")
    args = p.parse_args()
    photo = Image.open(args.photo) if args.photo else None
    budget = Budget.depuis_config(**({"secondes_max": args.secondes} if args.secondes else {}))
    try:
        ex = repondre(args.question, args.utilisateur, photo, budget=budget)
    except UtilisateurInconnu:
        sys.exit("Acces refuse : utilisateur inconnu")
    print(ex.reponse.model_dump_json(indent=2))
    print("\nSources transmises :", ", ".join(f"{s.etiquette}={s.element.element_id}" for s in ex.sources))
    for r in ex.rejets:
        print(f"Rejet : {r.texte} -> {r.raison}")
    print("Mesures :", ex.mesures, "| run MLflow :", ex.run_id)


if __name__ == "__main__":
    main()
