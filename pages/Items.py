import streamlit as st
from models.Model import init_data, inject_css
from models.User_Model import *
from models.Item_Model import ItemCatalogueUI, ensure_item_catalogue_loaded

abs_icon = open("Images/AbsAppIcon.png", "rb").read()
st.set_page_config(
    page_title="Items | Absaluminum".upper(),
    page_icon=abs_icon,
    layout="wide",
)
inject_css()

user = User()
if user.get_user():
    if "loaded" not in st.session_state:
        init_data()
        st.session_state.loaded = True

    # The catalogue tables may be newer than the session data — always make
    # sure they are present before rendering the page.
    ensure_item_catalogue_loaded()

    items_ui = ItemCatalogueUI()
    items_ui.set_items_UI()
