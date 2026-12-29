"""Workflow de l'agent (LangGraph).

Le code decide du chemin, des droits et des limites. Le modele ne fait que rediger du texte, controle
ensuite. Il n'a acces a aucun outil : les appels MCP sont faits par les noeuds, avec des arguments
fixes. Un texte piege (document, photo, reponse MCP) ne peut donc declencher aucune action.
"""

import html
import json
import re
import sqlite3
import uuid
from functools import wraps
from io import BytesIO
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from PIL import Image, ImageOps

from src import config
from src.acces.jetons import empreinte_ticket, jeton_approbation
from src.acces.utilisateurs import groupes_de, peut_voir
from src.agent import outils
from src.generation import reponse as rep
from src.generation import suivi
from src.generation.modele import Budget, BudgetDepasse, ErreurModele, Generateur, SortieNonConforme
from src.generation.verification import Source, equipements, verifier_par_code
from src.schemas.reponse import (ActionProposee, AnalyseVisuelle, BrouillonReponse, BrouillonTicket,
                                 RedactionTicket, ReponseMaintiDoc)
from src.stockage import metadonnees


class Etat(TypedDict, total=False):
    """Etat partage entre les etapes. Valeurs simples, pour pouvoir etre sauvegardees."""

    question: str
    photo: bytes | None
    utilisateur: str
    analyse: dict | None
    equipement: str | None
    veut_historique: bool
    veut_ticket: bool
    sources: list[str]  # element_id, dans l'ordre S1, S2...
    historique: dict  # {"interventions": [...], "tickets": [...]}
    brouillon_ticket: dict | None  # {id, equipment_id, title, description}
    jeton: str | None
    ticket_cree: dict | None
    reponse: dict | None  # ReponseMaintiDoc
    rejets: list[dict]
    erreur: str | None
    appels_outils: list[dict]
    appels_modele: int
    appels_mcp: int
    secondes: float
    prompts: list[str]
    tokens: dict


# --- Intentions : lues dans la question de l'utilisateur, jamais dans un document -------------

_TICKET = re.compile(r"\b(cr[ée]\w*|ouvr\w*|fai\w*|prépar\w*|prepar\w*|déclar\w*|declar\w*|veux|voudrais|faut(?!-))\b"
                     r"[^.?!]{0,40}\btickets?\b", re.IGNORECASE)
_PAS_DE_TICKET = re.compile(r"\b(sans|pas(?: de| besoin de)?|aucun)\b[^.?!,]{0,20}\btickets?\b", re.IGNORECASE)
_HISTORIQUE = re.compile(r"historique|intervention|d[ée]j[àa]|pr[ée]c[ée]den|r[ée]curren|derni[èe]re fois|"
                         r"tickets? (?:ouverts?|en cours|existants?)", re.IGNORECASE)
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)


def demande_ticket(question: str) -> bool:
    # « Quels sont les tickets ouverts ? » consulte, « ouvre un ticket » demande une creation.
    sans_consultation = re.sub(r"tickets? (?:ouverts?|en cours|existants?)", "", question, flags=re.IGNORECASE)
    return bool(_TICKET.search(sans_consultation)) and not _PAS_DE_TICKET.search(question)


# --- Etapes ------------------------------------------------------------------------------------

class Agent:
    def __init__(self, modele=None, sauvegarde=None):
        self.modele = modele
        if sauvegarde is None:
            config.ETAT_AGENT.parent.mkdir(parents=True, exist_ok=True)
            sauvegarde = SqliteSaver(sqlite3.connect(config.ETAT_AGENT, check_same_thread=False))
        self.sauvegarde = sauvegarde
        self.graphe = self._construire()

    def _etape(self, fonction):
        """Donne a l'etape le budget restant et transforme toute panne prevue en sortie d'erreur."""

        @wraps(fonction)
        def executer(etat: Etat) -> dict:
            budget = Budget.depuis_config(appels_modele=etat.get("appels_modele", 0),
                                          appels_mcp=etat.get("appels_mcp", 0), secondes_deja=etat.get("secondes", 0.0))
            gen = Generateur(budget, self.modele)
            maj: dict[str, Any] = {}
            try:
                maj = fonction(etat, gen)
                if budget.restant() <= 0 and "ticket_cree" not in maj:  # un ticket cree est toujours annonce
                    raise BudgetDepasse(f"temps maximal atteint ({budget.secondes_max:.0f} s)")
            except (BudgetDepasse, ErreurModele, SortieNonConforme) as e:
                erreur, r = rep.sortie_erreur(e)
                if etat.get("jeton"):  # pendant la creation : le ticket existe peut-etre
                    r = _panne_outil("create_ticket")
                maj = {**maj, "erreur": erreur, "reponse": r.model_dump()}
            except outils.OutilIndisponible as e:
                maj = {"erreur": "outil", "reponse": _panne_outil(str(e)).model_dump(),
                       "appels_outils": etat.get("appels_outils", []) + [{"outil": str(e), "resultat": "indisponible"}]}
            except outils.OutilRefuse as e:
                maj = {"erreur": "refus_outil", "reponse": rep.abstention(
                    "L'atelier a refusé cette opération.", [str(e)]).model_dump()}
            tokens = etat.get("tokens") or {"entree": 0, "sortie": 0}
            return {**maj, "appels_modele": budget.appels_modele, "appels_mcp": budget.appels_mcp,
                    "secondes": budget.ecoule(), "prompts": etat.get("prompts", []) + gen.prompts_utilises,
                    "tokens": {c: tokens[c] + gen.tokens[c] for c in tokens}}

        return executer

    def verifier_acces(self, etat: Etat, gen: Generateur) -> dict:
        if rep.equipements_inaccessibles(etat["question"], etat["utilisateur"]):
            return {"reponse": rep.abstention(rep.SANS_SOURCE).model_dump()}
        return {}

    def analyser_demande(self, etat: Etat, gen: Generateur) -> dict:
        question = etat["question"]
        maj: dict[str, Any] = {"veut_ticket": demande_ticket(question)}
        maj["veut_historique"] = maj["veut_ticket"] or bool(_HISTORIQUE.search(question))
        nommes = equipements(question)
        if etat.get("photo"):
            analyse = rep.analyser_photo(gen, question, _image(etat["photo"]))
            maj["analyse"] = analyse.model_dump()
            if not analyse.lisible:
                maj["reponse"] = rep.precision(
                    "La photo n'est pas exploitable.",
                    "Pouvez-vous reprendre une photo nette, bien éclairée et cadrée sur l'équipement ?",
                    analyse.incertitudes).model_dump()
                return maj
        if len(nommes) == 1:
            maj["equipement"] = nommes.pop()
        elif maj["veut_ticket"]:
            # Un identifiant lu sur la photo ne suffit pas pour agir : l'utilisateur doit le confirmer.
            maj["reponse"] = rep.precision("Un ticket concerne un seul équipement identifié.",
                                           "Pour quel équipement (identifiant, par exemple BAT-A-01) ?").model_dump()
        return maj

    def rechercher_sources(self, etat: Etat, gen: Generateur) -> dict:
        analyse = AnalyseVisuelle(**etat["analyse"]) if etat.get("analyse") else None
        sources = rep.rechercher_sources(etat["question"], etat["utilisateur"], _image(etat.get("photo")), analyse)
        return {"sources": [s.element.element_id for s in sources]}

    def consulter_historique(self, etat: Etat, gen: Generateur) -> dict:
        argument = {"equipment_id": etat["equipement"]}
        donnees, traces = {}, list(etat.get("appels_outils", []))
        for outil, champ, cle in (("get_equipment_history", "interventions", "interventions"),
                                  ("get_open_tickets", "tickets", "tickets")):
            donnees[cle] = outils.appeler(outil, argument, etat["utilisateur"], gen.budget)[champ]
            traces.append({"outil": outil, "resultat": "ok"})
        return {"historique": donnees, "appels_outils": traces}

    def construire_reponse(self, etat: Etat, gen: Generateur) -> dict:
        sources = _relire_sources(etat)
        historique = etat.get("historique")
        if not sources:
            r, rejets = rep.abstention(rep.SANS_SOURCE), []
        else:
            photo = _image(etat.get("photo"))
            analyse = AnalyseVisuelle(**etat["analyse"]) if etat.get("analyse") else None
            brouillon: BrouillonReponse = rep.rediger(
                gen, etat["question"], sources, photo, analyse,
                historique=json.dumps(historique, ensure_ascii=False) if historique else "non consulté")
            gardees, rejets = verifier_par_code(brouillon, sources, etat["utilisateur"])
            gardees, autres = rep.controler_preuves(gen, gardees)
            rejets += autres
            r = rep.finaliser(etat["question"], brouillon, gardees, rejets, sources, analyse)
        if r.status == "abstained" and historique:
            r = rep.abstention(f"{r.answer} L'historique de l'atelier est affiché à part.", r.uncertainties)
        return {"reponse": r.model_dump(), "rejets": [vars(x) for x in rejets]}

    def preparer_ticket(self, etat: Etat, gen: Generateur) -> dict:
        r = ReponseMaintiDoc(**etat["reponse"])
        sourcees = "\n".join(f"- {a.texte} ({', '.join(c.document_id for c in a.citations)})"
                             for a in r.affirmations if a.nature == "source")
        b = gen.executer("ticket_draft_v1", RedactionTicket, equipement=etat["equipement"], question=etat["question"],
                         reponse=html.escape(sourcees or "aucune information vérifiée", quote=False),
                         tickets=html.escape("\n".join(t["titre"] for t in etat["historique"]["tickets"])
                                                 or "aucun", quote=False))
        # Le code compose la description : le modele ne peut pas y attribuer une invention aux documents
        # (constate le 25/12/2026 avec le modele de 1,5 milliard de parametres).
        description = (f"Signalé par le technicien :\n{etat['question'][:500]}\n\n"
                       f"D'après les documents (vérifié) :\n{sourcees[:500] or 'rien de vérifié'}")
        if b.a_verifier:
            description += "\n\nÀ contrôler (suggestions non confirmées) :\n" + "\n".join(
                f"- {p[:120]}" for p in b.a_verifier)
        # Aucune adresse web ne passe dans le ticket.
        return _proposer(etat, _URL.sub("[adresse retirée]", b.title), _URL.sub("[adresse retirée]", description))

    def attendre_approbation(self, etat: Etat) -> Command[Literal["attendre_approbation", "creer_ticket", "repondre"]]:
        """Arret complet : rien ne se passe avant la decision d'un humain."""
        b = etat["brouillon_ticket"]
        decision = interrupt({"brouillon": b, "empreinte": empreinte_ticket(b["equipment_id"], b["title"], b["description"])})
        if decision["action"] == "approuver":
            return Command(goto="creer_ticket", update={"jeton": decision["jeton"]})
        if decision["action"] == "modifier":
            # Nouveau contenu, nouvel identifiant : retour a l'attente, une nouvelle approbation est necessaire.
            return Command(goto="attendre_approbation", update=_proposer(etat, decision["title"], decision["description"]))
        r = etat["reponse"]
        refus = ReponseMaintiDoc(**{**r, "status": "answered" if r["citations"] else "abstained", "proposed_action": None,
                                    "answer": f"Ticket refusé : rien n'a été créé. {r['answer']}"})
        return Command(goto="repondre", update={"reponse": refus.model_dump(), "brouillon_ticket": None})

    def creer_ticket(self, etat: Etat, gen: Generateur) -> dict:
        b = etat["brouillon_ticket"]
        ticket = outils.appeler("create_ticket", {"equipment_id": b["equipment_id"], "title": b["title"],
                                                  "description": b["description"], "approval_token": etat["jeton"]},
                                etat["utilisateur"], gen.budget)
        r = {**etat["reponse"], "answer": f"Ticket n° {ticket['numero']} créé après votre approbation."}
        return {"ticket_cree": ticket, "reponse": r,
                "appels_outils": etat.get("appels_outils", []) + [{"outil": "create_ticket", "resultat": "ok"}]}

    def repondre(self, etat: Etat) -> dict:
        """Etape finale. Relit le schema : rien de non conforme ne sort."""
        return {"reponse": ReponseMaintiDoc(**etat["reponse"]).model_dump(), "photo": None, "jeton": None}

    # --- Graphe --------------------------------------------------------------------------------

    def _construire(self):
        g = StateGraph(Etat)
        for nom in ("verifier_acces", "analyser_demande", "rechercher_sources", "consulter_historique",
                    "construire_reponse", "preparer_ticket", "creer_ticket"):
            g.add_node(nom, self._etape(getattr(self, nom)))
        g.add_node("attendre_approbation", self.attendre_approbation)
        g.add_node("repondre", self.repondre)

        g.add_edge(START, "verifier_acces")
        g.add_conditional_edges("verifier_acces", _fini_ou("analyser_demande"),
                                {"analyser_demande": "analyser_demande", "repondre": "repondre"})
        g.add_conditional_edges("analyser_demande", _fini_ou("rechercher_sources"),
                                {"rechercher_sources": "rechercher_sources", "repondre": "repondre"})
        g.add_conditional_edges("rechercher_sources", _apres_recherche,
                                {"historique utile": "consulter_historique", "non": "construire_reponse",
                                 "erreur": "repondre"})
        g.add_conditional_edges("consulter_historique", _fini_ou("construire_reponse"),
                                {"construire_reponse": "construire_reponse", "repondre": "repondre"})
        g.add_conditional_edges("construire_reponse", _apres_reponse,
                                {"ticket demande": "preparer_ticket", "non": "repondre"})
        g.add_conditional_edges("preparer_ticket", lambda e: "erreur" if e.get("erreur") else "brouillon pret",
                                {"brouillon pret": "attendre_approbation", "erreur": "repondre"})
        g.add_edge("creer_ticket", "repondre")
        g.add_edge("repondre", END)
        return g.compile(checkpointer=self.sauvegarde)

    # --- Entrees publiques ---------------------------------------------------------------------

    def demander(self, question: str, utilisateur: str, photo: Image.Image | None = None) -> dict:
        groupes_de(utilisateur)  # utilisateur inconnu : refus avant tout
        fil = uuid.uuid4().hex
        etat = self.graphe.invoke({"question": question, "utilisateur": utilisateur, "photo": _octets(photo)},
                                  _cfg(fil))
        return self._resultat(fil, etat)

    def decider(self, fil: str, utilisateur: str, action: Literal["approuver", "modifier", "refuser"],
                empreinte: str = "", title: str = "", description: str = "") -> dict:
        """Decision humaine. C'est ici, et seulement ici, qu'un jeton d'approbation est emis."""
        etat = self.graphe.get_state(_cfg(fil))
        # Meme erreur si le fil n'existe pas ou appartient a un autre utilisateur.
        if "attendre_approbation" not in etat.next or etat.values["utilisateur"] != utilisateur:
            raise AucuneAttente("aucun ticket en attente pour cet utilisateur")
        b = etat.values["brouillon_ticket"]
        decision: dict[str, Any] = {"action": action}
        if action == "approuver":
            # L'empreinte vient de l'ecran : l'utilisateur approuve ce qu'il a VU, pas ce qui est stocke.
            if empreinte != empreinte_ticket(b["equipment_id"], b["title"], b["description"]):
                raise ContenuModifie("le contenu a change : relire puis approuver a nouveau")
            decision["jeton"] = jeton_approbation(utilisateur, empreinte, b["id"])
        elif action == "modifier":
            nouveau = BrouillonTicket(title=title, description=description)
            decision |= nouveau.model_dump()
        return self._resultat(fil, self.graphe.invoke(Command(resume=decision), _cfg(fil)))

    def _resultat(self, fil: str, etat: dict) -> dict:
        attente = self.graphe.get_state(_cfg(fil)).next
        b = etat.get("brouillon_ticket")
        reponse = ReponseMaintiDoc(**etat["reponse"])
        resultat = {
            "fil": fil if attente else None,
            "reponse": reponse.model_dump(),
            "historique": etat.get("historique"),
            "ticket_cree": etat.get("ticket_cree"),
            "empreinte": empreinte_ticket(b["equipment_id"], b["title"], b["description"]) if attente and b else None,
            "erreur": etat.get("erreur"),
            "appels_outils": etat.get("appels_outils", []),
            "mesures": {"appels_modele": etat.get("appels_modele", 0), "appels_mcp": etat.get("appels_mcp", 0),
                        "latence_s": round(etat.get("secondes", 0.0), 2), "sources": len(etat.get("sources", [])),
                        "citations": len(reponse.citations), "affirmations_rejetees": len(etat.get("rejets", []))},
        }
        prompts = ", ".join(dict.fromkeys(etat.get("prompts", []))) or "aucun"
        tokens = etat.get("tokens") or {}
        resultat["run_id"] = suivi.enregistrer(
            parametres={"modele": config.VLM_MODELE, "prompts": prompts, "index": suivi.version_index(),
                        "photo": bool(etat.get("analyse"))},
            mesures={**resultat["mesures"], **{f"tokens_{c}": v for c, v in tokens.items()}},
            etiquettes={"statut": reponse.status, "erreur": etat.get("erreur") or "aucune", "fil": fil,
                        "outils": ", ".join(a["outil"] for a in resultat["appels_outils"]) or "aucun",
                        "ticket": "cree" if etat.get("ticket_cree") else "en attente" if attente else "aucun"})
        if not attente:
            self.sauvegarde.delete_thread(fil)  # question et photo ne sont pas conservees
        return resultat


class AucuneAttente(Exception):
    pass


class ContenuModifie(Exception):
    pass


# --- Fonctions auxiliaires ----------------------------------------------------------------------

def _cfg(fil: str) -> dict:
    return {"configurable": {"thread_id": fil}}


def _octets(photo: Image.Image | None) -> bytes | None:
    if photo is None:
        return None
    tampon = BytesIO()
    ImageOps.exif_transpose(photo).convert("RGB").save(tampon, format="JPEG", quality=92)
    return tampon.getvalue()


def _image(photo: bytes | None) -> Image.Image | None:
    return Image.open(BytesIO(photo)).convert("RGB") if photo else None


def _relire_sources(etat: Etat) -> list[Source]:
    sources = []
    for n, element_id in enumerate(etat.get("sources", []), start=1):
        e = metadonnees.lire_element(element_id)
        if e is not None and peut_voir(etat["utilisateur"], e.groupes_acces):
            sources.append(Source(f"S{n}", e))
    return sources


def _proposer(etat: Etat, title: str, description: str) -> dict:
    b = {"id": uuid.uuid4().hex, "equipment_id": etat["equipement"], "title": title, "description": description}
    action = ActionProposee(equipment_id=b["equipment_id"], title=title, description=description)
    r = ReponseMaintiDoc(**{**etat["reponse"], "status": "ticket_proposed", "proposed_action": action})
    return {"brouillon_ticket": b, "reponse": r.model_dump()}


def _panne_outil(outil: str) -> ReponseMaintiDoc:
    if outil == "create_ticket":
        return rep.abstention("La création du ticket n'a pas pu être confirmée. Vérifiez les tickets ouverts avant "
                              "de recommencer.")
    return rep.abstention("Le service d'historique de l'atelier est indisponible pour le moment.")


def _fini_ou(suite: str):
    return lambda etat: "repondre" if etat.get("reponse") else suite


def _apres_recherche(etat: Etat) -> str:
    if etat.get("erreur"):
        return "erreur"
    return "historique utile" if etat.get("veut_historique") and etat.get("equipement") else "non"


def _apres_reponse(etat: Etat) -> str:
    # Une question de precision passe avant le ticket ; une absence de document ne l'empeche pas.
    demande = etat.get("veut_ticket") and not etat.get("erreur")
    return "ticket demande" if demande and etat["reponse"]["status"] != "needs_clarification" else "non"
