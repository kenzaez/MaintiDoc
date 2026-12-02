"""Pose une question au corpus en tant qu'utilisateur.

Exemple :
    python scripts/rechercher.py "Que signifie le voyant orange clignotant ?" --utilisateur tech_bat_1
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.acces.utilisateurs import UtilisateurInconnu  # noqa: E402
from src.recherche.recherche import rechercher  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Recherche dans le corpus MaintiDoc")
    parser.add_argument("question")
    parser.add_argument("--utilisateur", required=True)
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--configuration", choices=["texte", "texte+images"], default="texte")
    args = parser.parse_args()

    try:
        resultats = rechercher(args.question, args.utilisateur, args.k, configuration=args.configuration)
    except UtilisateurInconnu as e:
        sys.exit(f"Acces refuse : {e}")

    print(f"\nQuestion : {args.question}\nUtilisateur : {args.utilisateur}\n")
    if not resultats:
        print("Aucun resultat accessible pour cet utilisateur.")
    for r in resultats:
        extrait = r["extrait"].replace("\n", " / ")[:120]
        print(f"{r['rang']}. [{r['score']:.3f}] {r['document_id']} p.{r['page']} ({r['type_element']})")
        print(f"   {extrait}")


if __name__ == "__main__":
    main()
