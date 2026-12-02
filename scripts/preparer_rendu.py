"""Prepare le rendu du livrable 2 :
1. convertit docs/rapport/rapport_L2.md et docs/veille/veille_rag.md en PDF (via Microsoft Edge) ;
2. assemble rendu/L2_MaintiDoc_<EQUIPE>.zip avec la structure exigee par les consignes.

    python scripts/preparer_rendu.py
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import markdown

RACINE = Path(__file__).resolve().parents[1]
EQUIPE = "ELFATIMI-EZZAHED"
NOM = f"L2_MaintiDoc_{EQUIPE}"
URL_DEPOT = "https://github.com/kenzaez/MaintiDoc"
TAG = "v0.2-L2"
EDGE = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]

STYLE = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: "Segoe UI", Calibri, Arial, sans-serif; font-size: 10.5pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 19pt; color: #1f3864; border-bottom: 2px solid #1f3864; padding-bottom: 4px; }
h2 { font-size: 14pt; color: #1f3864; margin-top: 18px; page-break-after: avoid; }
h3 { font-size: 11.5pt; color: #2e5597; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9pt; page-break-inside: avoid; }
th, td { border: 1px solid #9aa7b8; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #dce6f2; }
code { font-family: Consolas, monospace; font-size: 8.8pt; background: #f2f4f7; padding: 0 2px; }
pre { background: #f2f4f7; padding: 8px; font-size: 8.3pt; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; }
img { max-width: 100%; border: 1px solid #ccd; margin: 6px 0; page-break-inside: avoid; }
blockquote { border-left: 3px solid #2e5597; margin: 8px 0; padding: 2px 10px; color: #333; background: #f6f8fb; }
"""


# Mise en page plus dense pour la veille (3 a 4 pages exigees)
STYLE_COMPACT = STYLE + """
@page { margin: 13mm 13mm; }
body { font-size: 9.6pt; line-height: 1.32; }
h1 { font-size: 15pt; } h2 { font-size: 12pt; margin-top: 10px; } h3 { font-size: 10.5pt; margin: 8px 0 3px; }
p { margin: 4px 0; } ul { margin: 3px 0; } table { font-size: 8.4pt; }
"""


def en_pdf(source_md: Path, sortie_pdf: Path, style: str = STYLE) -> None:
    html = markdown.markdown(source_md.read_text(encoding="utf-8"),
                             extensions=["tables", "fenced_code", "sane_lists"])
    fichier_html = source_md.with_suffix(".html")
    fichier_html.write_text(f"<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
                            f"<style>{style}</style></head><body>{html}</body></html>", encoding="utf-8")
    edge = next((e for e in EDGE if e.exists()), None)
    if edge is None:
        sys.exit("Microsoft Edge introuvable : ouvrir le .html et l'imprimer en PDF a la main.")
    subprocess.run([str(edge), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={sortie_pdf}", fichier_html.resolve().as_uri()],
                   check=True, capture_output=True)
    fichier_html.unlink()
    print(f"  PDF : {sortie_pdf.relative_to(RACINE)}")


def main() -> None:
    rendu = RACINE / "rendu" / NOM
    shutil.rmtree(rendu, ignore_errors=True)
    resultats = rendu / f"{NOM}_Resultats"
    (resultats / "captures").mkdir(parents=True)

    en_pdf(RACINE / "docs" / "rapport" / "rapport_L2.md", rendu / f"{NOM}_Rapport.pdf")
    en_pdf(RACINE / "docs" / "veille" / "veille_rag.md", rendu / f"{NOM}_Veille.pdf", STYLE_COMPACT)
    (rendu / f"{NOM}_LienGitHub.txt").write_text(f"{URL_DEPOT}\n{TAG}\n", encoding="utf-8")
    shutil.copy(RACINE / "README.md", rendu / "README.md")

    fichiers = {
        "questions_test.csv": RACINE / "eval" / "questions_test.csv",
        "resultats_evaluation.csv": RACINE / "eval" / "resultats_evaluation.csv",
        "inventaire.csv": RACINE / "corpus" / "inventaire.csv",
        "sources_veille.csv": RACINE / "docs" / "veille" / "sources_veille.csv",
        "benchmark_outils.csv": RACINE / "eval" / "benchmark_outils.csv",
    }
    for nom, source in fichiers.items():
        shutil.copy(source, resultats / nom)
    for capture in ("recherche_texte.png", "recherche_photo.png", "acces_refuse.png"):
        source = RACINE / "docs" / "rapport" / "captures" / capture
        if not source.exists():
            sys.exit(f"Capture manquante : {source}")
        shutil.copy(source, resultats / "captures" / capture)

    archive = RACINE / "rendu" / f"{NOM}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(rendu.rglob("*")):
            z.write(f, f.relative_to(rendu.parent))
    print(f"\nZIP : {archive.relative_to(RACINE)}")
    for f in sorted(rendu.rglob("*")):
        print("   ", f.relative_to(rendu.parent))


if __name__ == "__main__":
    main()
