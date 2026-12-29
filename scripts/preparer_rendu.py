"""Prepare le rendu du livrable 3 :
1. convertit docs/rapport/rapport_L3.md et docs/veille/veille_agents.md en PDF (via Microsoft Edge) ;
2. assemble rendu/L3_MaintiDoc_<EQUIPE>.zip avec la structure exigee par les consignes.

    python scripts/preparer_rendu.py https://lien-de-la-video
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import markdown

RACINE = Path(__file__).resolve().parents[1]
EQUIPE = "ELFATIMI-EZZAHED"
NOM = f"L3_MaintiDoc_{EQUIPE}"
URL_DEPOT = "https://github.com/kenzaez/MaintiDoc"
TAG = "v0.3-L3"
EDGE = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]

# Mise en page des PDF : Calibri, noir et gris fonce, titres centres sans soulignement.
# Grand titre 16 pt, titres de partie 14 pt, texte 12 pt.
STYLE = """
@page { size: A4; margin: 20mm 18mm; }
body { font-family: Calibri, "Carlito", Arial, sans-serif; font-size: 12pt; line-height: 1.35; color: #000; }
h1, h2, h3 { text-align: left; border: none; color: #000; page-break-after: avoid; }
h1 { font-size: 16pt; margin: 0 0 28px; text-align: center; }
h2 { font-size: 14pt; margin: 26px 0 12px; }
h3 { font-size: 14pt; margin: 20px 0 10px; color: #333; }
p { margin: 0 0 8px; }
ul, ol { margin: 0 0 8px; }
strong { color: #000; }
table { border-collapse: collapse; width: 100%; margin: 10px 0 14px; font-size: 10pt; page-break-inside: avoid; }
th, td { border: 1px solid #555; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #e6e6e6; color: #000; }
code { font-family: Consolas, monospace; font-size: 10pt; color: #333; }
pre { border: 1px solid #999; padding: 8px; font-size: 7.6pt; white-space: pre-wrap; page-break-inside: avoid; color: #333; }
img { max-width: 100%; max-height: 105mm; display: block; border: 1px solid #999; margin: 8px auto; page-break-inside: avoid; }
blockquote { border-left: 3px solid #333; margin: 8px 0; padding: 2px 10px; color: #333; }
a { color: #333; }
"""
# Veille (3 a 4 pages exigees) : memes polices et tailles, marges et interlignes reduits
STYLE_COMPACT = STYLE + """
@page { margin: 14mm 14mm; }
body { line-height: 1.2; }
h1 { margin: 0 0 18px; } h2 { margin: 16px 0 8px; } h3 { margin: 12px 0 6px; }
p { margin: 0 0 5px; } table { margin: 6px 0 8px; } th, td { padding: 2px 5px; }
"""

# Rapport (8 a 12 pages exigees)
STYLE_RAPPORT = STYLE + """
@page { margin: 17mm 17mm; }
body { line-height: 1.25; }
h2 { margin: 18px 0 8px; } p { margin: 0 0 6px; } table { margin: 6px 0 10px; } th, td { padding: 3px 5px; }
pre code { font-size: 8pt; }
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
    resultats.mkdir(parents=True)

    en_pdf(RACINE / "docs" / "rapport" / "rapport_L3.md", rendu / f"{NOM}_Rapport.pdf", STYLE_RAPPORT)
    en_pdf(RACINE / "docs" / "veille" / "veille_agents.md", rendu / f"{NOM}_Veille.pdf", STYLE_COMPACT)
    video = sys.argv[1] if len(sys.argv) > 1 else "LIEN_VIDEO_A_COMPLETER"
    (rendu / f"{NOM}_Liens.txt").write_text(f"{URL_DEPOT}\n{TAG}\n{video}\n", encoding="utf-8")
    shutil.copy(RACINE / "README.md", rendu / "README.md")

    for source in (RACINE / "eval" / "scenarios_test.csv", RACINE / "eval" / "resultats_scenarios.csv",
                   RACINE / "eval" / "benchmark_outils.csv", RACINE / "docs" / "veille" / "sources_veille.csv"):
        shutil.copy(source, resultats / source.name)
    shutil.copytree(RACINE / "eval" / "sorties", resultats / "sorties")
    (resultats / "captures").mkdir()
    for capture in ("reponse_sourcee.png", "demande_precision.png", "approbation_ticket.png", "injection_bloquee.png"):
        shutil.copy(RACINE / "docs" / "rapport" / "captures" / capture, resultats / "captures" / capture)

    archive = RACINE / "rendu" / f"{NOM}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(rendu.rglob("*")):
            z.write(f, f.relative_to(rendu.parent))
    print(f"\nZIP : {archive.relative_to(RACINE)}")
    for f in sorted(rendu.rglob("*")):
        print("   ", f.relative_to(rendu.parent))

    # Ce que seule l'equipe peut remplir : signale a chaque generation.
    for f in (RACINE / "docs" / "rapport" / "rapport_L3.md", RACINE / "docs" / "veille" / "sources_veille.csv",
              rendu / f"{NOM}_Liens.txt"):
        if (n := f.read_text(encoding="utf-8").count("A_COMPLETER") + f.read_text(encoding="utf-8").count("A COMPLETER")):
            print(f"A COMPLETER : {f.name} ({n})")


if __name__ == "__main__":
    main()
