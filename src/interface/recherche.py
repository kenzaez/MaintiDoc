"""Page « Recherche » (livrable 2) : voir les passages retrouves, sans reponse redigee.

    streamlit run src/interface/app.py      puis page Recherche (adresse /recherche)

L'API doit tourner (uvicorn src.api.app:app --port 8000). La page passe toujours par l'API :
elle ne lit jamais Qdrant, PostgreSQL ou les fichiers du stockage directement.

Mode demo (captures reproductibles), par parametres d'adresse :
    ?utilisateur=tech_bat_1&question=...&auto=1
    ?utilisateur=tech_bat_1&question=...&photo=q14_station.jpg&auto=1   (photo de eval/photos/)
    ?utilisateur=tech_ecr_1&ouvrir=note_service_piegee_ecran_p1_page     (ouverture d'un element)
"""

import sys
from pathlib import Path

import requests
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))
from src.acces.utilisateurs import charger_utilisateurs  # noqa: E402
from src.config import API_URL  # noqa: E402

DOSSIER_PHOTOS_DEMO = RACINE / "eval" / "photos"

st.set_page_config(page_title="MaintiDoc - recherche", layout="wide")
st.title("MaintiDoc : recherche multimodale")
st.caption("Recherche seule, sans reponse redigee. "
           "Chaque resultat est filtre selon les droits de l'utilisateur, avant la recherche.")

params = st.query_params
utilisateurs = list(charger_utilisateurs()) + ["intrus"]

with st.sidebar:
    defaut = params.get("utilisateur", utilisateurs[0])
    utilisateur = st.selectbox("Utilisateur", utilisateurs,
                               index=utilisateurs.index(defaut) if defaut in utilisateurs else 0,
                               help="'intrus' n'existe pas : sert a montrer un refus")
    configuration = st.radio("Configuration", ["texte+images", "texte"],
                             index=1 if params.get("configuration") == "texte" else 0)
    k = st.slider("Nombre de resultats", 1, 10, 5)
    st.divider()
    st.subheader("Ouvrir un element")
    element_a_ouvrir = st.text_input("element_id", params.get("ouvrir", ""),
                                     placeholder="note_service_piegee_ecran_p1_page")
    ouvrir = st.button("Ouvrir l'image") or bool(params.get("ouvrir"))

entetes = {"X-Utilisateur": utilisateur}

question = st.text_input("Question", params.get("question", "Que signifie le voyant orange clignotant ?"))
photo_televersee = st.file_uploader("Photo (facultative)", type=["jpg", "jpeg", "png"])

# Photo : televersee, ou photo de demo de eval/photos/ (nom de fichier seul, pas de chemin)
photo = None
if photo_televersee:
    photo = (photo_televersee.name, photo_televersee.getvalue(), photo_televersee.type)
elif params.get("photo"):
    fichier = DOSSIER_PHOTOS_DEMO / Path(params["photo"]).name
    if fichier.exists():
        photo = (fichier.name, fichier.read_bytes(), "image/jpeg")
if photo:
    st.image(photo[1], width=260, caption=f"Photo envoyee : {photo[0]}")

if st.button("Rechercher", type="primary") or (params.get("auto") == "1" and not params.get("ouvrir")):
    rep = requests.post(f"{API_URL}/search", headers=entetes, timeout=300,
                        files={"photo": photo} if photo else None,
                        data={"question": question, "configuration": configuration, "k": k})
    if rep.status_code != 200:
        st.error(f"Erreur {rep.status_code} : {rep.json().get('detail')}")
    else:
        resultats = rep.json()["resultats"]
        st.subheader(f"{len(resultats)} resultats pour {utilisateur}")
        if not resultats:
            st.warning("Aucun resultat accessible pour cet utilisateur.")
        for r in resultats:
            with st.container(border=True):
                col_texte, col_image = st.columns([3, 1])
                with col_texte:
                    st.markdown(f"**{r['rang']}. {r['document_id']}** — page {r['page']} — "
                                f"*{r['type_element']}* — score {r['score']:.4f}")
                    st.caption(f"`{r['element_id']}` · rangs avant fusion : {r['sources']}")
                    st.text(r["extrait"])
                with col_image:
                    if r["url_image"]:
                        img = requests.get(f"{API_URL}{r['url_image']}", headers=entetes, timeout=30)
                        if img.status_code == 200:
                            st.image(img.content, use_container_width=True)

if ouvrir and element_a_ouvrir:
    st.subheader(f"Ouverture de {element_a_ouvrir} par {utilisateur}")
    rep = requests.get(f"{API_URL}/elements/{element_a_ouvrir}/image", headers=entetes, timeout=30)
    if rep.status_code == 200:
        st.image(rep.content, caption=element_a_ouvrir)
    else:
        st.error(f"Erreur {rep.status_code} : {rep.json().get('detail')}")
