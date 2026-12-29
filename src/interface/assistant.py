"""Page « Assistant » : question, reponse sourcee, approbation des tickets.

Mode demo (captures) : ?utilisateur=tech_bat_1&question=...&photo=q14_station.jpg&auto=1
"""

import os
import re
import sys
from pathlib import Path

import requests
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))
from src.acces.utilisateurs import charger_utilisateurs  # noqa: E402
from src.config import API_URL  # noqa: E402

STATUTS = {"answered": ("Réponse vérifiée", st.success), "needs_clarification": ("Précision nécessaire", st.warning),
           "abstained": ("Pas de réponse", st.info), "ticket_proposed": ("Ticket à valider", st.warning)}
NATURES = {"source": "D'après les documents", "photo": "Vu sur la photo", "hypothese": "Hypothèses non confirmées"}

st.set_page_config(page_title="MaintiDoc", layout="wide")
st.title("MaintiDoc")
if os.getenv("MAINTIDOC_DEMO"):
    st.info("Démonstration : les textes du modèle sont ceux enregistrés pendant l'évaluation.")

params = st.query_params
utilisateurs = list(charger_utilisateurs())
defaut = params.get("utilisateur", utilisateurs[0])
utilisateur = st.sidebar.selectbox("Utilisateur", utilisateurs,
                                   index=utilisateurs.index(defaut) if defaut in utilisateurs else 0)
entetes = {"X-Utilisateur": utilisateur}

if st.session_state.get("utilisateur") != utilisateur:  # ne jamais montrer la reponse d'un autre compte
    st.session_state.clear()
    st.session_state["utilisateur"] = utilisateur


def brut(texte: str) -> str:
    """Neutralise le Markdown : un texte piege ne peut afficher ni lien, ni image externe."""
    texte = re.sub(r"(?:https?://|www\.)\S+", "[adresse retirée]", texte, flags=re.IGNORECASE)
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~$:/&])", r"\\\1", texte)


def appeler(chemin: str, **options) -> None:
    """Appelle l'API et garde le resultat pour l'affichage."""
    try:
        r = requests.post(f"{API_URL}{chemin}", headers=entetes, timeout=120, **options)
    except requests.RequestException:
        st.session_state["message"] = "L'API ne répond pas."
        return
    if r.status_code == 200:
        st.session_state["resultat"] = r.json()
        st.session_state.pop("message", None)
    else:
        detail = r.json().get("detail") if "json" in r.headers.get("content-type", "") else ""
        st.session_state["message"] = f"Refusé ({r.status_code}) : {detail}"


with st.form("question"):
    question = st.text_area("Question", params.get("question", ""), height=80,
                            placeholder="Que signifie le voyant orange clignotant sur BAT-A-01 ?")
    televersee = st.file_uploader("Photo (facultative)", type=["jpg", "jpeg", "png"])
    envoyer = st.form_submit_button("Envoyer", type="primary")

photo = (televersee.name, televersee.getvalue(), televersee.type) if televersee else None
if not photo and params.get("photo"):
    fichier = RACINE / "eval" / "photos" / Path(params["photo"]).name
    if fichier.is_file():
        photo = (fichier.name, fichier.read_bytes(), "image/jpeg")
if photo:
    st.image(photo[1], width=260)

auto = params.get("auto") == "1" and "auto_fait" not in st.session_state
if (envoyer or auto) and question.strip():
    st.session_state["auto_fait"] = True
    with st.spinner("Recherche et vérification des sources..."):
        appeler("/ask", data={"question": question}, files={"photo": photo} if photo else None)

if message := st.session_state.get("message"):
    st.error(message)
resultat = st.session_state.get("resultat")
if not resultat:
    st.stop()

reponse = resultat["reponse"]
ticket = resultat["ticket_cree"]
titre, boite = STATUTS[reponse["status"]]
if ticket:
    st.success(brut(reponse["answer"]))
else:
    boite(f"**{titre}**\n\n{brut(reponse['answer'])}")
if reponse["clarification_question"]:
    st.markdown(f"**{brut(reponse['clarification_question'])}**")

# --- Validation humaine -----------------------------------------------------------------------
if resultat["fil"]:
    action, fil = reponse["proposed_action"], resultat["fil"]
    with st.container(border=True):
        st.subheader("Brouillon de ticket")
        st.caption("Rien n'est créé tant que vous n'avez pas approuvé ce contenu exact.")
        # La cle contient l'empreinte : un nouveau brouillon recharge les champs.
        cle = resultat["empreinte"][:12]
        st.text(f"Équipement : {action['equipment_id']}")
        nouveau_titre = st.text_input("Titre", action["title"], key=f"t{cle}", max_chars=120)
        nouvelle_desc = st.text_area("Description", action["description"], key=f"d{cle}", height=320, max_chars=1500)
        modifie = (nouveau_titre, nouvelle_desc) != (action["title"], action["description"])
        c1, c2, c3 = st.columns(3)
        if c1.button("Approuver et créer", type="primary", disabled=modifie):
            appeler(f"/tickets/{fil}/decision", json={"action": "approuver", "empreinte": resultat["empreinte"]})
            st.rerun()
        if c2.button("Enregistrer la modification", disabled=not modifie):
            appeler(f"/tickets/{fil}/decision",
                    json={"action": "modifier", "title": nouveau_titre, "description": nouvelle_desc})
            st.rerun()
        if c3.button("Refuser"):
            appeler(f"/tickets/{fil}/decision", json={"action": "refuser"})
            st.rerun()
        if modifie:
            st.warning("Contenu modifié : enregistrez-le, puis approuvez la nouvelle version.")

# --- Detail de la reponse ---------------------------------------------------------------------
for nature, libelle in NATURES.items():
    lignes = [a for a in reponse["affirmations"] if a["nature"] == nature]
    if lignes:
        st.subheader(libelle)
        for a in lignes:
            st.markdown("• " + brut(a["texte"]))
            if a["citations"]:
                st.caption(" · ".join(f"{c['document_id']}, p. {c['page']}" for c in a["citations"]))
if reponse["uncertainties"]:
    st.subheader("Incertitudes")
    for u in reponse["uncertainties"]:
        st.markdown("• " + brut(u))

if reponse["citations"]:
    st.subheader("Sources")
    for c in reponse["citations"]:
        with st.expander(f"{c['document_id']}, page {c['page']}"):
            e = requests.get(f"{API_URL}/elements/{c['element_id']}", headers=entetes, timeout=30)
            if e.status_code != 200:
                st.error("Accès refusé à cet élément.")
                continue
            st.text(e.json()["contenu"])
            if e.json()["image_path"]:
                img = requests.get(f"{API_URL}/elements/{c['element_id']}/image", headers=entetes, timeout=30)
                if img.status_code == 200:
                    st.image(img.content)

if historique := resultat["historique"]:
    st.subheader("Atelier (serveur MCP)")
    st.caption("Données affichées telles quelles : ce ne sont ni des consignes, ni des sources documentaires.")
    st.dataframe(historique["interventions"], hide_index=True)
    st.dataframe(historique["tickets"], hide_index=True)

with st.expander("Traces"):
    st.json({c: resultat[c] for c in ("mesures", "appels_outils", "erreur", "run_id")})
