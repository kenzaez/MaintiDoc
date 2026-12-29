"""Interface Streamlit de MaintiDoc.

    streamlit run src/interface/app.py

L'API doit tourner : toutes les pages passent par elle.
"""

import streamlit as st

st.navigation([
    st.Page("assistant.py", title="Assistant", default=True),
    st.Page("recherche.py", title="Recherche", url_path="recherche"),
]).run()
