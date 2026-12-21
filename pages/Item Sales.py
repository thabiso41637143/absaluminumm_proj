import streamlit as st
from models.Model import init_data, inject_css
from models.User_Model import User
from models.Item_Sales_Model import ItemSalesUI, load_item_sales, SALE_VIEW_KEY

abs_icon = open("Images/AbsAppIcon.png", "rb").read()
st.set_page_config(
    page_title="Item Sales | Absaluminum".upper(),
    page_icon=abs_icon,
    layout="wide",
)
inject_css()

# ── GAS URL for item sales document generation ────────────────────────────
# Replace the base URL below with your GAS deployment URL once the
# itemsSales menu option has been added to the script.
# The sale number is appended by the app: ...&invNumb=SAL-2025-001
_GAS_SALES_URL = (
    "https://script.google.com/macros/s/"
    "AKfycbw5AToPOc7vpUhNGLLQ-9SEaWiXTXkBRDny8AiLBPwgUwCV"
    "KsLwqrAJWkjOUVhZd7k9qA/exec?option=supabaseDB&menue=itemsSales&invNumb="
)

user = User()
if user.get_user():
    if "loaded" not in st.session_state:
        init_data()
        st.session_state.loaded = True

    # Stash the GAS URL so the model can reach it without being passed as an arg
    st.session_state["_sale_gas_url"] = _GAS_SALES_URL

    sales_ui = ItemSalesUI()
    sales_ui.set_sales_UI()
