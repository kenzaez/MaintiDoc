"""Verification des citations par le code, avant tout affichage.

Pour chaque affirmation du modele, dans cet ordre :
1. l'etiquette citee correspond a une source reellement transmise ;
2. l'element existe dans PostgreSQL et l'utilisateur a le droit de le voir (relu a ce moment-la) ;
3. les valeurs, unites et codes de l'affirmation figurent dans le passage cite et, pour un tableau,
   sur la ligne du voyant ou du code dont on parle ;
4. le modele, dans un appel separe (evidence_check_v1), confirme que le passage la soutient.
Une affirmation qui echoue est retiree : elle n'est jamais affichee comme un fait.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from src.acces.utilisateurs import peut_voir
from src.schema import Element
from src.schemas.reponse import Affirmation, BrouillonReponse, contient_confiance_chiffree
from src.stockage import metadonnees

_UNITE = r"%|°\s?c|mv|v|mah|ah|ma|a|w|n\.?m|mm|cm|kg|g|kohm|ohm|s|min|h|mois|jours?|pouces?|x"
_QUANTITE = re.compile(rf"(?<![\w.,-])(\d+(?:[.,]\d+)?)\s*({_UNITE})?(?![\w])", re.IGNORECASE)
_CODE = re.compile(r"\b([EB])(-?)(\d{2})\b")
_EQUIPEMENT = re.compile(r"\b(BAT|ECR)-[A-Z]-\d{2}\b", re.IGNORECASE)
_REFERENCE = re.compile(r"\b(?:FS|NS|PROC)-[A-Z]+(?:-\d+)?\b|\b[SFJ]\d{1,2}\b|\bNTC\d\b|\b[vV]\d+(?:\.\d+)?\b")


def quantites(texte: str) -> set[tuple[float, str]]:
    """{(4.2, 'v'), (45.0, '°c')} : « 4,20 V » et « 4.2V » sont egaux."""
    # Codes, equipements et references contiennent des chiffres qui ne sont pas des mesures.
    for motif in (_EQUIPEMENT, _CODE, _REFERENCE):
        texte = motif.sub(" ", texte)
    texte = unicodedata.normalize("NFKC", texte).replace("º", "°")
    return {(float(n.replace(",", ".")), re.sub(r"[\s.]", "", u or "").lower())
            for n, u in _QUANTITE.findall(texte)}


def codes(texte: str) -> set[str]:
    """E07 (BMS) et E-07 (ecran) sont deux codes DIFFERENTS : le tiret est conserve."""
    return {"".join(c) for c in _CODE.findall(texte)}


def equipements(texte: str) -> set[str]:
    return {m.group(0).upper() for m in _EQUIPEMENT.finditer(texte)}


def valeurs_absentes(affirmation: str, passage: str) -> list[str]:
    """Valeurs et codes de l'affirmation introuvables dans le passage."""
    dans_passage = quantites(passage)
    nombres = {n for n, _ in dans_passage}
    # Unite absente d'un cote (en-tete de tableau, OCR) : on compare le nombre seul.
    nombres_sans_unite = {n for n, u in dans_passage if not u}
    absentes = [f"{n:g} {u}".strip() for n, u in sorted(quantites(affirmation))
                if (n, u) not in dans_passage and n not in (nombres if not u else nombres_sans_unite)]
    return absentes + sorted(codes(affirmation) - codes(passage))


_ETAT = re.compile(r"\b(vert|orange|rouge)s?\s+(fixe|clignotant)", re.IGNORECASE)


def etats(texte: str) -> set[str]:
    """Etats de voyant : « orange fixe » et « orange clignotant » n'ont pas le meme sens."""
    return {f"{c} {e}".lower() for c, e in _ETAT.findall(texte)}


def melange_de_lignes(affirmation: str, passage: str) -> list[str]:
    """Elements de l'affirmation pris sur une AUTRE ligne de tableau que le voyant (ou le code) cite.

    Ex. « orange clignotant : hors plage 0 a 45 °C » : 45 °C est bien dans le tableau, mais sur la
    ligne « orange fixe ». Le petit modele de l'essai du 25/12/2026 a commis cette erreur."""
    lignes = [ligne for ligne in passage.splitlines() if ligne.startswith("|")]
    hors_tableau = "\n".join(ligne for ligne in passage.splitlines() if not ligne.startswith("|"))
    voyants, codes_cites = etats(affirmation), codes(affirmation)
    if voyants:
        reperees = [ligne for ligne in lignes if etats(ligne) & voyants]
        a_placer = codes_cites
    else:
        reperees = [ligne for ligne in lignes if codes(ligne) & codes_cites]
        a_placer = set()
    if not reperees:
        return []
    admis = "\n".join([hors_tableau, *reperees])
    nombres_admis = {n for n, _ in quantites(admis)}
    return sorted(a_placer - codes(admis)) + [
        f"{n:g} {u}".strip() for n, u in sorted(quantites(affirmation)) if n not in nombres_admis]


def citations_utiles(affirmation: str, elements: list[Element]) -> list[Element]:
    """Si l'affirmation contient des valeurs ou des codes, ne garde que les passages qui en portent un."""
    valeurs = {q for q in quantites(affirmation) if q[1]}
    portent = [e for e in elements
               if valeurs & quantites(e.contenu) or codes(affirmation) & codes(e.contenu)]
    return portent or elements


@dataclass
class Source:
    """Passage transmis au modele sous l'etiquette S1, S2..."""

    etiquette: str
    element: Element


@dataclass
class Controlee:
    affirmation: Affirmation
    elements: list[Element] = field(default_factory=list)


@dataclass
class Rejet:
    texte: str
    raison: str


def verifier_par_code(brouillon: BrouillonReponse, sources: list[Source],
                      utilisateur: str) -> tuple[list[Controlee], list[Rejet]]:
    par_etiquette = {s.etiquette: s for s in sources}
    gardees, rejets = [], []
    for a in brouillon.affirmations:
        if contient_confiance_chiffree(a.texte):
            rejets.append(Rejet(a.texte, "pourcentage de confiance invente"))
            continue
        if a.nature != "source":
            # Observation ou hypothese : affichee comme telle, jamais accompagnee d'une citation.
            gardees.append(Controlee(a))
            continue
        if not a.sources:
            rejets.append(Rejet(a.texte, "affirmation sans citation"))
            continue
        inconnues = [e for e in a.sources if e not in par_etiquette]
        if inconnues:
            rejets.append(Rejet(a.texte, f"source jamais retrouvee : {', '.join(inconnues)}"))
            continue
        # Relecture en base : une source transmise puis retiree ou interdite n'est pas citable.
        elements = [metadonnees.lire_element(par_etiquette[e].element.element_id) for e in a.sources]
        if any(e is None for e in elements):
            rejets.append(Rejet(a.texte, "element introuvable en base"))
            continue
        if not all(peut_voir(utilisateur, e.groupes_acces) for e in elements):
            rejets.append(Rejet(a.texte, "element non autorise"))
            continue
        absentes = valeurs_absentes(a.texte, "\n".join(e.contenu for e in elements))
        if absentes:
            rejets.append(Rejet(a.texte, f"absent du passage cite : {', '.join(absentes)}"))
            continue
        if deplacees := melange_de_lignes(a.texte, "\n".join(e.contenu for e in elements)):
            rejets.append(Rejet(a.texte, f"pris sur une autre ligne du tableau : {', '.join(deplacees)}"))
            continue
        gardees.append(Controlee(a, citations_utiles(a.texte, elements)))
    return gardees, rejets


_VERSION = re.compile(r"^(?P<base>.+)_v(?P<num>\d+)$")


@dataclass
class Contradiction:
    document_a: str
    document_b: str
    elements: list[Element]
    valeurs: list[str]


def contradiction_de_versions(affirmations: list[Controlee], sources: list[Source]) -> Contradiction | None:
    """Deux versions d'une meme procedure sont retrouvees, et une valeur AFFIRMEE figure dans l'une
    mais pas dans l'autre alors que l'autre donne une valeur differente dans la meme unite."""
    familles: dict[str, dict[str, list[Element]]] = {}
    for s in sources:
        if m := _VERSION.match(s.element.document_id):
            familles.setdefault(m["base"], {}).setdefault(s.element.document_id, []).append(s.element)

    affirmees = set()
    for c in affirmations:
        if c.affirmation.nature == "source":
            affirmees |= {q for q in quantites(c.affirmation.texte) if q[1]}
    for versions in familles.values():
        if len(versions) < 2:
            continue
        (doc_a, els_a), (doc_b, els_b) = sorted(versions.items())[-2:]
        q_a = quantites("\n".join(e.contenu for e in els_a))
        q_b = quantites("\n".join(e.contenu for e in els_b))
        for valeur, unite in sorted(affirmees):
            for ici, autre in ((q_a, q_b), (q_b, q_a)):
                if (valeur, unite) in ici and (valeur, unite) not in autre and any(u == unite for _, u in autre):
                    return Contradiction(doc_a, doc_b, [els_a[0], els_b[0]], [f"{valeur:g} {unite}"])
    return None
