"""Decoupage du corpus en elements (voir docs/conventions.md).

- PDF texte : elements texte, tableau, figure (vectorielle ou integree) et page.
- PDF scanne : un element page par page, texte lu par OCR (src/ingestion/ocr.py).
- Image : un element photo, decrit par la colonne elements_visuels de l'inventaire.
"""

import csv
import re
from pathlib import Path

import fitz  # PyMuPDF

from src.schema import Element, separer_liste

# Zones d'en-tete et de pied de page repetees sur chaque page (en points PDF,
# page A4 = 842 points de haut). Leur contenu est deja dans les metadonnees.
LIMITE_EN_TETE = 45
LIMITE_PIED_DE_PAGE = 800

MOTS_MAX_PASSAGE = 300          # au-dela, une section est coupee par paragraphes
TAILLE_MIN_FIGURE = 50          # zones de dessin plus petites = traits decoratifs
MARGE_FIGURE = 30               # marge autour d'une figure pour la capture
DISTANCE_MAX_LEGENDE = 40       # une legende est a moins de 40 points de son objet
DPI_IMAGES = 150

RE_TITRE = re.compile(r"^\d+(\.\d+)*\.?\s+[A-ZÀ-Ý]")
RE_LEGENDE = re.compile(r"^(Figure|Fig\.|Tableau|Table)\s*\d", re.IGNORECASE)


def nettoyer(texte: str) -> str:
    """Remplace retours a la ligne et espaces multiples par un seul espace."""
    return " ".join(texte.split())


def charger_inventaire(corpus: Path) -> dict[str, dict]:
    with open(corpus / "inventaire.csv", encoding="utf-8") as f:
        return {ligne["document_id"]: ligne for ligne in csv.DictReader(f)}


def metadonnees(ligne: dict) -> dict:
    """Champs communs a tous les elements d'un document, repris de l'inventaire."""
    return dict(
        document_id=ligne["document_id"],
        version=ligne["version"],
        equipement_id=separer_liste(ligne["equipement_id"]),
        famille=ligne["famille_equipement"],
        groupes_acces=separer_liste(ligne["groupe_acces"]),
        langue=ligne["langue"],
    )


def sauver_image(pix: fitz.Pixmap, dossier_objets: Path, cle: str) -> str:
    """Enregistre l'image dans le stockage d'objets (data/objets/) et renvoie sa cle."""
    chemin = dossier_objets / cle
    chemin.parent.mkdir(parents=True, exist_ok=True)
    pix.save(chemin)
    return cle


def _dans(bloc: fitz.Rect, zone: fitz.Rect) -> bool:
    """Vrai si le centre du bloc est dans la zone."""
    centre = fitz.Point((bloc.x0 + bloc.x1) / 2, (bloc.y0 + bloc.y1) / 2)
    return centre in zone


def _legende_proche(zone: fitz.Rect, legendes: list[tuple[fitz.Rect, str]]) -> str | None:
    """Legende la plus proche verticalement (au-dessus ou en dessous) de la zone."""
    meilleure, distance_min = None, DISTANCE_MAX_LEGENDE
    for rect, texte in legendes:
        distance = min(abs(rect.y0 - zone.y1), abs(zone.y0 - rect.y1))
        if distance <= distance_min:
            meilleure, distance_min = texte, distance
    return meilleure


def _couper_section(paragraphes: list[str]) -> list[str]:
    """Regroupe les paragraphes en passages de ~MOTS_MAX_PASSAGE mots,
    avec une phrase de chevauchement entre deux passages."""
    passages, courant = [], []
    for para in paragraphes:
        if courant and len(" ".join(courant + [para]).split()) > MOTS_MAX_PASSAGE:
            passages.append(courant)
            derniere_phrase = re.split(r"(?<=[.!?])\s+", courant[-1])[-1]
            courant = [derniere_phrase]
        courant.append(para)
    if courant:
        passages.append(courant)
    return ["\n".join(p) for p in passages]


def extraire_pdf(chemin_pdf: Path, ligne: dict, dossier_objets: Path) -> list[Element]:
    """Decoupe un PDF texte en elements texte, tableau, figure et page."""
    meta = metadonnees(ligne)
    doc_id = meta["document_id"]
    titre_doc = ligne["titre"]
    elements: list[Element] = []
    titre_section = None  # une section peut continuer sur la page suivante

    doc = fitz.open(chemin_pdf)
    for page in doc:
        num = page.number + 1
        prefixe = f"{doc_id}_p{num}"

        blocs = [
            (fitz.Rect(b[:4]), b[4].strip())
            for b in page.get_text("blocks", sort=True)
            if b[6] == 0 and b[4].strip()            # blocs de texte non vides
            and b[3] > LIMITE_EN_TETE and b[1] < LIMITE_PIED_DE_PAGE
        ]
        legendes = [(r, nettoyer(t)) for r, t in blocs if RE_LEGENDE.match(t)]
        titres_page = [(r.y0, t) for r, t in blocs if RE_TITRE.match(t) and "\n" not in t]
        section_precedente = titre_section

        def section_a(y: float) -> str | None:
            """Titre de la section en cours a la hauteur y de la page."""
            titre = section_precedente
            for y_titre, t in titres_page:
                if y_titre <= y:
                    titre = t
            return titre

        # --- Tableaux ---
        tableaux = page.find_tables().tables
        zones_tableaux = [fitz.Rect(t.bbox) for t in tableaux]
        for i, (tab, zone) in enumerate(zip(tableaux, zones_tableaux), start=1):
            legende = _legende_proche(zone, legendes)
            markdown = tab.to_markdown().strip().replace("<br>", " ")
            cle = sauver_image(
                page.get_pixmap(clip=zone, dpi=DPI_IMAGES), dossier_objets,
                f"tableaux/{prefixe}_tableau_{i}.png",
            )
            elements.append(Element(
                **meta, page=num, element_id=f"{prefixe}_tableau_{i}", type_element="tableau",
                titre_section=section_a(zone.y0), legende=legende,
                contenu=f"{legende}\n{markdown}" if legende else markdown,
                image_path=cle, bbox=[round(x, 1) for x in zone],
            ))

        # --- Figures (dessins vectoriels et images integrees) ---
        zones_figures = [
            z for z in page.cluster_drawings()
            if z.width >= TAILLE_MIN_FIGURE and z.height >= TAILLE_MIN_FIGURE
            and not any(z.intersects(t) for t in zones_tableaux)
        ]
        for info in page.get_image_info():
            z = fitz.Rect(info["bbox"])
            if z.width >= TAILLE_MIN_FIGURE and not any(z.intersects(f) for f in zones_figures):
                zones_figures.append(z)
        zones_figures.sort(key=lambda z: (z.y0, z.x0))

        for i, zone in enumerate(zones_figures, start=1):
            legende = _legende_proche(zone, legendes)
            etiquettes = " ; ".join(
                nettoyer(t) for r, t in blocs if _dans(r, zone) and not RE_LEGENDE.match(t)
            )
            contenu = "\n".join(x for x in (legende, etiquettes) if x) or f"Figure page {num} de {titre_doc}"
            marge = (-MARGE_FIGURE, -MARGE_FIGURE, MARGE_FIGURE, MARGE_FIGURE)
            capture = (zone + marge) & page.rect
            cle = sauver_image(
                page.get_pixmap(clip=capture, dpi=DPI_IMAGES), dossier_objets,
                f"figures/{prefixe}_figure_{i}.png",
            )
            elements.append(Element(
                **meta, page=num, element_id=f"{prefixe}_figure_{i}", type_element="figure",
                titre_section=section_a(zone.y0), legende=legende, contenu=contenu,
                image_path=cle, bbox=[round(x, 1) for x in zone],
            ))

        # --- Texte, regroupe par section ---
        zones_occupees = zones_tableaux + zones_figures
        sections: list[tuple[str | None, list[str]]] = []
        for rect, texte in blocs:
            if RE_LEGENDE.match(texte) or any(_dans(rect, z) for z in zones_occupees):
                continue
            if RE_TITRE.match(texte) and "\n" not in texte:
                titre_section = texte
                sections.append((titre_section, []))
            else:
                if not sections:
                    sections.append((titre_section, []))
                sections[-1][1].append(nettoyer(texte))

        n = 0
        for titre, paragraphes in sections:
            if not paragraphes:
                continue
            entete = f"{titre_doc} — {titre}" if titre else titre_doc
            for passage in _couper_section(paragraphes):
                n += 1
                elements.append(Element(
                    **meta, page=num, element_id=f"{prefixe}_texte_{n}", type_element="texte",
                    titre_section=titre, contenu=f"{entete}\n{passage}",
                ))

        # --- Page entiere ---
        cle = sauver_image(
            page.get_pixmap(dpi=DPI_IMAGES), dossier_objets, f"pages/{prefixe}_page.png"
        )
        elements.append(Element(
            **meta, page=num, element_id=f"{prefixe}_page", type_element="page",
            titre_section=titre_section,
            contenu="\n".join(t for _, t in blocs) or f"Page {num} de {titre_doc}",
            image_path=cle,
        ))

    # Ordre de lecture : par page, puis texte, figure, tableau, page
    ordre = {"texte": 0, "figure": 1, "tableau": 2, "page": 3}
    elements.sort(key=lambda e: (e.page, ordre[e.type_element]))
    return elements


def extraire_photo(chemin_image: Path, ligne: dict, dossier_objets: Path) -> Element:
    """Une photo = un element ; sa description vient de l'inventaire."""
    meta = metadonnees(ligne)
    cle = f"photos/{chemin_image.name}"
    destination = dossier_objets / cle
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(chemin_image.read_bytes())
    return Element(
        **meta, page=1, element_id=f"{meta['document_id']}_p1_photo", type_element="photo",
        contenu=f"{ligne['titre']}\n{ligne['elements_visuels']}", image_path=cle,
    )


def extraire_pdf_scanne(chemin_pdf: Path, ligne: dict, dossier_objets: Path) -> list[Element]:
    """PDF scanne (sans couche texte) : un element 'page' par page, texte issu de l'OCR.
    Les tableaux d'un scan ne sont pas detectables par PyMuPDF : ils restent dans le texte OCR."""
    from src.ingestion.ocr import MOTEUR_OCR, ocr_page

    meta = metadonnees(ligne)
    elements = []
    for page in fitz.open(chemin_pdf):
        num = page.number + 1
        texte = ocr_page(page).strip()
        cle = sauver_image(page.get_pixmap(dpi=DPI_IMAGES), dossier_objets,
                           f"pages/{meta['document_id']}_p{num}_page.png")
        elements.append(Element(
            **meta, page=num, element_id=f"{meta['document_id']}_p{num}_page", type_element="page",
            contenu=f"{ligne['titre']}\n{texte}" if texte else f"Page {num} de {ligne['titre']} (OCR vide)",
            image_path=cle, ocr=True,
        ))
    print(f"    OCR ({MOTEUR_OCR}) : {len(elements)} page(s)")
    return elements


def extraire_document(corpus: Path, ligne: dict, dossier_objets: Path) -> list[Element]:
    chemin = corpus / ligne["fichier"]
    if ligne["format"] == "image":
        return [extraire_photo(chemin, ligne, dossier_objets)]
    if ligne["format"] == "pdf_scanne":
        return extraire_pdf_scanne(chemin, ligne, dossier_objets)
    return extraire_pdf(chemin, ligne, dossier_objets)
