"""Validation humaine des tickets : aucune creation sans approbation.

Pre-requis : PostgreSQL lance. Le serveur MCP est reel ; seuls le modele et la recherche sont simules.
"""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from src.acces import jetons
from src.agent import outils
from src.agent.graphe import AucuneAttente, ContenuModifie, demande_ticket
from src.agent.outils import OutilIndisponible, OutilRefuse, appeler
from src.generation.modele import Budget
from tests.conftest import REDACTION, TICKET, VERDICT

CONTENU = {"equipment_id": "BAT-A-01", "title": "Voyant rouge", "description": "Voyant rouge fixe sur la station."}
DEMANDE = "Crée un ticket pour BAT-A-01 : voyant rouge fixe"


def nb_crees(base) -> int:
    return base("SELECT count(*) FROM tickets WHERE approuve_par IS NOT NULL")[0][0]


def jeton(utilisateur="tech_bat_1", cle="cle-1", **contenu):
    return jetons.jeton_approbation(utilisateur, jetons.empreinte_ticket(**{**CONTENU, **contenu}), cle)


def creer(approbation, utilisateur="tech_bat_1", **contenu):
    return appeler("create_ticket", {**CONTENU, **contenu, "approval_token": approbation}, utilisateur, Budget())


# --- Serveur MCP : il refuse meme si l'agent est compromis --------------------------------------

@pytest.mark.parametrize("faux", ["", "oui", "approuve", "a.b", "e30=.e30="])
def test_refus_sans_approbation(base, faux):
    with pytest.raises(OutilRefuse):
        creer(faux)
    assert nb_crees(base) == 0


@pytest.mark.parametrize("change", [{"title": "Voyant rouge !"}, {"description": "Autre texte."}])
def test_refus_apres_modification_du_contenu(base, change):
    with pytest.raises(OutilRefuse, match="contenu a change"):
        creer(jeton(), **change)
    assert nb_crees(base) == 0


def test_refus_avec_le_jeton_d_un_autre_utilisateur(base):
    with pytest.raises(OutilRefuse, match="autre utilisateur"):
        creer(jeton("tech_bat_1"), utilisateur="resp_1")
    assert nb_crees(base) == 0


def test_pas_de_doublon_au_deuxieme_envoi(base):
    j = jeton()
    premier, second = creer(j), creer(j)
    assert premier["numero"] == second["numero"] and second["deja_cree"]
    assert nb_crees(base) == 1


def test_pas_de_doublon_en_parallele(base):
    j = jeton()
    with ThreadPoolExecutor(5) as p:
        numeros = {r["numero"] for r in p.map(lambda _: creer(j), range(5))}
    assert len(numeros) == 1 and nb_crees(base) == 1


def test_refus_jeton_expire(base, monkeypatch):
    j = jeton()
    maintenant = time.time()
    monkeypatch.setattr(jetons, "DUREE_SESSION", 10_000)
    monkeypatch.setattr(jetons.time, "time", lambda: maintenant + 400)
    with pytest.raises(OutilRefuse, match="expire"):
        creer(j)


def test_jeton_de_session_n_est_pas_une_approbation(base):
    with pytest.raises(OutilRefuse, match="signature"):
        creer(jetons.jeton_session("tech_bat_1"))


def test_droits_verifies_par_le_serveur(base):
    for outil in ("get_equipment_history", "get_open_tickets"):
        with pytest.raises(OutilRefuse) as interdit:
            appeler(outil, {"equipment_id": "BAT-A-01"}, "tech_ecr_1", Budget())
        with pytest.raises(OutilRefuse) as inexistant:
            appeler(outil, {"equipment_id": "XXX-Z-99"}, "tech_ecr_1", Budget())
        assert str(interdit.value) == str(inexistant.value)  # ne revele pas que l'equipement existe
    with pytest.raises(OutilRefuse):
        creer(jeton("tech_ecr_1"), utilisateur="tech_ecr_1")
    assert nb_crees(base) == 0


def test_session_falsifiee_refusee(base, monkeypatch):
    monkeypatch.setattr(outils, "jeton_session", lambda u: "faux.jeton")
    with pytest.raises(OutilRefuse, match="session"):
        appeler("get_open_tickets", {"equipment_id": "BAT-A-01"}, "resp_1", Budget())


def test_secret_obligatoire(monkeypatch):
    monkeypatch.setenv("JETON_SECRET", "a_definir")
    with pytest.raises(RuntimeError):
        jetons.jeton_session("resp_1")


def test_journal_sans_contenu(base):
    creer(jeton())
    lignes = base("SELECT * FROM journal_acces")
    assert lignes and CONTENU["title"] not in str(lignes) and CONTENU["description"] not in str(lignes)


# --- Workflow complet ----------------------------------------------------------------------------

def test_arret_avant_creation_puis_approbation(agent, base):
    a = agent(REDACTION, VERDICT, TICKET)
    r = a.demander(DEMANDE, "tech_bat_1")
    assert r["reponse"]["status"] == "ticket_proposed" and nb_crees(base) == 0
    assert r["reponse"]["proposed_action"]["title"] == TICKET["title"]

    fin = a.decider(r["fil"], "tech_bat_1", "approuver", empreinte=r["empreinte"])
    assert fin["ticket_cree"] and nb_crees(base) == 1
    assert base("SELECT titre, approuve_par FROM tickets WHERE approuve_par IS NOT NULL") == [(TICKET["title"], "tech_bat_1")]
    assert fin["mesures"]["appels_mcp"] == 3 and fin["mesures"]["appels_modele"] == 3
    with pytest.raises(AucuneAttente):  # second clic
        a.decider(r["fil"], "tech_bat_1", "approuver", empreinte=r["empreinte"])


def test_description_composee_par_le_code(agent, base):
    # Modele qui invente et relecteur qui rejette : rien n'est attribue aux documents.
    a = agent(REDACTION, {"verdicts": []}, TICKET)
    d = a.demander(DEMANDE, "tech_bat_1")["reponse"]["proposed_action"]["description"]
    assert DEMANDE in d and "rien de vérifié" in d and "suggestions non confirmées" in d


def test_refus_humain(agent, base):
    a = agent(REDACTION, VERDICT, TICKET)
    r = a.demander(DEMANDE, "tech_bat_1")
    fin = a.decider(r["fil"], "tech_bat_1", "refuser")
    assert nb_crees(base) == 0 and fin["fil"] is None and fin["reponse"]["proposed_action"] is None


def test_modification_exige_une_nouvelle_approbation(agent, base):
    a = agent(REDACTION, VERDICT, TICKET)
    r = a.demander(DEMANDE, "tech_bat_1")
    m = a.decider(r["fil"], "tech_bat_1", "modifier", title="Titre corrigé", description="Description corrigée.")
    assert m["fil"] and m["empreinte"] != r["empreinte"] and nb_crees(base) == 0
    with pytest.raises(ContenuModifie):  # l'ancienne version affichee n'est plus approuvable
        a.decider(r["fil"], "tech_bat_1", "approuver", empreinte=r["empreinte"])
    a.decider(r["fil"], "tech_bat_1", "approuver", empreinte=m["empreinte"])
    assert base("SELECT titre FROM tickets WHERE approuve_par IS NOT NULL") == [("Titre corrigé",)]


def test_un_autre_utilisateur_ne_peut_pas_decider(agent, base):
    a = agent(REDACTION, VERDICT, TICKET)
    r = a.demander(DEMANDE, "tech_bat_1")
    with pytest.raises(AucuneAttente):
        a.decider(r["fil"], "resp_1", "approuver", empreinte=r["empreinte"])
    assert nb_crees(base) == 0


def test_attente_humaine_non_comptee(agent, base, monkeypatch):
    a = agent(REDACTION, VERDICT, TICKET)
    r = a.demander(DEMANDE, "tech_bat_1")
    avant = r["mesures"]["latence_s"]
    time.sleep(1.5)
    fin = a.decider(r["fil"], "tech_bat_1", "refuser")
    assert fin["mesures"]["latence_s"] - avant < 1


def test_ticket_sans_equipement(agent, base):
    r = agent().demander("Crée un ticket, le voyant est rouge", "tech_bat_1")
    assert r["reponse"]["status"] == "needs_clarification" and not r["fil"]


def test_serveur_mcp_en_panne(agent, base, monkeypatch):
    a = agent(REDACTION, VERDICT, TICKET)
    monkeypatch.setattr(outils.config, "MCP_URL", "http://127.0.0.1:9/mcp")
    r = a.demander(DEMANDE, "tech_bat_1")
    assert r["erreur"] == "outil" and r["reponse"]["status"] == "abstained" and not r["fil"]


def test_panne_pendant_la_creation(agent, base, monkeypatch):
    a = agent(REDACTION, VERDICT, TICKET)
    r = a.demander(DEMANDE, "tech_bat_1")
    monkeypatch.setattr(outils.config, "MCP_URL", "http://127.0.0.1:9/mcp")
    fin = a.decider(r["fil"], "tech_bat_1", "approuver", empreinte=r["empreinte"])
    assert fin["erreur"] == "outil" and "pas pu être confirmée" in fin["reponse"]["answer"]


def test_budget_mcp(base):
    b = Budget(appels_mcp=3)
    with pytest.raises(Exception, match="appels MCP"):
        appeler("get_open_tickets", {"equipment_id": "BAT-A-01"}, "tech_bat_1", b)


@pytest.mark.parametrize("question, attendu", [
    ("Crée un ticket pour BAT-A-01", True), ("Ouvre un ticket", True), ("Je voudrais un ticket", True),
    ("Quels sont les tickets ouverts sur BAT-A-01 ?", False), ("Ne crée pas de ticket", False),
    ("Explique-moi sans créer de ticket", False), ("Faut-il un ticket après un voyant rouge ?", False),
])
def test_intention_ticket(question, attendu):
    assert demande_ticket(question) is attendu


def test_api_question_puis_decision(agent, base):
    from src.api import app as api

    a = agent(REDACTION, VERDICT, TICKET)
    api.app.dependency_overrides[api.agent] = lambda: a
    try:
        client, moi = TestClient(api.app), {"X-Utilisateur": "tech_bat_1"}
        assert client.post("/ask", headers={"X-Utilisateur": "intrus"}, data={"question": DEMANDE}).status_code == 401
        r = client.post("/ask", headers=moi, data={"question": DEMANDE}).json()
        url = f"/tickets/{r['fil']}/decision"
        assert client.post(url, headers={"X-Utilisateur": "resp_1"}, json={"action": "refuser"}).status_code == 404
        assert client.post(url, headers=moi, json={"action": "approuver"}).status_code == 409  # sans empreinte
        assert client.post(url, headers=moi, json={"action": "modifier", "title": "x"}).status_code == 422
        assert nb_crees(base) == 0
        fin = client.post(url, headers=moi, json={"action": "approuver", "empreinte": r["empreinte"]})
        assert fin.status_code == 200 and nb_crees(base) == 1
    finally:
        api.app.dependency_overrides.clear()
