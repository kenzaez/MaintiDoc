"""Reponse sourcee : analyse de la photo, recherche, redaction, verification.

Chaque etape est une fonction separee : le graphe LangGraph (partie agent) les reutilise comme noeuds.
`repondre()` les enchaine sans outil externe.
"""

import html
import time
from dataclasses import dataclass, field

from PIL import Image

from src import config
from src.acces.utilisateurs import groupes_de, peut_voir
from src.generation import suivi
from src.generation.modele import (Budget, BudgetDepasse, ErreurModele, Generateur, SortieNonConforme)
from src.generation.verification import (Controlee, Rejet, Source, codes, contradiction_de_versions,
                                         equipements, etats, verifier_par_code)
from src.schemas.reponse import (AffirmationVerifiee, AnalyseVisuelle, BrouillonReponse, Citation,
                                 ControlePreuves, ReponseMaintiDoc, contient_confiance_chiffree)
from src.stockage import metadonnees, objets

NB_SOURCES = 5
NB_FIGURES_MAX = 2
COTE_MIN_PHOTO = 64  # pixels : en dessous, rien n'est lisible

SANS_SOURCE = "Je n'ai trouvé aucune information sur ce point dans les documents auxquels vous avez accès."

NON_VERIFIEE = ("Des documents proches ont été trouvés, mais je n'ai pas pu vérifier une réponse à partir de "
                "leur contenu.")


@dataclass
class Execution:
    """Resultat complet : la reponse affichable et de quoi l'expliquer."""

    reponse: ReponseMaintiDoc
    sources: list[Source] = field(default_factory=list)
    rejets: list[Rejet] = field(default_factory=list)
    mesures: dict = field(default_factory=dict)
    run_id: str | None = None


# --- Reponses decidees par le code ------------------------------------------------------------

def abstention(texte: str, incertitudes: list[str] | None = None) -> ReponseMaintiDoc:
    return ReponseMaintiDoc(status="abstained", answer=texte, uncertainties=incertitudes or [])


def sortie_erreur(e: Exception) -> tuple[str, ReponseMaintiDoc]:
    """(type d'erreur, reponse affichable). Aucun detail technique ni contenu dans le message."""
    if isinstance(e, BudgetDepasse):
        return "budget", abstention("La limite de traitement est atteinte : je ne peux pas répondre.", [str(e)])
    if isinstance(e, ErreurModele):
        return "modele", abstention("Le modèle est indisponible pour le moment.", [str(e)])
    return "schema", abstention("La réponse produite n'était pas exploitable : elle a été écartée.")


def precision(texte: str, question: str, incertitudes: list[str] | None = None,
              affirmations: list[AffirmationVerifiee] | None = None) -> ReponseMaintiDoc:
    affirmations = affirmations or []
    return ReponseMaintiDoc(status="needs_clarification", answer=texte, clarification_question=question,
                            uncertainties=incertitudes or [], affirmations=affirmations,
                            citations=_citations(affirmations))


def _citations(affirmations: list[AffirmationVerifiee]) -> list[Citation]:
    uniques = {c.element_id: c for a in affirmations for c in a.citations}
    return list(uniques.values())


# --- Etapes -----------------------------------------------------------------------------------

def analyser_photo(gen: Generateur, question: str, photo: Image.Image) -> AnalyseVisuelle:
    if min(photo.size) < COTE_MIN_PHOTO:
        return AnalyseVisuelle(lisible=False, incertitudes=["La photo est trop petite pour être lue."])
    return gen.executer("visual_analysis_v1", AnalyseVisuelle, images=[photo], question=question)


def equipements_inaccessibles(question: str, utilisateur: str) -> set[str]:
    """Equipements nommes dans la question dont AUCUN document n'est visible par l'utilisateur."""
    nommes = equipements(question)
    if not nommes:
        return set()
    with metadonnees.connexion() as cnx, cnx.cursor() as cur:
        cur.execute("SELECT DISTINCT jsonb_array_elements_text(donnees->'equipement_id') FROM elements "
                    "WHERE groupes_acces && %s", (groupes_de(utilisateur),))
        visibles = {ligne[0] for ligne in cur}
    return nommes - visibles


def rechercher_sources(question: str, utilisateur: str, photo: Image.Image | None = None,
                       analyse: AnalyseVisuelle | None = None, k: int = NB_SOURCES) -> list[Source]:
    """Recherche du livrable 2, puis relecture du passage complet en base avec controle des droits.

    La recherche visuelle n'est lancee que si une photo est fournie : l'analyse des echecs du
    livrable 2 (Q03, Q10, Q11) montre qu'elle degrade les questions purement textuelles."""
    from src.recherche.recherche import rechercher

    requete = question
    if analyse:
        requete = " ".join([question, *analyse.observations, *analyse.textes_lus])[:1000]
    resultats = rechercher(requete, utilisateur, k=k, photo=photo,
                           configuration="texte+images" if photo is not None else "texte")
    sources = []
    for r in resultats:
        e = metadonnees.lire_element(r["element_id"])
        if e is not None and peut_voir(utilisateur, e.groupes_acces):
            sources.append(Source(f"S{len(sources) + 1}", e))
    return sources


def formater_sources(sources: list[Source]) -> str:
    """Le contenu est echappe : un document ne peut pas fermer la balise <source>."""
    return "\n".join(
        f'<source id="{s.etiquette}" document="{s.element.document_id}" version="{html.escape(s.element.version)}" '
        f'page="{s.element.page}" equipement="{", ".join(s.element.equipement_id)}">\n'
        f"{html.escape(s.element.contenu, quote=False)}\n</source>"
        for s in sources
    )


def formater_photo(analyse: AnalyseVisuelle | None) -> str:
    if analyse is None:
        return "aucune photo fournie"
    lignes = [f"observé : {o}" for o in analyse.observations] + [f"texte lu : {t}" for t in analyse.textes_lus]
    lignes += [f"incertain : {i}" for i in analyse.incertitudes]
    return html.escape("\n".join(lignes) or "rien de notable", quote=False)


def images_des_sources(sources: list[Source]) -> list[Image.Image]:
    images = []
    for s in sources:
        if s.element.type_element in ("figure", "photo") and s.element.image_path:
            with Image.open(objets.chemin(s.element.image_path)) as i:
                images.append(i.convert("RGB"))
    return images[:NB_FIGURES_MAX]


def rediger(gen: Generateur, question: str, sources: list[Source], photo: Image.Image | None = None,
            analyse: AnalyseVisuelle | None = None, historique: str = "non consulté") -> BrouillonReponse:
    # Les figures ne sont jointes que pour une question avec photo : sinon leur texte suffit.
    images = [photo, *images_des_sources(sources)] if photo is not None else None
    return gen.executer("answer_v1", BrouillonReponse, images=images, sources=formater_sources(sources),
                        photo=formater_photo(analyse), historique=html.escape(historique, quote=False),
                        question=question)


def controler_preuves(gen: Generateur, controlees: list[Controlee]) -> tuple[list[Controlee], list[Rejet]]:
    """Second avis du modele sur les affirmations sourcees. Sans verdict positif : rejet."""
    a_verifier = [c for c in controlees if c.affirmation.nature == "source"]
    if not a_verifier:
        return controlees, []
    blocs = "\n\n".join(
        f"Affirmation {n} : {html.escape(c.affirmation.texte, quote=False)}\n<passage>\n"
        + "\n".join(html.escape(e.contenu, quote=False) for e in c.elements) + "\n</passage>"
        for n, c in enumerate(a_verifier, start=1)
    )
    controle = gen.executer("evidence_check_v1", ControlePreuves, affirmations=blocs)
    # Un numero repete avec des avis differents compte comme non soutenu.
    refusees = {v.numero for v in controle.verdicts if not v.soutenue}
    soutenues = {v.numero for v in controle.verdicts if v.soutenue} - refusees
    numeros = {id(c): n for n, c in enumerate(a_verifier, start=1)}
    gardees = [c for c in controlees if id(c) not in numeros or numeros[id(c)] in soutenues]
    rejets = [Rejet(c.affirmation.texte, "passage jugé insuffisant (evidence_check)")
              for c in a_verifier if numeros[id(c)] not in soutenues]
    return gardees, rejets


def _equipements_ambigus(question: str, analyse: AnalyseVisuelle | None, gardees: list[Controlee]) -> list[str]:
    """Les affirmations portent sur des equipements differents et la demande n'en nomme aucun."""
    contexte = " ".join([question, *(analyse.textes_lus if analyse else [])])
    if equipements(contexte):
        return []
    ensembles = [set(e.equipement_id) for c in gardees for e in c.elements]
    if not ensembles or set.intersection(*ensembles):
        return []
    return sorted(set.union(*ensembles))


def _hors_sujet(question: str, texte: str) -> bool:
    """La question nomme un voyant ou un code, et ce qui reste de la reponse n'en parle pas."""
    demandes = etats(question) | codes(question)
    return bool(demandes) and not demandes & (etats(texte) | codes(texte))


def finaliser(question: str, brouillon: BrouillonReponse, gardees: list[Controlee], rejets: list[Rejet],
              sources: list[Source], analyse: AnalyseVisuelle | None = None) -> ReponseMaintiDoc:
    """Le statut final est decide par le code, a partir de ce qui a survecu aux verifications."""
    affirmations = [
        AffirmationVerifiee(
            texte=c.affirmation.texte, nature=c.affirmation.nature,
            citations=[Citation(document_id=e.document_id, page=e.page, element_id=e.element_id)
                       for e in c.elements])
        for c in gardees
    ]
    sourcees = [a for a in affirmations if a.nature == "source"]
    incertitudes = [i for i in brouillon.uncertainties if not contient_confiance_chiffree(i)]
    if analyse:
        incertitudes += [i for i in analyse.incertitudes
                         if i not in incertitudes and not contient_confiance_chiffree(i)]
    if rejets:
        incertitudes.append(f"{len(rejets)} affirmation(s) retirée(s) : non soutenue(s) par les documents.")
    texte = " ".join(a.texte for a in sourcees)

    if brouillon.status == "abstained":
        return abstention(SANS_SOURCE, incertitudes)

    if conflit := contradiction_de_versions(gardees, sources):
        versions = " et ".join(f"{e.document_id} ({e.version})" for e in conflit.elements)
        incertitudes.append(f"Versions contradictoires sur {', '.join(conflit.valeurs)} : {versions}.")
        # Les deux versions sont citees, pour que l'utilisateur puisse comparer.
        affirmations.append(AffirmationVerifiee(
            texte=f"Les documents {versions} donnent des valeurs différentes.", nature="source",
            citations=[Citation(document_id=e.document_id, page=e.page, element_id=e.element_id)
                       for e in conflit.elements]))
        return precision(f"{texte} Attention : {affirmations[-1].texte}".strip(),
                         "Quelle version de la procédure est en vigueur dans votre atelier ?",
                         incertitudes, affirmations)

    if ambigus := _equipements_ambigus(question, analyse, gardees):
        return precision(texte, f"De quel équipement s'agit-il : {' ou '.join(ambigus)} ?",
                         incertitudes, affirmations)

    if brouillon.status == "needs_clarification":
        return precision(texte or "Il manque une information pour répondre.",
                         brouillon.clarification_question or "Pouvez-vous préciser l'équipement et le symptôme observé ?",
                         incertitudes, affirmations)

    # Rien n'a survecu, ou seulement des affirmations a cote de la question : mieux vaut s'abstenir.
    if not sourcees or (rejets and _hors_sujet(question, texte)):
        return abstention(NON_VERIFIEE if rejets else SANS_SOURCE, incertitudes)
    return ReponseMaintiDoc(status="answered", answer=texte, citations=_citations(affirmations),
                            uncertainties=incertitudes, affirmations=affirmations)


# --- Enchainement complet, sans outil externe -------------------------------------------------

def repondre(question: str, utilisateur: str, photo: Image.Image | None = None, modele=None,
             budget: Budget | None = None) -> Execution:
    groupes_de(utilisateur)  # utilisateur inconnu : refus avant tout appel
    debut = time.perf_counter()
    gen = Generateur(budget or Budget.depuis_config(), modele)
    ex = Execution(reponse=abstention(SANS_SOURCE))
    erreur = ""
    try:
        ex.reponse = _derouler(gen, ex, question, utilisateur, photo)
    except (BudgetDepasse, ErreurModele, SortieNonConforme) as e:
        erreur, ex.reponse = sortie_erreur(e)

    ex.mesures = {
        "latence_s": round(time.perf_counter() - debut, 2),
        "appels_modele": gen.budget.appels_modele, "appels_mcp": gen.budget.appels_mcp,
        "relances_schema": gen.relances, "tokens_entree": gen.tokens["entree"], "tokens_sortie": gen.tokens["sortie"],
        "sources": len(ex.sources), "citations": len(ex.reponse.citations), "affirmations_rejetees": len(ex.rejets),
    }
    ex.run_id = suivi.enregistrer(
        parametres={"modele": config.VLM_MODELE, "prompts": ", ".join(dict.fromkeys(gen.prompts_utilises)) or "aucun",
                    "index": suivi.version_index(), "photo": photo is not None},
        mesures=ex.mesures,
        etiquettes={"statut": ex.reponse.status, "erreur": erreur or "aucune"},
    )
    return ex


def _derouler(gen: Generateur, ex: Execution, question: str, utilisateur: str,
              photo: Image.Image | None) -> ReponseMaintiDoc:
    if equipements_inaccessibles(question, utilisateur):
        return abstention(SANS_SOURCE)  # refus neutre : ne dit pas si le document existe

    analyse = None
    if photo is not None:
        analyse = analyser_photo(gen, question, photo)
        if not analyse.lisible:
            return precision("La photo n'est pas exploitable.",
                             "Pouvez-vous reprendre une photo nette, bien éclairée et cadrée sur l'équipement ?",
                             analyse.incertitudes)

    ex.sources = rechercher_sources(question, utilisateur, photo, analyse)
    if not ex.sources:
        return abstention(SANS_SOURCE)

    brouillon = rediger(gen, question, ex.sources, photo, analyse)
    gardees, ex.rejets = verifier_par_code(brouillon, ex.sources, utilisateur)
    gardees, rejets = controler_preuves(gen, gardees)
    ex.rejets += rejets
    return finaliser(question, brouillon, gardees, ex.rejets, ex.sources, analyse)
