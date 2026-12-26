import streamlit as st
import requests
import json
import sqlite3
import re
import pandas as pd
from datetime import datetime, timedelta, date, time
import threading
from urllib.parse import urlencode
from supabase import create_client
from dotenv import load_dotenv
import os

load_dotenv()

def _get_supabase():
    """
    Return a Supabase client that is scoped to the current Streamlit session.
    Creating it once per session (instead of once at module import) prevents
    the JWT-expired error on long-running deployments like Streamlit Cloud,
    where the module-level client would go stale without the process restarting.
    """
    if "supabase_client" not in st.session_state:
        st.session_state.supabase_client = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_KEY"),
        )
    return st.session_state.supabase_client

# Module-level proxy — all existing code that does `supabase.table(...)` keeps
# working without any changes elsewhere in the codebase.
class _SupabaseProxy:
    """Thin proxy that forwards every attribute access to the per-session client."""
    def __getattr__(self, name):
        return getattr(_get_supabase(), name)

supabase = _SupabaseProxy()

# ---------------------------------------------------------------------------
# Shared CSS – call inject_css() once per page instead of duplicating the
# block in every module that imports Model.
# ---------------------------------------------------------------------------
_CSS = """
<style>
/* ---------- PAGE BACKGROUND ---------- */
.stApp {
    background-color: #e4ebed;
    font-family: "Segoe UI", sans-serif;
}
/* ---------- BASE TEXT (stronger contrast for readability) ---------- */
.stApp, .stApp p, .stApp li, .stApp label, .stApp span, .stMarkdown {
    color: #1f2937;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
    text-rendering: optimizeLegibility;
}
/* ---------- HEADERS ---------- */
h1, h2, h3 {
    color: #111827;
    font-weight: 600;
}
/* ---------- CARDS ---------- */
.card {
    background-color: #ffffff;
    padding: 1.2rem;
    border-radius: 12px;
    box-shadow: 0 4px 10px rgba(0,0,0,0.06);
    margin-bottom: 1rem;
}
/* ---------- BUTTONS ---------- */
.stButton > button {
    border-radius: 8px;
    padding: 0.5rem 1.2rem;
    font-weight: 500;
}
.stButton > button[kind="primary"] {
    background-color: #59afcf;
    color: white;
    border: none;
}
.stButton > button[kind="secondary"] {
    background-color: #b3e1f2;
    color: #1f2937;
}
/* ---------- DATAFRAME ---------- */
[data-testid="stDataFrame"] {
    background-color: white;
    border-radius: 12px;
    padding: 0.5rem;
}
/* ---------- RADIO / SELECT ---------- */
.stRadio > label, .stSelectbox > label {
    font-weight: 500;
    color: #374151;
}

/* ==========================================================================
   MOBILE / SMALL-SCREEN OVERRIDES
   Streamlit shrinks type and cramps padding on narrow viewports. These rules
   only apply at <= 640px so the desktop layout is unchanged.
   ========================================================================== */
@media (max-width: 640px) {
    /* Give the app breathing room and a readable base size */
    html, body, .stApp {
        font-size: 17px;      /* base bumped up from browser default ~14-16px */
    }
    /* Tighten the default top/side padding so content isn't squeezed */
    .block-container {
        padding-top: 1rem !important;
        padding-left: 0.9rem !important;
        padding-right: 0.9rem !important;
    }
    /* Body copy — larger and higher contrast */
    .stApp p, .stApp li, .stApp label, .stMarkdown, .stApp span {
        font-size: 1.02rem !important;
        line-height: 1.5 !important;
        color: #1f2937 !important;
    }
    /* Headings scaled for small screens (still clearly hierarchical) */
    h1 { font-size: 1.6rem !important; }
    h2 { font-size: 1.35rem !important; }
    h3 { font-size: 1.15rem !important; }
    /* Inputs: bigger text + 16px minimum stops iOS Safari auto-zooming on focus */
    .stTextInput input,
    .stNumberInput input,
    .stDateInput input,
    .stSelectbox div[data-baseweb="select"] {
        font-size: 16px !important;
    }
    /* Buttons: full-height tap targets and readable label */
    .stButton > button {
        font-size: 1rem !important;
        padding: 0.65rem 1rem !important;
    }
    /* Metrics (KPI numbers on the dashboard) — keep them legible, not huge */
    [data-testid="stMetricValue"] {
        font-size: 1.4rem !important;
    }
    [data-testid="stMetricLabel"] {
        font-size: 0.9rem !important;
    }
    /* Dataframes/tables: allow horizontal scroll instead of crushing columns */
    [data-testid="stDataFrame"] {
        font-size: 0.9rem !important;
        overflow-x: auto !important;
    }
}
</style>
"""

def inject_css():
    """Inject shared app CSS. Safe to call multiple times – Streamlit deduplicates."""
    st.markdown(_CSS, unsafe_allow_html=True)

def fmt_currency(x, decimals=2):
    """Safely format a value as Rand currency.

    Handles None, NaN, negative numbers, strings, and any other type that
    can't be coerced — always returning a string so the resulting DataFrame
    column is a clean string dtype (Arrow-safe for st.dataframe).
    """
    try:
        if x is None:
            val = 0.0
        elif isinstance(x, float) and pd.isna(x):
            val = 0.0
        else:
            val = float(x)
    except (TypeError, ValueError):
        return str(x)
    return f"R {val:,.{decimals}f}"

def gen_inv_numb():
    st.session_state.inv_numbs  = supabase.table("invGenerator")\
    .select("gen_id").eq("status","unused").execute().data
    if not st.session_state.inv_numbs:
        st.session_state.inv_numbs = supabase.table("invGenerator").insert({"status": "unused",}).execute().data

    st.session_state.gen_inv_numb = st.session_state.inv_numbs[0]['gen_id']

def get_totals():
    st.session_state.invoice_totals = supabase.table("Totals").select("*").execute().data

def get_invoice_details():
    st.session_state.invoice_details = supabase.table("InvoiceDetails").select("*").execute().data

def get_items():
    st.session_state.items_details = supabase.table("Items").select("*").execute().data

def get_item_groups():
    """Load the item-catalogue groups (Windows, Doors, Sliding Doors, ...).

    Fails soft: if the ItemGroups table has not been created yet (the
    supabase/migrations/20250901000000_create_item_catalogue.sql migration
    has not been run), the app keeps working with an empty group list.
    """
    try:
        st.session_state.item_groups = (
            supabase.table("ItemGroups").select("*").order("sort_order").execute().data or []
        )
        st.session_state.item_groups_ready = True
    except Exception as ex:
        print(f"[get_item_groups] error: {ex}")
        st.session_state.item_groups = []
        st.session_state.item_groups_ready = False

def get_item_catalogue():
    """Load the reusable product/price catalogue (distinct from the Items
    table, which stores line items of a specific quotation/invoice)."""
    try:
        st.session_state.item_catalogue = (
            supabase.table("ItemCatalogue").select("*").order("code").execute().data or []
        )
        st.session_state.item_catalogue_ready = True
    except Exception as ex:
        print(f"[get_item_catalogue] error: {ex}")
        st.session_state.item_catalogue = []
        st.session_state.item_catalogue_ready = False

def get_item_systems():
    """Load all ItemSystems rows (item_id + systems_ref_id + price).
    Joined with Systems so callers have system_name and spec available."""
    try:
        st.session_state.item_systems = (
            supabase.table("ItemSystems")
            .select("*, Systems(system_name, spec)")
            .order("systems_ref_id")
            .execute().data or []
        )
        st.session_state.item_systems_ready = True
    except Exception as ex:
        print(f"[get_item_systems] error: {ex}")
        st.session_state.item_systems = []
        st.session_state.item_systems_ready = False

def get_systems_master():
    """Load the Systems master table (brand definitions)."""
    try:
        st.session_state.systems_master = (
            supabase.table("Systems")
            .select("*")
            .order("system_name")
            .execute().data or []
        )
        st.session_state.systems_master_ready = True
    except Exception as ex:
        print(f"[get_systems_master] error: {ex}")
        st.session_state.systems_master = []
        st.session_state.systems_master_ready = False

def get_item_sales():
    """Load ItemSales summary (fails soft if table not yet created)."""
    try:
        st.session_state.item_sales = (
            supabase.table("ItemSales")
            .select("*")
            .order("created_at", desc=True)
            .execute().data or []
        )
        st.session_state.item_sales_ready = True
    except Exception as ex:
        print(f"[get_item_sales] error: {ex}")
        st.session_state.item_sales = []
        st.session_state.item_sales_ready = False

def send_whatsapp_pdf(to_number: str, pdf_url: str, message: str):
    """Send a WhatsApp message with a PDF attachment via Twilio.

    Returns (success: bool, info: str).
    Falls back gracefully if Twilio credentials are not configured.

    to_number  — international format, digits only e.g. '27711234567'
                 OR already prefixed 'whatsapp:+27711234567'
    pdf_url    — publicly accessible URL (Google Drive direct download)
    message    — text body of the message
    """
    sid   = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN",  "")
    from_ = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")

    if not sid or not token or sid.startswith("YOUR_"):
        return False, "Twilio credentials not configured. Update TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env"

    # Normalise the to number
    digits = re.sub(r"\D", "", to_number)
    if digits.startswith("0") and len(digits) == 10:
        digits = "27" + digits[1:]
    to_wa = f"whatsapp:+{digits}"

    try:
        from twilio.rest import Client as TwilioClient
        client = TwilioClient(sid, token)
        client.messages.create(
            from_=from_,
            to=to_wa,
            body=message,
            media_url=[pdf_url],
        )
        return True, f"Sent to {to_wa}"
    except Exception as ex:
        return False, str(ex)

def get_invoice_summary():
    st.session_state.invoice_summary = supabase.table("InvoiceSummary").select("*").execute().data

def get_customer_category():
    st.session_state.customer_category = supabase.table("CustomerCategory").select("category, starting_number").execute().data

def init_data():
    gen_inv_numb()
    qoutSummary()
    get_invoice_details()
    get_totals()
    get_items()
    get_invoice_summary()
    get_customer_category()
    get_item_groups()
    get_item_catalogue()
    get_item_systems()
    get_systems_master()
    get_item_sales()
    # Build O(1) lookup indexes so callers don't have to linear-scan the lists.
    st.session_state._qout_summary_idx   = {q['inv_numb']: q for q in st.session_state.qouteSummary}
    st.session_state._inv_details_idx    = {d['inv_numb']: d for d in st.session_state.invoice_details}
    st.session_state._inv_totals_idx     = {t['inv_numb']: t for t in st.session_state.invoice_totals}
    st.session_state._items_idx          = {}
    for item in st.session_state.items_details:
        st.session_state._items_idx.setdefault(item['inv_numb'], []).append(item)
    # Catalogue lookup indexes (product price list — not invoice line items)
    st.session_state._catalogue_idx      = {i.get('item_id'): i for i in st.session_state.item_catalogue}
    st.session_state._group_name_idx     = {g['group_id']: g['group_name'] for g in st.session_state.item_groups}
    st.session_state._group_items_idx    = {}
    for item in st.session_state.item_catalogue:
        st.session_state._group_items_idx.setdefault(item.get('group_id'), []).append(item)
    # ItemSystems index: item_id → list of system variants
    # The join returns nested Systems dict — flatten it for easy access.
    st.session_state._item_systems_idx   = {}
    for sv in st.session_state.item_systems:
        nested = sv.get("Systems") or {}
        sv["system_name"] = nested.get("system_name", "—")
        sv["spec"]        = nested.get("spec", "")
        st.session_state._item_systems_idx.setdefault(sv.get("item_id"), []).append(sv)
    # Systems master index: systems_ref_id → system row
    st.session_state._systems_master_idx = {
        s["systems_ref_id"]: s
        for s in st.session_state.systems_master
    }
    # Mark any quotations older than 31 days as Overdue
    mark_overdue_quotations()

def mark_overdue_quotations():
    """Check every active quotation's inv_date. If it is older than 31 days
    and still in a Waiting state, update its status to Overdue both in
    Supabase and in the local session-state list.
    InProgress quotations are intentionally excluded — they must not be
    downgraded to Overdue regardless of age."""
    today     = date.today()
    cutoff    = today - timedelta(days=31)
    to_update = []

    for det in st.session_state.invoice_details:
        inv_numb = det.get("inv_numb")
        inv_date_raw = det.get("inv_date")
        if not inv_date_raw:
            continue
        try:
            inv_date = date.fromisoformat(str(inv_date_raw)[:10])
        except (ValueError, TypeError):
            continue

        if inv_date > cutoff:
            continue   # not old enough

        # Only mark quotations that are still open (not invoiced / overdue already)
        qout = st.session_state._qout_summary_idx.get(inv_numb)
        if not qout:
            continue
        status = str(qout.get("status", "")).lower()
        if status == "waiting":
            to_update.append(inv_numb)

    if to_update:
        # Batch update Supabase – one call per record (Supabase JS SDK doesn't
        # support multi-row updates with different values in one call)
        for inv_numb in to_update:
            supabase.table("QouteSummary").update({"status": "Overdue"}).eq("inv_numb", inv_numb).execute()

        # Reflect the change in the local session-state lists immediately so
        # the UI shows the correct status without a full reload
        for q in st.session_state.qouteSummary:
            if q.get("inv_numb") in to_update:
                q["status"] = "Overdue"

        # Rebuild the index to pick up the status changes
        st.session_state._qout_summary_idx = {
            q["inv_numb"]: q for q in st.session_state.qouteSummary
        }

def qoutSummary():
    st.session_state.qouteSummary = supabase.table("QouteSummary")\
    .select("inv_numb, inv_to, payed_amount, total_amount, oust_amount, status, qoute_doc, qoute_pdf").execute().data

def init_users():
    st.session_state.int_users = supabase.table("users")\
    .select("user_id, full_names, type, home_location, work_location, email, group_id, contact_numbers, comments")\
    .in_('group_id', [219, 207]).execute().data

def init_staff_rate():
    st.session_state.init_staffrate = supabase.table('StaffRates').select('*').execute().data

def init_att_reg():
    st.session_state.init_att_register = supabase.table('StaffAttendance').select('*').execute().data

def init_loans():
    st.session_state.init_loans = supabase.table('StaffLoans').select('*').execute().data

def init_payments():
    st.session_state.init_payments = supabase.table('StaffPayment').select('*').execute().data

#Invoice Qoutation class
class InvQouteUI:
    def __init__(self, invQouteUrl = None, tax_rate = 0.15, deposite_rate = 0.7):
        self.TAX_RATE = tax_rate
        self.DEPOSITE_RATE = deposite_rate
        self.invQouteUrl = invQouteUrl
        if "loaded" not in st.session_state:
            init_data()
            st.session_state.loaded = True
        if 'material_df' not in st.session_state:
            st.session_state.material_df = pd.DataFrame(columns=["Description", "Unit price", "Quantity", "Total amount"])
            st.session_state.edit_material_df = pd.DataFrame(columns=["Description", "Unit price", "Quantity"])

    def cust_details(self):
        st.write("**Customer Details**")
        # Only pass value= when the widget key isn't already in session state.
        # If the key exists, Streamlit uses the session state value and ignores value=.
        if "Invto" not in st.session_state:
            st.session_state["Invto"] = st.session_state.edit_qout_inv.get("Invto") or ""
        if "cust_tax" not in st.session_state:
            st.session_state["cust_tax"] = st.session_state.edit_qout_inv.get("cust_tax") or ""
        if "email" not in st.session_state:
            st.session_state["email"] = st.session_state.edit_qout_inv.get("email") or ""
        if "contnumb" not in st.session_state:
            st.session_state["contnumb"] = st.session_state.edit_qout_inv.get("contnumb") or ""
        if "adr" not in st.session_state:
            st.session_state["adr"] = st.session_state.edit_qout_inv.get("adr") or ""
        if "order_number" not in st.session_state:
            st.session_state["order_number"] = st.session_state.edit_qout_inv.get("order_number") or ""
        self.inv_to = st.text_input("Invoiced To", key="Invto")
        self.cust_tax = st.text_input("Client VAT", key="cust_tax")
        self.cust_email = st.text_input("Client Email", key="email")
        self.cust_cont = st.text_input("Contact Numbers", key="contnumb")
        self.cust_addr = st.text_area("Client Address", key="adr", height="content")
        # custtype may not be in session state yet on first render (the selectbox
        # in inv_details hasn't run yet), so also check edit_qout_inv as a fallback.
        effective_custtype = (
            st.session_state.get("custtype")
            or st.session_state.edit_qout_inv.get("custtype")
        )
        if effective_custtype == "ALW Properties":
            self.order_number = st.text_input("Order Number", key="order_number")
        else:
            st.session_state["order_number"] = ""

    def totals(self):
        st.write("**TOTALS**")
        st.session_state["sub_tot"] = float(st.session_state.material_df["Total amount"].sum())
        self.sub_total = st.number_input("Sub Total",format="%0.2f", key="sub_tot", min_value=0.00, disabled=True)

        st.session_state["less_disc"] = float(st.session_state.material_df["Total amount"].sum() - st.session_state.get("discount_input_value", 0.00))
        self.tot_less_disc = st.number_input("Total Less Discount",format="%0.2f", min_value=0.00, disabled=True, key="less_disc")

        st.session_state["tax_amount"] = float(st.session_state.get("tax_input", 0.00))
        self.tot_inc_tax = st.number_input("Total Amount Inc Tax",format="%0.2f", min_value=0.00, disabled=True, key="tax_amount")

        st.session_state["tot_bal"] = float(self.tot_less_disc + self.tot_inc_tax + st.session_state.get("inst_cost_input", 0.00))
        self.tot_balance = st.number_input("Total Balance",format="%0.2f", min_value=0.00,disabled=True, key="tot_bal")

    def additional_totals(self):
        self.tax_input, self.discount_input, self.deposite_input, self.inst_cost_input = [0.00, 0.00, 0.00, 0.00]

        st.write("**ADDITIONAL TOTALS**")

        self.discount = st.checkbox("Add Discount", value=False, key="add_disc")
        if self.discount:
            st.session_state['discount_input_value'] = st.number_input("**Discount**",format="%0.2f", min_value=self.discount_input, max_value=float(st.session_state.material_df["Total amount"].sum()), key="discount_input")
        else:
            st.session_state['discount_input_value'] = 0.00

        subtotal = float(st.session_state.material_df["Total amount"].sum())

        self.inst_cost = st.checkbox("Add Installation Cost", value=True, key="add_inst")
        if self.inst_cost:
            calc_inst = round(subtotal * 0.1, 2)
            prev_subtotal_inst = st.session_state.get("_inst_cost_subtotal")
            prev_inst = st.session_state.get("inst_cost_input")

            if prev_subtotal_inst is None:
                # First render — seed with the calculated default
                st.session_state['inst_cost_input'] = calc_inst
            elif prev_subtotal_inst != subtotal:
                # Subtotal changed — only auto-update if the user hasn't manually overridden.
                # A manual override means the stored value differs from what the old subtotal formula would give.
                old_calc = round(prev_subtotal_inst * 0.1, 2)
                if prev_inst is None or round(float(prev_inst), 2) == old_calc:
                    # Value still matches the formula — follow the subtotal
                    st.session_state['inst_cost_input'] = calc_inst

            st.session_state['_inst_cost_subtotal'] = subtotal
            self.inst_cost_input = st.number_input("**Installation Cost**", format="%0.2f", min_value=0.00, key="inst_cost_input")
        else:
            st.session_state['inst_cost_input'] = 0.00
            st.session_state.pop('_inst_cost_subtotal', None)
        
        self.tax = st.checkbox("Add Tax Rate", value=False, key="add_tax", disabled=True)
        if self.tax:
            st.session_state['tax_input'] = float(((st.session_state.material_df["Total amount"].sum()) + self.inst_cost_input) * self.TAX_RATE)
            self.tax_input = st.number_input("**Tax Rate**",format="%0.2f", min_value=self.tax_input, disabled=True, key="tax_input")
        else:
            st.session_state['tax_input'] = 0.00
        
        self.deposite = st.checkbox("Add Deposit", value=True, key="add_dep")
        if st.session_state.get('add_dep'):
            self.total_am = float((subtotal + st.session_state.get("inst_cost_input", 0.0) + st.session_state.get("tax_input", 0.0)) - st.session_state.get('discount_input_value', 0.00))
            calc_dep = round(self.total_am * self.DEPOSITE_RATE, 2)
            prev_total_am_dep = st.session_state.get("_dep_total_am")
            prev_dep = st.session_state.get("dep_input")

            if prev_total_am_dep is None:
                # First render — seed with the calculated default
                st.session_state['dep_input'] = calc_dep
            elif prev_total_am_dep != self.total_am:
                # Running total changed — only auto-update if the user hasn't manually overridden.
                old_calc_dep = round(prev_total_am_dep * self.DEPOSITE_RATE, 2)
                if prev_dep is None or round(float(prev_dep), 2) == old_calc_dep:
                    st.session_state['dep_input'] = calc_dep

            st.session_state['_dep_total_am'] = self.total_am
            self.deposite_input = st.number_input("**Deposit**", format="%0.2f", min_value=0.00, max_value=self.total_am, key="dep_input")
        else:
            st.session_state['dep_input'] = 0.00
            st.session_state.pop('_dep_total_am', None)

    def add_items_validator(self, item_descr, item_unit_price):
        self.valid = []
        if item_descr == None or item_descr.strip(" ") == "":
            self.valid.append(f"Please add the description of the item first on the **Descriptions** section.")

        if not item_unit_price > 0:
            self.valid.append(f"Please set the price of the product on **Unit Price** section")

        if st.session_state.get("custtype", None) == None:
            self.valid.append(f"Please make sure that you **select customer** first")
        
        if len(self.valid) > 0:
            self.validate_dilog(self.valid)
        return self.valid

    def add_items(self, item_descr, item_unit_price, item_qty, item_total_price):

        self.add_valid = self.add_items_validator(item_descr, item_unit_price)
        if len(self.add_valid) == 0:
            st.session_state.material_df.loc[len(st.session_state.material_df)] = [item_descr, item_unit_price, item_qty, item_total_price]
            st.session_state["current_status"] = "Reset"
            
    def capture_items(self):
        # ── Ensure both DataFrames always exist before anything reads them ──
        if "material_df" not in st.session_state:
            st.session_state.material_df = pd.DataFrame(
                columns=["Description", "Unit price", "Quantity", "Total amount"]
            )
        if "edit_material_df" not in st.session_state:
            st.session_state.edit_material_df = pd.DataFrame(
                columns=["Description", "Unit price", "Quantity"]
            )

        # ── Reset staging editor after a successful "Add to Items" ──────────
        if st.session_state.get("current_status", "") == "Reset":
            st.session_state.edit_material_df = pd.DataFrame(
                columns=["Description", "Unit price", "Quantity"]
            )
            st.session_state["current_status"] = ""
            if "materials_editor" in st.session_state:
                del st.session_state["materials_editor"]

        # ════════════════════════════════════════════════════════════════════
        # SECTION 1 — MATERIALS (staging / input area)
        # ════════════════════════════════════════════════════════════════════
        st.markdown(
            "<p style='font-size:1rem; font-weight:700; color:#1f2937; "
            "margin-bottom:0.2rem;'>📦 MATERIALS</p>"
            "<p style='font-size:0.82rem; color:#6b7280; margin-top:0;'>"
            "Add your rows below, then click <b>Add to Items</b> to confirm them.</p>",
            unsafe_allow_html=True,
        )

        st.data_editor(
            st.session_state.edit_material_df,
            num_rows="dynamic",
            width="stretch",
            key="materials_editor",
            column_config={
                "Description": st.column_config.TextColumn("Description", width="large"),
                "Unit price":  st.column_config.NumberColumn("Unit Price (R)", min_value=0, format="R %.2f"),
                "Quantity":    st.column_config.NumberColumn("Qty", min_value=1),
            },
        )

        add_col, _ = st.columns([1, 3])
        with add_col:
            add_clicked = st.button("➕ Add to Items", type="primary", use_container_width=True)

        if add_clicked:
            editor_state = st.session_state.get("materials_editor", {})
            base_df = st.session_state.edit_material_df.copy()

            # Apply added rows
            added_rows = editor_state.get("added_rows", [])
            if added_rows:
                base_df = pd.concat(
                    [base_df, pd.DataFrame(added_rows, columns=base_df.columns)],
                    ignore_index=True,
                )

            # Apply in-place edits
            for row_idx, changes in editor_state.get("edited_rows", {}).items():
                for col, val in changes.items():
                    base_df.at[int(row_idx), col] = val

            # Apply deletions
            deleted = editor_state.get("deleted_rows", [])
            base_df = base_df.drop(index=deleted).reset_index(drop=True)

            # Coerce + calculate Total amount
            base_df["Unit price"] = pd.to_numeric(base_df["Unit price"], errors="coerce").fillna(0.0)
            base_df["Quantity"]   = pd.to_numeric(base_df["Quantity"],   errors="coerce").fillna(1).astype(int)
            base_df["Total amount"] = base_df["Unit price"] * base_df["Quantity"]

            valid_rows = base_df[
                (base_df["Description"].notna()) &
                (base_df["Description"].str.strip() != "") &
                (base_df["Unit price"] > 0)
            ]

            if st.session_state.get("custtype") is None:
                st.warning("⚠️ Please select a customer type before adding items.")
            elif valid_rows.empty:
                st.warning("⚠️ Fill in at least one row with a Description and a Unit price greater than R 0.")
            else:
                st.session_state.material_df = pd.concat(
                    [st.session_state.material_df, valid_rows],
                    ignore_index=True,
                )
                st.session_state["current_status"] = "Reset"
                st.rerun()

        st.markdown("<hr style='border:1px solid #d1d5db; margin: 1rem 0;'>", unsafe_allow_html=True)

        # ════════════════════════════════════════════════════════════════════
        # SECTION 2 — LIST OF ITEMS (confirmed list)
        # ════════════════════════════════════════════════════════════════════
        item_count = len(st.session_state.material_df)
        st.markdown(
            f"<p style='font-size:1rem; font-weight:700; color:#1f2937; margin-bottom:0.2rem;'>"
            f"🧾 LIST OF ITEMS "
            f"<span style='font-weight:400; font-size:0.85rem; color:#6b7280;'>"
            f"({item_count} item{'s' if item_count != 1 else ''})</span></p>",
            unsafe_allow_html=True,
        )

        if item_count == 0:
            st.info("No items added yet. Use the MATERIALS table above to add items.")
        elif st.session_state.get("edit items"):
            # ── Editable mode ───────────────────────────────────────────────
            confirmed_edited = st.data_editor(
                st.session_state.material_df,
                num_rows="dynamic",
                width="stretch",
                key="edit_materials_editor",
                column_config={
                    "Description":  st.column_config.TextColumn("Description", width="large"),
                    "Unit price":   st.column_config.NumberColumn("Unit Price (R)", min_value=0, format="R %.2f"),
                    "Quantity":     st.column_config.NumberColumn("Qty", min_value=1),
                    "Total amount": st.column_config.NumberColumn("Total (R)", disabled=True, format="R %.2f"),
                },
            )
            confirmed_edited["Unit price"]   = pd.to_numeric(confirmed_edited["Unit price"],   errors="coerce").fillna(0.0)
            confirmed_edited["Quantity"]     = pd.to_numeric(confirmed_edited["Quantity"],     errors="coerce").fillna(1).astype(int)
            confirmed_edited["Total amount"] = confirmed_edited["Unit price"] * confirmed_edited["Quantity"]

            save_col, cancel_col, _ = st.columns([1, 1, 3])
            with save_col:
                if st.button("💾 Save Changes", type="primary", use_container_width=True):
                    st.session_state.material_df = confirmed_edited.copy()
                    st.session_state["edit items"] = False
                    st.rerun()
            with cancel_col:
                if st.button("✖ Cancel", use_container_width=True):
                    st.session_state["edit items"] = False
                    st.rerun()
        else:
            # ── Read-only display ────────────────────────────────────────────
            display_df = st.session_state.material_df.copy(deep=True)
            display_df["Unit price"]   = display_df["Unit price"].apply(lambda x: f"R {float(x):.2f}" if pd.notna(x) else x)
            display_df["Total amount"] = display_df["Total amount"].apply(lambda x: f"R {float(x):.2f}" if pd.notna(x) else x)
            st.dataframe(
                display_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "Description":  st.column_config.TextColumn("Description"),
                    "Unit price":   st.column_config.TextColumn("Unit Price"),
                    "Quantity":     st.column_config.NumberColumn("Qty"),
                    "Total amount": st.column_config.TextColumn("Total"),
                },
            )

            edit_col, _ = st.columns([1, 4])
            with edit_col:
                if st.button("✏️ Edit Items", use_container_width=True):
                    st.session_state["edit items"] = True
                    st.rerun()

        st.markdown("<hr style='border:1px solid #d1d5db; margin: 1rem 0;'>", unsafe_allow_html=True)

        # ════════════════════════════════════════════════════════════════════
        # SECTION 3 — TOTALS
        # ════════════════════════════════════════════════════════════════════
        self.sub_total = st.session_state.material_df["Total amount"].sum()

        left, right = st.columns(2, border=True)
        with left:
            self.additional_totals()
        with right:
            self.totals()



    def summary(self):
        def _val(key):
            v = st.session_state.get(key)
            return str(v).strip() if v not in (None, "") else "—"

        st.divider()
        st.markdown("## 🧾 Quotation / Invoice Summary")
        st.caption("Please review the details below before finalising.")

        # ── Header: document + customer details ──────────────────────────
        with st.container(border=True):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Document Details**")
                st.markdown(f"- **Number:** {_val('Invnumb')}")
                st.markdown(f"- **Customer Type:** {_val('custtype')}")
                _date = st.session_state.get("date")
                _due  = st.session_state.get("duedate")
                st.markdown(f"- **Date:** {_date.strftime('%d %b %Y') if _date else '—'}")
                st.markdown(f"- **Due Date:** {_due.strftime('%d %b %Y') if _due else '—'}")
            with col2:
                st.markdown("**Customer Details**")
                st.markdown(f"- **Invoiced To:** {_val('Invto')}")
                st.markdown(f"- **Client VAT:** {_val('cust_tax')}")
                st.markdown(f"- **Email:** {_val('email')}")
                st.markdown(f"- **Contact:** {_val('contnumb')}")
                st.markdown(f"- **Address:** {_val('adr')}")
                if st.session_state.get("custtype") == "ALW Properties":
                    st.markdown(f"- **Order Number:** {_val('order_number')}")

        # ── Items table (currency-formatted, read-only) ──────────────────
        st.markdown("**Items**")
        items_df = st.session_state.material_df.copy(deep=True)
        for col in ("Unit price", "Total amount"):
            if col in items_df.columns:
                items_df[col] = items_df[col].apply(
                    lambda x: f"R {float(x):,.2f}" if pd.notna(x) and str(x) != "" else x
                )
        st.dataframe(
            items_df,
            hide_index=True,
            width="stretch",
            column_config={
                "Description":  st.column_config.TextColumn("Description"),
                "Unit price":   st.column_config.TextColumn("Unit Price"),
                "Quantity":     st.column_config.NumberColumn("Qty"),
                "Total amount": st.column_config.TextColumn("Total"),
            },
        )

        # ── Totals block ──────────────────────────────────────────────────
        with st.container(border=True):
            st.markdown("**Totals**")
            rows = [("Sub Total", st.session_state.get('sub_tot', 0))]
            if st.session_state.get("discount_input_value", 0) > 0:
                rows.append(("Discount", -float(st.session_state.get('discount_input_value', 0))))
            rows.append(("Total Less Discount", st.session_state.get('less_disc', 0)))
            if st.session_state.get("inst_cost_input", 0) > 0:
                rows.append(("Installation Cost", st.session_state.get('inst_cost_input', 0)))
            if st.session_state.get("tax_input", 0) > 0:
                rows.append(("Tax", st.session_state.get('tax_input', 0)))
            if st.session_state.get("dep_input", 0) > 0:
                rows.append(("Deposit", st.session_state.get('dep_input', 0)))

            for label, amount in rows:
                lc, rc = st.columns([3, 1])
                lc.markdown(label)
                rc.markdown(f"R {float(amount or 0):,.2f}")

        st.markdown(
            f"<div style='background:#1f2937; color:white; padding:10px 16px; "
            f"border-radius:8px; text-align:center; font-size:1.15rem; font-weight:700;'>"
            f"TOTAL: R {float(st.session_state.get('tot_bal', 0) or 0):,.2f}</div>",
            unsafe_allow_html=True,
        )
        st.divider()
    
    def invnumb_exists(self, invoice_numb: int) -> bool:
        response = (
            supabase.table("InvoiceDetails").select("inv_numb").eq("inv_numb", invoice_numb)
            .limit(1)
            .execute()
        )

        return bool(response.data)

    def submit_inv_qout_details(self):
        st.write("Submitting details to the server")
        print("Submitting details to the server")

        # Read from the snapshot taken when Generate was clicked — guaranteed non-None
        sub = st.session_state.get("_submission", {})
        inv_numb  = sub.get("Invnumb")
        items_df  = sub.get("material_df", st.session_state.material_df)

        if not inv_numb:
            st.error("❌ Invoice number is missing. Please go back and re-select the customer.")
            return

        items = []
        for _, row in items_df.iterrows():
            items.append({
                "inv_numb":         int(inv_numb),
                "item_description": row["Description"],
                "unit_price":       row["Unit price"],
                "quantity":         row["Quantity"],
                "total_price":      row["Total amount"],
            })

        inv_details = {
            "inv_date":    sub.get("date").isoformat(),
            "inv_numb":    int(inv_numb),
            "inv_to":      sub.get("Invto"),
            "inv_duedate": sub.get("duedate").isoformat(),
            "cust_group":  sub.get("custtype"),
            "cust_email":  sub.get("email"),
            "cust_numb":   sub.get("contnumb"),
            "cust_address":sub.get("adr"),
            "cust_tax":    int(sub.get("cust_tax")) if sub.get("cust_tax") else 0,
            "order_number": sub.get("order_number") or None,
        }

        total_inv = {
            "inv_numb":          int(inv_numb),
            "total_balance":     float(sub.get("tot_bal") or 0),
            "total_inctax":      float(sub.get("tax_input") or 0),
            "total_lessdisc":    float(sub.get("less_disc") or 0),
            "sub_total":         float(sub.get("sub_tot") or 0),
            "deposit":           float(sub.get("dep_input") or 0),
            "tax_rate":          0.15,
            "installation_cost": float(sub.get("inst_cost_input") or 0),
            "discount":          float(sub.get("discount_input_value") or 0),
        }

        self.invQouteUrl += str(inv_details.get("inv_numb"))

        if not self.invnumb_exists(invoice_numb=inv_details.get("inv_numb")):
            # ── NEW quotation — insert all rows ───────────────────────────
            try:
                response = supabase.table("InvoiceDetails").insert(inv_details).execute()
                response = supabase.table("Items").insert(items).execute()
                response = supabase.table("Totals").insert(total_inv).execute()
                respond = supabase.table("invGenerator").update({"status": "used"})\
                .eq("gen_id", sub.get("gen_inv_numb")).execute()
                st.write(f"Change status of the following number to used: {sub.get('gen_inv_numb')}")

                with st.spinner("⏳ Generating qoutation... Please wait."):
                    results_invqout = requests.get(self.invQouteUrl, timeout=120)

                print(f"[GAS] status={results_invqout.status_code}")
                print(f"[GAS] response text={results_invqout.text[:500]}")

                if results_invqout.status_code != 200:
                    st.error(f"❌ The document server returned an error (HTTP {results_invqout.status_code}). "
                             f"The data was saved — please retry generating from Manage Quotations.")
                    return

                raw_text = results_invqout.text.strip()
                if not raw_text:
                    st.error("❌ The document server returned an empty response. "
                             "The data was saved — please retry generating from Manage Quotations.")
                    return

                try:
                    parsed = json.loads(raw_text)
                except json.JSONDecodeError as je:
                    st.error(f"❌ Could not read the server response (not valid JSON): {je}\n\nRaw response: {raw_text[:300]}")
                    return

                self.reset_ui(parsed)

            except requests.exceptions.Timeout:
                st.error("❌ The request to the document server timed out. "
                         "The data was saved — please retry generating from Manage Quotations.")
            except Exception as e:
                st.error(f"❌ An unexpected error occurred: {e}")
                print(f"[submit_inv_qout_details] error: {e}")

        else:
            # ── EXISTING quotation — update DB rows then regenerate document ──
            # inv_details includes inv_numb which is not updatable, so exclude it
            details_update = {k: v for k, v in inv_details.items() if k != "inv_numb"}
            totals_update  = {k: v for k, v in total_inv.items() if k != "inv_numb"}

            try:
                with st.spinner("⏳ Updating quotation... Please wait."):
                    # Update header and totals
                    supabase.table("InvoiceDetails").update(details_update)\
                        .eq("inv_numb", int(inv_numb)).execute()

                    # Replace items: delete existing rows then re-insert
                    supabase.table("Items").delete()\
                        .eq("inv_numb", int(inv_numb)).execute()
                    supabase.table("Items").insert(items).execute()

                    # Update totals
                    supabase.table("Totals").update(totals_update)\
                        .eq("inv_numb", int(inv_numb)).execute()

                    # Update QouteSummary totals — preserve payed_amount, recalculate outstanding
                    existing_summary = st.session_state.get("_qout_summary_idx", {}).get(int(inv_numb), {})
                    payed = float(existing_summary.get("payed_amount") or 0)
                    new_total = float(total_inv.get("total_balance") or 0)
                    supabase.table("QouteSummary").update({
                        "total_amount": new_total,
                        "oust_amount":  max(new_total - payed, 0),
                    }).eq("inv_numb", int(inv_numb)).execute()

                    # Regenerate the document via GAS
                    results_invqout = requests.get(self.invQouteUrl, timeout=120)

                print(f"[GAS update] status={results_invqout.status_code}")
                print(f"[GAS update] response text={results_invqout.text[:500]}")

                if results_invqout.status_code != 200:
                    st.error(f"❌ The document server returned an error (HTTP {results_invqout.status_code}). "
                             f"The data was saved — please retry generating from Manage Quotations.")
                    return

                raw_text = results_invqout.text.strip()
                if not raw_text:
                    st.error("❌ The document server returned an empty response. "
                             "The data was saved — please retry generating from Manage Quotations.")
                    return

                try:
                    parsed = json.loads(raw_text)
                except json.JSONDecodeError as je:
                    st.error(f"❌ Could not read the server response (not valid JSON): {je}\n\nRaw response: {raw_text[:300]}")
                    return

                # Update the PDF/Doc links in QouteSummary from the new GAS response
                if isinstance(parsed, dict):
                    link_update = {}
                    if parsed.get("qoute_pdf"):
                        link_update["qoute_pdf"] = parsed["qoute_pdf"]
                    if parsed.get("qoute_doc"):
                        link_update["qoute_doc"] = parsed["qoute_doc"]
                    if link_update:
                        supabase.table("QouteSummary").update(link_update)\
                            .eq("inv_numb", int(inv_numb)).execute()

                self.reset_ui(parsed)

            except requests.exceptions.Timeout:
                st.error("❌ The request to the document server timed out. "
                         "The data was saved — please retry generating from Manage Quotations.")
            except Exception as e:
                st.error(f"❌ An unexpected error occurred while updating: {e}")
                print(f"[submit_inv_qout_details update] error: {e}")
            
    def print_qoute_results(self):
        st.success("✅ Qoutation completed")
        df = st.session_state.qoute_results

        # Format currency columns only if present
        for col in ("payed_amount", "total_amount", "oust_amount"):
            if col in df.columns:
                df[col] = df[col].apply(fmt_currency)

        st.dataframe(
            df,
            hide_index=True,
            column_config={
                'inv_numb':     st.column_config.TextColumn('Invoice No'),
                'inv_to':       st.column_config.TextColumn('Invoiced To'),
                'qout_name':    st.column_config.TextColumn('Qoute Name'),
                'total_amount': st.column_config.TextColumn('Total Amount (R)'),
                'payed_amount': st.column_config.TextColumn('Amount Paid (R)'),
                'oust_amount':  st.column_config.TextColumn('Outstanding (R)'),
                'status':       st.column_config.TextColumn('Status'),
                'qoute_pdf':    st.column_config.LinkColumn('PDF File', display_text='View PDF'),
                'qoute_doc':    st.column_config.LinkColumn('Doc File', display_text='View Doc'),
            }
        )
        st.session_state.results_status = False

    def clear_gui(self):
        st.session_state.material_df.drop(st.session_state.material_df.index, inplace=True)

    def reset_ui(self, results=pd.DataFrame()):
        st.session_state.qoute_results = pd.DataFrame([results])
        if not st.session_state.get("edit_qout_inv"):
            from models import Draft_Model as draft
            draft.clear(self.invQouteUrl)
            draft.reset_form_state()
        init_data() 
        self.clear_gui()       
        st.session_state.results_status = True
        st.session_state.loaded = True
        st.session_state.finalise_details = False
        st.rerun()
        
    def gen_ui(self, gen_message=""):
        # ── Step 3: show completed result ────────────────────────────────
        if st.session_state.get('results_status', False):
            if 'qoute_results' in st.session_state:
                self.print_qoute_results()
            if st.button('**Close**'):
                st.rerun()
            return

        # ── Step 2: show summary + finalise/edit buttons ──────────────────
        if st.session_state.get('finalise_details', False):
            self.summary()

            col_edit, col_finalise, col_cancel = st.columns([1, 1, 1])
            with col_edit:
                if st.button("✏️ Edit Details", use_container_width=True):
                    # Write values directly into the widget session state keys
                    # so the form re-renders with the correct values.
                    st.session_state["Invto"]    = st.session_state.get("Invto")
                    st.session_state["cust_tax"] = st.session_state.get("cust_tax")
                    st.session_state["email"]    = st.session_state.get("email")
                    st.session_state["contnumb"] = st.session_state.get("contnumb")
                    st.session_state["adr"]      = st.session_state.get("adr")
                    st.session_state["custtype"] = st.session_state.get("custtype")
                    st.session_state["Invnumb"]  = st.session_state.get("Invnumb")
                    st.session_state["date"]     = st.session_state.get("date")
                    st.session_state["duedate"]  = st.session_state.get("duedate")
                    # Snapshot into edit_qout_inv as backup for date fallback
                    st.session_state.edit_qout_inv = {
                        "Invto":    st.session_state.get("Invto"),
                        "cust_tax": st.session_state.get("cust_tax"),
                        "email":    st.session_state.get("email"),
                        "contnumb": st.session_state.get("contnumb"),
                        "adr":      st.session_state.get("adr"),
                        "custtype": st.session_state.get("custtype"),
                        "Invnumb":  st.session_state.get("Invnumb"),
                        "date":     st.session_state.get("date"),
                        "duedate":  st.session_state.get("duedate"),
                    }
                    st.session_state.finalise_details = False
                    st.session_state._editing_draft = True
                    st.rerun()
            with col_finalise:
                if st.button("✅ Finalise Details", type="primary", use_container_width=True):
                    self.submit_inv_qout_details()
            with col_cancel:
                if st.button("✖ Cancel", use_container_width=True):
                    st.session_state.finalise_details = False
                    st.session_state.update_qoutation = False
                    st.session_state.edit_qoutation = False
                    st.rerun()
            return

        # ── Step 1: show the form ─────────────────────────────────────────
        # Auto-saved draft (new documents only, not edits of saved ones).
        track_draft = not st.session_state.edit_qout_inv
        if track_draft:
            from models import Draft_Model as draft
            restored_at = draft.restore_once(self.invQouteUrl)
            if restored_at:
                note, discard = st.columns([4, 1], vertical_alignment="center")
                note.info("📝 Your unfinished draft was restored. Changes are saved automatically.")
                if discard.button("🗑 Discard draft", use_container_width=True):
                    draft.clear(self.invQouteUrl)
                    draft.reset_form_state()
                    self.clear_gui()
                    st.session_state.pop("edit_material_df", None)
                    st.rerun()

        left, right = st.columns(2, border=True)
        with left:
            self.cust_details()
        with right:
            self.inv_details()

        mat = st.columns(1, border=True)
        with mat[0]:
            self.capture_items()

        if st.session_state.get("current_status", "") == "Reset":
            st.rerun()

        if track_draft:
            draft.save(self.invQouteUrl)

        # Show what's still needed before the document can be generated.
        missing = self.missing_requirements()
        if missing:
            st.info("ℹ️ To enable **Generate**, please provide: " + ", ".join(f"**{m}**" for m in missing))

        left_button, _, right_button = st.columns([1, 1, 1])
        with left_button:
            if st.button(gen_message, disabled=bool(missing), type="primary", use_container_width=True):
                # Validate optional contact fields before moving to summary
                contact_errors = self.validate_contact_fields()
                if contact_errors:
                    self.validate_dilog(contact_errors)
                else:
                    self.warning_validator()
                    # Snapshot all form values now while widgets are rendered
                    st.session_state._submission = {
                        "Invnumb":              st.session_state.get("Invnumb"),
                        "Invto":                st.session_state.get("Invto"),
                        "cust_tax":             st.session_state.get("cust_tax"),
                        "email":                st.session_state.get("email"),
                        "contnumb":             st.session_state.get("contnumb"),
                        "adr":                  st.session_state.get("adr"),
                        "order_number":         st.session_state.get("order_number"),
                        "custtype":             st.session_state.get("custtype"),
                        "date":                 st.session_state.get("date"),
                        "duedate":              st.session_state.get("duedate"),
                        "sub_tot":              st.session_state.get("sub_tot"),
                        "less_disc":            st.session_state.get("less_disc"),
                        "tax_input":            st.session_state.get("tax_input"),
                        "tot_bal":              st.session_state.get("tot_bal"),
                        "dep_input":            st.session_state.get("dep_input"),
                        "inst_cost_input":      st.session_state.get("inst_cost_input"),
                        "discount_input_value": st.session_state.get("discount_input_value"),
                        "material_df":          st.session_state.material_df.copy(),
                        "gen_inv_numb":         st.session_state.get("gen_inv_numb"),
                    }
                    st.session_state.finalise_details = True
                    st.session_state.pop("_editing_draft", None)
                    st.rerun()
        with right_button:
            if st.button("Cancel Quotation", use_container_width=True):
                st.session_state.update_qoutation = False
                st.session_state.edit_qoutation = False
                st.rerun()

    def inv_details(self, cust_type = ""):
        cust_type = {}
        for record in st.session_state.customer_category:
            cust_type[record['category']] = record["starting_number"]       

        st.write("**Invoice Details**")
        if st.session_state.edit_qout_inv and not st.session_state.get("_editing_draft") and not st.session_state.get("_is_clone"):
            # Editing a previously saved quotation — lock the customer selector
            st.session_state["custtype"] = st.session_state.edit_qout_inv.get("custtype")
            if "Invnumb" not in st.session_state:
                st.session_state["Invnumb"] = str(st.session_state.edit_qout_inv.get("Invnumb") or "")
            self.cust_selection = st.selectbox("Select Customer", cust_type.keys(), index=None,
                                               key="custtype", disabled=True)
            self.inv_no = st.text_input("Inv Number", disabled=True, key="Invnumb")
        else:
            # New quotation or returning from summary — customer selector is editable
            keys = list(cust_type.keys())
            saved_type = st.session_state.edit_qout_inv.get("custtype") if st.session_state.edit_qout_inv else None
            default_index = keys.index(saved_type) if saved_type in keys else None
            self.cust_selection = st.selectbox("Select Customer", keys, index=default_index,
                                               placeholder="Select customer", key="custtype", disabled=False)
            if self.cust_selection:
                # Only regenerate the inv number if it isn't already set (preserve on return from summary)
                if not st.session_state.get("Invnumb"):
                    st.session_state['Invnumb'] = f"{cust_type[self.cust_selection]}{date.today().year}{st.session_state.gen_inv_numb}"

            self.inv_no = st.text_input("Inv Number", disabled=True, key="Invnumb")

        if st.session_state.edit_qout_inv:
            def _to_date(val):
                """Convert a DB value (string, datetime, or date) to a date object."""
                if isinstance(val, date) and not isinstance(val, datetime):
                    return val
                if isinstance(val, datetime):
                    return val.date()
                if isinstance(val, str):
                    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                        try:
                            return datetime.strptime(val, fmt).date()
                        except ValueError:
                            continue
                return None

            saved_date = _to_date(st.session_state.edit_qout_inv.get("date")) or date.today()
            saved_due  = _to_date(st.session_state.edit_qout_inv.get("duedate")) or (saved_date + timedelta(days=30))
            # Always overwrite — a stale string from a prior run would crash date_input
            st.session_state["date"]    = saved_date
            st.session_state["duedate"] = saved_due
        else:
            if not st.session_state.get("date"):
                st.session_state["date"] = date.today()
            if not st.session_state.get("duedate"):
                st.session_state["duedate"] = st.session_state["date"] + timedelta(days=30)

        self.inv_date    = st.date_input("Inv Date",     format="DD-MM-YYYY", key="date")
        self.in_due_date = st.date_input("Inv Due Date", format="DD-MM-YYYY", key="duedate")

        # Guard against widget returning None before session state is set
        if self.inv_date is None:
            self.inv_date = st.session_state.get("date") or date.today()
        if self.in_due_date is None:
            self.in_due_date = st.session_state.get("duedate") or (self.inv_date + timedelta(days=30))
            
        return [self.inv_no, self.inv_date.strftime("%d %b %Y"), self.in_due_date.strftime("%d %b %Y")]
        
    def warning_validator(self):
        self.warnings = []

        # Note: .get(key, "") still returns None if the key exists with a None
        # value, so coerce with `or ""` before calling .strip().
        if not str(st.session_state.get("email") or "").strip():
            self.warnings.append("Email not filled!")

        if not str(st.session_state.get("contnumb") or "").strip():
            self.warnings.append("You didn't capture the client contact numbers!")

        if not str(st.session_state.get("adr") or "").strip():
            self.warnings.append("Client address was not added!")

        for w in self.warnings:
            st.warning(w)

    # ── Validation helpers ────────────────────────────────────────────────
    def missing_requirements(self):
        """Return a list of unmet requirements for generating a quotation/invoice.
        Empty list means the Generate button can be enabled."""
        missing = []
        # Required: Invoiced To
        if not str(st.session_state.get("Invto", "") or "").strip():
            missing.append("Invoiced To")
        # Required: Select Customer
        if st.session_state.get("custtype") is None:
            missing.append("Select Customer")
        # Required: at least one item
        df = st.session_state.get("material_df")
        if df is None or getattr(df, "shape", (0,))[0] == 0:
            missing.append("At least one item")
        return missing

    def is_ready_to_generate(self):
        return len(self.missing_requirements()) == 0

    @staticmethod
    def _valid_email(value):
        return re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value.strip()) is not None

    @staticmethod
    def _valid_phone(value):
        # Allow digits, spaces, +, -, parentheses; require 7–15 digits total.
        digits = re.sub(r"\D", "", value)
        return 7 <= len(digits) <= 15

    def validate_contact_fields(self):
        """Validate optional email/contact ONLY when they are filled.
        Returns a list of error messages (empty = all good)."""
        errors = []
        email = str(st.session_state.get("email", "") or "").strip()
        phone = str(st.session_state.get("contnumb", "") or "").strip()
        if email and not self._valid_email(email):
            errors.append(f"'{email}' is not a valid email address.")
        if phone and not self._valid_phone(phone):
            errors.append(f"'{phone}' is not a valid contact number.")
        return errors

    def finalise_inv_qout(self):
        # Required-field guard (belt-and-braces; the button is also disabled).
        self.input_validator = [f"Please provide: **{m}**" for m in self.missing_requirements()]
        if self.input_validator:
            self.validate_dilog(self.input_validator)
            return

        # Validate optional contact fields only when filled.
        contact_errors = self.validate_contact_fields()
        if contact_errors:
            self.validate_dilog(contact_errors)
            return

        # Soft warnings for empty optional fields, then present the summary.
        self.warning_validator()
        self.summary()

    @st.dialog("Invoice To")
    def validate_dilog(self, message):
        for m in message:
            st.write(m)

        if st.button("OKAY"):
            st.rerun()

    def __str__(self):
        return "Details of the user interface"

#Get data class
class  LoadStaffData:
    def __init__(self):
        self.load_trips_status = False
        self.load_cust_type_status = False
    
    def load_staff_tables(self):
        # Pass the callable, not the result of calling it.
        # Also avoid overwriting the method name with a status string.
        t = threading.Thread(target=self.get_staff_tables)
        t.start()
        t.join()  # Wait for the network call to finish before returning status.
        return st.session_state.get('tables error')

    def get_staff_tables(self):
        try:
            api_conne = requests.get("https://script.google.com/macros/s/AKfycbyZeOUxL5wj-shkOiysBLaLstwqNf2xRbz5r7MJNHBvdkR2qb2M_GEhxOg09hn-FIeRXg/exec?option=dataReader&menue=passdb")
            staff_tables = json.loads(api_conne.text)
            st.session_state['tables'] = staff_tables
            st.session_state["load_table_status"] = True
            self.load_staff_tables = "Completed"
            st.session_state['tables error'] = False
        except Exception as ex:
            print(ex)
            st.error("Failed to connect to the server and load tables")
            st.session_state['tables error'] = True

    def load_staff_trips(self):
        t = threading.Thread(target=self.get_staff_trips)
        t.start()
        t.join()
        return st.session_state.get('trips error')
    
    def get_staff_trips(self):
        try:
            api_conne = requests.get("https://script.google.com/macros/s/AKfycbyZeOUxL5wj-shkOiysBLaLstwqNf2xRbz5r7MJNHBvdkR2qb2M_GEhxOg09hn-FIeRXg/exec?option=dataReader&menue=getabsstaff")
            staff_trips = json.loads(api_conne.text)
            st.session_state['trips'] = staff_trips
            st.session_state["load_trips_status"] = True
            self.load_staff_trips = "Completed"
            st.session_state['trips error'] = False
        except Exception as ex:
            print(ex)
            st.error("Failed to connect to the server and load days for the staff")
            st.session_state['trips error'] = True

    def load_staff(self):
        self.load_staff_tables()
        self.load_staff_trips()
        if st.session_state.get('tables error') or st.session_state['trips error']:
            return True
        return False

#Staff Class
class StaffData:
    def __init__(self):
        self.staff_data = LoadStaffData()
        self.staff_db = sqlite3.connect("staffDatabase.db")
        self.staff_cursor = self.staff_db.cursor()
        self.data_success = not self.set_days()

    def __del__(self):
        """Close the SQLite connection when this object is garbage-collected."""
        try:
            self.staff_db.close()
        except Exception:
            pass

    def run_query_list(self, query_list = []):
        try:
            for query in query_list:
                self.staff_cursor.execute(query)
            self.staff_db.commit()
        except Exception:
            st.error(f"An error occured while running the query list{query_list}", icon="🚨")

    def set_tables(self):
        error_status = False
        if not st.session_state.get("load_table_status"):
            error_status = self.staff_data.load_staff()
        if not error_status:
            if st.session_state.get("load_table_status"):
                self.run_query_list(st.session_state.get("tables", {}).get('create tables', [])) 

        return error_status           

    def set_days(self):
        error_status = self.set_tables()
        if not error_status:
            if not st.session_state.get("load_trips_status"):
                self.staff_data.load_staff_trips()
            
            if st.session_state.get("load_table_status"):
                self.run_query_list(st.session_state.get('trips', {}).get("deleteData",[]))
                self.run_query_list(st.session_state.get('trips', {}).get("query",[]))
        return error_status

    def get_user(self, staff_id):
        if self.data_success:
            self.staff_cursor.execute("SELECT * FROM USER WHERE UPPER(userId) = ?",(staff_id,))
            return self.staff_cursor.fetchall()
        return []

    def get_staff_summary(self, staff_id):
        if self.data_success:
            return f"""
\nSalary: R
\nRate: R 
\nTotal number of days: {self.get_user_numdays(staff_id)} 
\n"""
        return f"failed to load staff summary data."

    def get_user_numdays(self, staff_id):
        if self.data_success:
            self.staff_cursor.execute("SELECT COUNT(*) FROM TRIPS WHERE UPPER(passid) = ?",(staff_id,))
            return self.staff_cursor.fetchone()[0]
        return 0

    def get_all_user(self):
        if self.data_success:
            self.staff_cursor.execute("SELECT * FROM USER")
            return self.staff_cursor.fetchall()
        return []
    
    def get_staff_dates(self, staff_id):
        if self.data_success:
            self.staff_cursor.execute("SELECT tripDate FROM TRIPS WHERE UPPER(passid) = ?",(staff_id,))
            return pd.DataFrame(self.staff_cursor.fetchall(), columns=["Date"])
        return f"No dates found"
    
    def get_staff_profile(self, staff_id):
        if self.data_success:
            data = self.get_user(staff_id)[0]
            return f"""**Staff ID:** {data[0]}
\n**Name:** {data[2]}
\n**Contacts:** {data[3]}
\n**Residential Address:** {data[5]}
\n**Company Name:** {data[6]}
"""
        return f"Staff data not found."

    #still under construction
    def get_staff_loan(self, staff_id): 
        return f"No loan is found"
    
    def get_all_staff_names(self):
        data = [(staff[0], staff[2])for staff in self.get_all_user()]
        return data

#Staff summary
class staffSummary:
    def __init__(self):
        self.staff_summary = StaffData()
        self.staff_cursor = self.staff_summary.staff_cursor
        self.data_success = self.staff_summary.data_success

    def get_staff_summary(self):
        if self.data_success:
            self.staff_cursor.execute("SELECT COUNT(*) FROM USER")
            numb_staff = self.staff_cursor.fetchone()[0]
            self.staff_cursor.execute("SELECT COUNT(*) FROM TRIPS")
            numb_days = self.staff_cursor.fetchone()[0]

            return f"""Total number of staff: {numb_staff}
    \nTotal number of days:{numb_days}"""
        return f"Failed to load staff data from the server."

    def get_staff_days_chat(self):
        if self.data_success:
            staff_names = []
            staff_days = []
            for  staff_id, staff_name in self.staff_summary.get_all_staff_names():
                staff_names.append(staff_name)
                staff_days.append(self.staff_summary.get_user_numdays(staff_id))
            
            data = pd.DataFrame({
                "Staff Names": staff_names, "Number of Days": staff_days
            })

            data = data.set_index("Staff Names")

            st.bar_chart(data)
            
#Suparbase staff details start here.
class AbsStaff:
    def __init__(self, abs_user):
        self.abs_user = abs_user
        self.att_reg = StaffAttendence(staff=self.abs_user)
        self.contract = Contract(staff=self.abs_user)
        self.loans = Loans(staff=self.abs_user)
        self.payments = StaffPayment(staff=self.abs_user)

    def get_profile(self):
        return f"""**Staff ID:** {self.abs_user.get('user_id')}
    \n**Name:** {self.abs_user.get('full_names')}
    \n**Contacts:** {self.abs_user.get('contact_numbers') if self.abs_user.get('contact_numbers') else ''}
    \n**Residential Address:** {self.abs_user.get('home_location')}
    \n**Company Name:** {self.abs_user.get('work_location')}
    """

    def get_summary(self):
        """
        Markdown summary: total days attended and salary, broken down by each
        rate/contract the staff member has used, plus a grand total.
        """
        rows, total_days, total_salary = self.contract.salary_breakdown()

        if not rows:
            base = (
                f"\n**Total days attended:** {int(self.att_reg.get_tot_days())}"
                f"\n\n**Salary:** R 0.00  \n*No active contract/rate set up yet.*\n"
            )
            outstanding = self.loans.get_total_outstanding()
            if outstanding > 0:
                base += f"\n⚠️ **Outstanding loan: −R {outstanding:,.2f}**\n"
            return base

        lines = ["| Rate / Job | Basis | Days | Hours | Salary |",
                 "|---|---|---:|---:|---:|"]
        for r in rows:
            label = r['rate_type'] or "—"
            if r.get('description') and r['rate_type'] in ('Per Job', 'Contract'):
                label = f"{r['rate_type']}: {r['description']}"
            rtype = str(r['rate_type'] or '').lower()
            if rtype == 'daily':
                basis = f"R {float(r['amount'] or 0):.2f}/day"
            elif rtype == 'hourly':
                basis = f"R {float(r['amount'] or 0):.2f}/hr"
            else:
                basis = f"R {float(r['amount'] or 0):.2f} fixed"
            lines.append(
                f"| {label} | {basis} | {r['days']} | {r['hours']:.0f} | R {r['salary']:.2f} |"
            )
        table = "\n".join(lines)

        # Outstanding loans reduce the payable salary.
        outstanding = self.loans.get_total_outstanding()
        net_salary  = total_salary - outstanding

        # total_days here counts only UNPAID days (paid days are historic and
        # excluded from the salary calc above).
        if total_days == 0 and total_salary == 0:
            base = (
                "\n✅ **No unpaid days pending.** All worked days have been paid.\n\n"
                "*Click 📅 Days to view the full history.*\n"
            )
            if outstanding > 0:
                base += f"\n⚠️ **Outstanding loan: −R {outstanding:,.2f}**\n"
            return base

        summary = (
            f"\n**Unpaid days pending payment:** {total_days}  \n"
            f"*Paid days are historic — click 📅 Days to view them.*\n\n"
            f"{table}\n\n"
            f"**Gross salary due: R {total_salary:,.2f}**\n"
        )
        if outstanding > 0:
            summary += (
                f"\n⚠️ **Outstanding loan: −R {outstanding:,.2f}**\n\n"
                f"**Net payable: R {net_salary:,.2f}**\n"
            )
        return summary

    def get_pay_figures(self):
        """Convenience: (gross_salary, outstanding_loan) for the pay form."""
        _, _, gross = self.contract.salary_breakdown()
        outstanding = self.loans.get_total_outstanding()
        return gross, outstanding

    def get_staff_dates(self):
        return f"No dates found"
    
    def get_staff_loan(self): 
        return f"No loan is found"
    
    def get_contract_summary(self):
        return f"Contract"
    
    def print_staff_dates(self):
        self.att_reg.print_att()
        
class Users:
    def __init__(self):
        if not 'int_users' in st.session_state:
            init_users()
        
        if not 'init_staffrate' in st.session_state:
            init_staff_rate()

        if not 'init_att_register' in st.session_state:
            init_att_reg()

        if not 'init_loans' in st.session_state:
            init_loans()

        if not 'init_payments' in st.session_state:
            init_payments()
    
    def print_details(self):
        st.write(st.session_state.int_users)
    
    def get_user(self, user_id):
        for u in self.get_all_users():
            if user_id == u.get('user_id'):
                return u
        
        return None
    
    def get_all_users(self):
        return st.session_state.int_users
    
    def get_abs_staff(self):
        abs_staff = []
        for u in self.get_all_users():
            if u.get('group_id') == 219:
                abs_staff.append(u)
        
        return abs_staff
    
    def get_user_profile(self, user_id):
        user_prof = self.get_user(user_id=user_id)
        if user_prof:
            return f"""**Staff ID:** {user_prof.get('user_id')}
\n**Name:** {user_prof.get('full_names')}
\n**Contacts:** {user_prof.get('contact_numbers') if user_prof.get('contact_numbers') else ''}
\n**Residential Address:** {user_prof.get('home_location')}
\n**Company Name:** {user_prof.get('work_location')}
"""
        return f"Staff data not found."

class Contract:
    def __init__(self, staff):
        self.staff = staff
        self.cont_data = {'staff_id': self.staff.get('user_id'), 'status': 'Active'}
    
    def set_gui(self):
        staff_id = self.staff.get('user_id')
        st.write(f"Create New Rate for: {self.staff.get('full_names')}")
        rate_type = st.selectbox(
            "Rate Type",
            options=['Daily', 'Hourly', 'Monthly', 'Weekly', 'Per Job', 'Contract'],
            key=f'contract_type_{staff_id}', index=None, placeholder='Select Rate Type'
        )

        # ── Per Job / Contract need an identifier so multiple concurrent
        #    jobs/contracts for the same staff member can be told apart. ──
        description = None
        if rate_type == 'Per Job':
            description = st.text_input(
                "Job Name / Reference",
                key=f'contract_desc_{staff_id}',
                placeholder="e.g. Kitchen windows – 12 Main St",
            )
            st.caption("Identifies this specific job when capturing attendance.")
        elif rate_type == 'Contract':
            description = st.text_input(
                "Contract Link / Reference",
                key=f'contract_desc_{staff_id}',
                placeholder="e.g. https://... or CONTRACT-2026-014",
            )
            st.caption("The staff contract link or reference number.")

        amount = st.number_input(
            label="Rate Amount (R)", min_value=0.00, format="%0.2f",
            key=f'rate_amount_{staff_id}',
        )
        status = st.selectbox(
            "Status", options=['Active', 'Completed', 'Paused', 'Suspended', 'Closed'],
            key=f'contract_status_{staff_id}', index=0,
        )

        self.cont_data['rate_type']   = rate_type
        self.cont_data['amount']      = amount
        self.cont_data['status']      = status
        self.cont_data['description'] = (description or "").strip() or None

        col1, col2 = st.columns(2, border=False)
        with col2:
            if st.button("Save Contract", key=f"save_contract_{staff_id}"):
                self.create_contract()
        with col1:
            if st.button("Cancel", key=f"cancel_contract_{staff_id}"):
                st.session_state.contract_updates = None
                st.rerun()

    def create_contract(self):
        ok, msg = self.validate_cont()
        if ok:
            supabase.table("StaffRates").insert(self.cont_data).execute()
            init_staff_rate()  # refresh cache so the new rate shows immediately
            st.session_state.contract_updates = None
            st.success("✅ Successfully created a contract.")
        else:
            st.error(f"❌ {msg}")

    def validate_cont(self):
        rt = self.cont_data.get('rate_type')
        if not rt:
            return False, "Please select a rate type."
        if not self.cont_data.get('amount') or self.cont_data['amount'] <= 0:
            return False, "Rate amount must be greater than R 0.00."
        if rt in ('Per Job', 'Contract') and not self.cont_data.get('description'):
            label = "job name" if rt == 'Per Job' else "contract link"
            return False, f"Please provide a {label} for this {rt} rate."
        return True, ""
    
    def get_user_rate(self):
        s_rate = []
        for r in st.session_state.init_staffrate:
            if r.get('staff_id') == self.staff.get('user_id'):
                s_rate.append(r)
        return s_rate

    def _attendance_for_rate(self, rate_id, unpaid_only=True):
        """Attendance rows this staff member logged against a specific rate.

        For salary we only count UNPAID days: once a payment has been made the
        worked days are marked 'Paid' and stop contributing to the summary /
        next salary (they remain visible under the Days button as history).
        """
        rows = [
            a for a in st.session_state.get('init_att_register', [])
            if a.get('staff_id') == self.staff.get('user_id')
            and a.get('rate_id') == rate_id
        ]
        if unpaid_only:
            rows = [a for a in rows if str(a.get('status', '')).strip().lower() != 'paid']
        return rows

    def calc_rate_earnings(self, rate):
        """
        Return (days, hours, salary) earned under a single rate row, following
        the rules for each rate type:
          Daily    -> pro-rated by hours worked.
                      Full day = 8 hrs = full daily rate.
                      Half day = 4 hrs = half daily rate.
                      Any other hour count -> (hours / 8) * daily_rate.
          Hourly   -> amount * total hours captured
          Monthly  -> fixed amount (paid once attendance exists)
          Per Job  -> fixed amount for that job
          Contract -> fixed amount for that contract
        """
        STANDARD_HOURS = 8.0   # hours in a full working day

        att   = self._attendance_for_rate(rate.get('rate_id'))
        days  = len(att)
        hours = sum(float(a.get('hours_worked', 0) or 0) for a in att)
        try:
            amount = float(rate.get('amount', 0) or 0)
        except (TypeError, ValueError):
            amount = 0.0

        rtype = str(rate.get('rate_type', '')).strip().lower()
        if rtype == 'daily':
            # Each day is worth (hours_worked / 8) * daily_rate so short days
            # and half days are automatically pro-rated.
            salary = sum(
                (float(a.get('hours_worked', STANDARD_HOURS) or STANDARD_HOURS) / STANDARD_HOURS) * amount
                for a in att
            )
        elif rtype == 'hourly':
            salary = amount * hours
        elif rtype in ('monthly', 'weekly', 'per job', 'contract'):
            # Fixed rates: considered earned once there is at least one
            # attendance record logged against them.
            salary = amount if days > 0 else 0.0
        else:
            salary = 0.0

        return days, hours, salary

    def get_active_rates(self):
        """Only Active rates count toward staff salary. Non-active rates are
        kept for history but are never used to pay a staff member."""
        return [r for r in self.get_user_rate()
                if str(r.get('status', '')).strip().lower() == 'active']

    def salary_breakdown(self):
        """
        Per-rate dicts + grand totals for this staff member.
        Salary is computed ONLY from Active rates; inactive contracts are
        excluded from pay (they remain visible in the agreements history).
        """
        rows, total_days, total_salary = [], 0, 0.0
        for r in self.get_active_rates():
            days, hours, salary = self.calc_rate_earnings(r)
            rows.append({
                'rate_type':   r.get('rate_type'),
                'description': r.get('description'),
                'amount':      r.get('amount'),
                'status':      r.get('status'),
                'days':        days,
                'hours':       hours,
                'salary':      salary,
            })
            total_days   += days
            total_salary += salary
        return rows, total_days, total_salary

    def print_rate(self):
        if self.get_user_rate():
            st.subheader("Agreement Details".upper())
            rate_df = pd.DataFrame(self.get_user_rate())
            drop_cols = [c for c in ['rate_id', 'staff_id'] if c in rate_df.columns]
            rate_df = rate_df.drop(columns=drop_cols)
            if 'description' not in rate_df.columns:
                rate_df['description'] = None
            rate_df["amount"] = rate_df["amount"].apply(fmt_currency)
            # Order columns for readability
            ordered = [c for c in ['rate_type', 'description', 'amount', 'status'] if c in rate_df.columns]
            rate_df = rate_df[ordered]
            st.dataframe(
                rate_df,
                hide_index=True,
                column_config={
                    'rate_type':   st.column_config.TextColumn('Rate Type'),
                    'description': st.column_config.TextColumn('Job / Contract'),
                    'amount':      st.column_config.TextColumn('Rate Amount'),
                    'status':      st.column_config.TextColumn('Status'),
                },
                width='content'
            )
        else:
            st.write('There is no contract')

    STATUS_OPTIONS = ['Active', 'Completed', 'Paused', 'Suspended', 'Closed']

    def update_rate_status(self, rate_id, new_status):
        """Persist a status change for a single rate row, then refresh cache."""
        supabase.table("StaffRates").update({"status": new_status}).eq("rate_id", rate_id).execute()
        init_staff_rate()

    def review_agreements_gui(self):
        """
        Reviewable agreements panel: shows every rate (active + historic) and
        lets the user change each one's status. Only 'Active' rates are used to
        pay the staff member; others are kept for historic reference only.
        """
        rates = self.get_user_rate()
        if not rates:
            st.info("This staff member has no agreements yet. Use 'Add Contract' to create one.")
            return

        staff_id = self.staff.get('user_id')

        for r in rates:
            rate_id = r.get('rate_id')
            rtype   = r.get('rate_type') or '—'
            desc    = r.get('description')
            amount  = r.get('amount')
            current = r.get('status') or 'Active'
            is_active = str(current).strip().lower() == 'active'

            with st.container(border=True):
                # Header line: rate type + job/contract identifier
                title = rtype
                if desc and rtype in ('Per Job', 'Contract'):
                    title = f"{rtype} — {desc}"
                badge_color = "#16a34a" if is_active else "#9ca3af"
                st.markdown(
                    f"**{title}**  "
                    f"<span style='background:{badge_color}; color:white; padding:1px 8px; "
                    f"border-radius:10px; font-size:0.72rem;'>{current}</span>",
                    unsafe_allow_html=True,
                )
                try:
                    st.caption(f"Rate: R {float(amount or 0):.2f}")
                except (TypeError, ValueError):
                    st.caption(f"Rate: {amount}")

                # If it's a Contract with a URL, make it clickable
                if rtype == 'Contract' and desc and str(desc).lower().startswith(('http://', 'https://')):
                    st.markdown(f"🔗 [Open contract link]({desc})")

                # Status editor
                edit_col, save_col = st.columns([2, 1])
                with edit_col:
                    options = self.STATUS_OPTIONS
                    idx = options.index(current) if current in options else 0
                    chosen = st.selectbox(
                        "Status", options=options, index=idx,
                        key=f"agr_status_{staff_id}_{rate_id}",
                        label_visibility="collapsed",
                    )
                with save_col:
                    if st.button("💾 Update", key=f"agr_save_{staff_id}_{rate_id}", use_container_width=True):
                        if chosen != current:
                            try:
                                self.update_rate_status(rate_id, chosen)
                                st.success(f"Status changed to {chosen}.")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Could not update status: {e}")
                        else:
                            st.info("Status unchanged.")

                if not is_active:
                    st.caption("ℹ️ Not Active — kept for history, not used for salary.")

class StaffAttendence:
    def __init__(self, staff):
        self.staff = staff
        self.st_rate = self.get_rate()
        self.rate_data = {'staff_id': self.staff.get('user_id'), }
    
    def set_gui(self):
        st.write(f"**Attendentce Register for {self.staff.get('full_names')}**")
        staff_id = self.staff.get('user_id')

        if not self.st_rate:
            st.warning(
                f"⚠️ No contract/rate found for **{self.staff.get('full_names')}**. "
                "Please add a contract on the Staff Summary tab before capturing attendance."
            )
            # Mark as invalid so capture_att() knows to skip this staff member
            self.rate_data['_no_rate'] = True
            return

        # Build a display label → rate record mapping so the selected label
        # resolves to the correct rate_id. For Per Job / Contract we include the
        # description so a staff member with several concurrent jobs/contracts
        # can pick exactly the right one.
        def _rate_label(r):
            base = f"{r.get('rate_type')} - R {r.get('amount')}"
            desc = r.get('description')
            if desc and r.get('rate_type') in ('Per Job', 'Contract'):
                return f"{r.get('rate_type')} ({desc}) - R {r.get('amount')}"
            return base

        # Only offer Active rates for capturing new attendance.
        active_rates = [r for r in self.st_rate if str(r.get('status', '')).lower() == 'active'] or self.st_rate
        rate_labels = [_rate_label(r) for r in active_rates]
        rate_map    = {_rate_label(r): r for r in active_rates}

        rate_choice = st.radio(label='Select Rate / Job', options=rate_labels, key=f"rate_choice_{staff_id}")

        selected_rate = rate_map.get(rate_choice, active_rates[0])
        rtype_sel = str(selected_rate.get('rate_type', '')).strip().lower()

        # ── Date ─────────────────────────────────────────────────────────────
        st.date_input("Captured Date", datetime.today(), format="DD-MM-YYYY", key=f"capt_date_{staff_id}")

        # ── Half-day checkbox ─────────────────────────────────────────────────
        half_day = st.checkbox(
            "Half Day",
            key=f"half_day_{staff_id}",
            help="Tick if the worker did a half day (4 hours, half daily rate).",
        )

        # ── Time-in / Time-out (only shown for Daily rates) ───────────────────
        STANDARD_HOURS = 8      # full working day hours (after 1 hr lunch)
        LUNCH_BREAK    = 1      # hours deducted for lunch
        WORK_START     = time(8,  0)
        WORK_END       = time(17, 0)

        if rtype_sel == 'daily':
            if half_day:
                # Half-day: fixed 4 hours, no time pickers needed
                hours_worked = 4.0
                st.info("Half day selected — 4 hours will be captured.")
            else:
                ti_col, to_col, hw_col = st.columns(3)
                with ti_col:
                    time_in  = st.time_input("Time In",  value=WORK_START, key=f"time_in_{staff_id}",  step=300)
                with to_col:
                    time_out = st.time_input("Time Out", value=WORK_END,   key=f"time_out_{staff_id}", step=300)
                with hw_col:
                    # Auto-calculate: (time_out - time_in) minus 1 hr lunch, min 0
                    dt_in  = datetime.combine(datetime.today(), time_in)
                    dt_out = datetime.combine(datetime.today(), time_out)
                    raw_hours = max((dt_out - dt_in).total_seconds() / 3600.0, 0.0)
                    hours_worked = max(raw_hours - LUNCH_BREAK, 0.0)
                    # Clamp to reasonable working day (not more than 12 hrs net)
                    hours_worked = min(hours_worked, 12.0)
                    st.metric("Total Hours", f"{hours_worked:.1f} hrs")
        else:
            # Hourly / fixed rates: keep the original number input
            if half_day:
                hours_worked = 4.0
                st.info("Half day selected — 4 hours will be captured.")
            else:
                hours_worked = float(
                    st.number_input("Total Hours", min_value=0.5, value=8.0, step=0.5,
                                    format="%0.1f", key=f"tot_hours_{staff_id}")
                )

        st.selectbox(label='Status', options=['Paid', 'Unpaid'], index=1, key=f'status_choice_{staff_id}')

        self.rate_data['att_date']     = st.session_state.get(f"capt_date_{staff_id}").isoformat()
        self.rate_data['status']       = st.session_state.get(f'status_choice_{staff_id}')
        # DB column is integer — round to nearest whole hour before saving.
        self.rate_data['hours_worked'] = int(round(hours_worked))
        self.rate_data['rate_id']      = selected_rate.get('rate_id')
        self.rate_data.pop('_no_rate', None)  # clear any previous no-rate flag

    def get_rate(self):
        s_rate = []
        for r in st.session_state.init_staffrate:
            if r.get('staff_id') == self.staff.get('user_id'):
                s_rate.append(r)
        return s_rate
    
    def capture_att(self):
        if self.rate_data.get('_no_rate'):
            raise ValueError(f"No contract rate found for {self.staff.get('full_names')} — skipped.")
        payload = {k: v for k, v in self.rate_data.items() if k != '_no_rate'}
        supabase.table('StaffAttendance').insert(payload).execute()
        init_att_reg()  # refresh cache immediately so the new day is visible

    def get_unpaid_days(self):
        """Attendance rows for this staff member not yet marked as Paid."""
        return [a for a in self.get_days()
                if str(a.get('status', '')).strip().lower() != 'paid']

    def mark_all_paid(self):
        """Mark every currently-unpaid attendance row for this staff member as
        Paid. Called after a payment so those days become historic and stop
        counting toward the summary / next salary. Returns the count updated."""
        unpaid = self.get_unpaid_days()
        if not unpaid:
            return 0
        supabase.table('StaffAttendance').update({'status': 'Paid'})\
            .eq('staff_id', self.staff.get('user_id'))\
            .neq('status', 'Paid')\
            .execute()
        init_att_reg()
        return len(unpaid)

    def _day_cost(self, att_row, rate_lookup: dict) -> float:
        """Return the monetary value of a single attendance row.

        rate_lookup: dict  rate_id -> rate record (built once by the caller).
        Rules mirror Contract.calc_rate_earnings:
          Daily   -> (hours_worked / 8) * daily_rate  (pro-rated; half day = 0.5)
          Hourly  -> rate_amount × hours_worked
          Monthly / Weekly / Per Job / Contract -> full rate_amount
            (the first attendance row of a fixed rate 'uses up' the whole
             amount; subsequent rows of the same fixed rate cost 0 so the
             amount is not double-counted when allocating partial payments.)
        """
        STANDARD_HOURS = 8.0
        rate  = rate_lookup.get(att_row.get('rate_id'), {})
        rtype = str(rate.get('rate_type', '')).strip().lower()
        try:
            amount = float(rate.get('amount', 0) or 0)
        except (TypeError, ValueError):
            amount = 0.0
        try:
            hours = float(att_row.get('hours_worked', STANDARD_HOURS) or STANDARD_HOURS)
        except (TypeError, ValueError):
            hours = STANDARD_HOURS

        if rtype == 'daily':
            return (hours / STANDARD_HOURS) * amount
        elif rtype == 'hourly':
            return amount * hours
        else:
            # Fixed rate (monthly, weekly, per job, contract): full amount
            return amount

    def mark_days_paid_up_to(self, amount: float) -> tuple:
        """Pay unpaid attendance days oldest-first up to *amount*.

        Each day is fully marked Paid only when the running total of its cost
        can still be covered by the remaining budget.  Days that cannot be
        covered are left Unpaid so they continue to appear in the next salary.

        Returns (days_marked, amount_used, amount_remaining).
        """
        unpaid = self.get_unpaid_days()
        if not unpaid or amount <= 0:
            return 0, 0.0, float(amount)

        # Sort oldest first so earliest worked days are settled first.
        unpaid_sorted = sorted(unpaid, key=lambda a: str(a.get('att_date', '')))

        # Build a rate lookup for fast access.
        staff_id = self.staff.get('user_id')
        rate_lookup = {
            r.get('rate_id'): r
            for r in st.session_state.get('init_staffrate', [])
            if r.get('staff_id') == staff_id
        }

        # For fixed-rate types (monthly, etc.) we only charge the full amount
        # once — track which rate_ids have already been counted.
        fixed_rate_types = {'monthly', 'weekly', 'per job', 'contract'}
        charged_fixed = set()

        remaining = float(amount)
        days_marked = 0
        amount_used = 0.0

        for att in unpaid_sorted:
            rate = rate_lookup.get(att.get('rate_id'), {})
            rtype = str(rate.get('rate_type', '')).strip().lower()
            rate_id = att.get('rate_id')

            if rtype in fixed_rate_types:
                if rate_id in charged_fixed:
                    # Already charged the fixed amount; this extra row costs 0.
                    cost = 0.0
                else:
                    cost = self._day_cost(att, rate_lookup)
                    charged_fixed.add(rate_id)
            else:
                cost = self._day_cost(att, rate_lookup)

            if cost > remaining + 0.001:   # +0.001 for floating-point tolerance
                # Cannot afford this day — stop here; leave it and all later
                # days unpaid so they roll forward.
                break

            # Mark this single row as Paid.
            att_id = att.get('att_id')
            supabase.table('StaffAttendance').update({'status': 'Paid'})\
                .eq('att_id', att_id).execute()
            remaining   -= cost
            amount_used += cost
            days_marked += 1

        if days_marked > 0:
            init_att_reg()

        return days_marked, round(amount_used, 2), round(remaining, 2)

    def get_days(self):
        att_list = []
        for att in st.session_state.init_att_register:
            if att.get('staff_id') == self.staff.get('user_id'):
                att_list.append(att)
        
        return att_list

    def delete_att_row(self, att_id):
        """Permanently delete a single attendance record by its att_id."""
        supabase.table('StaffAttendance').delete().eq('att_id', att_id).execute()
        init_att_reg()

    def update_att_row(self, att_id, att_date, hours_worked, status, rate_id):
        """Update an existing attendance record and refresh the cache."""
        supabase.table('StaffAttendance').update({
            'att_date':     att_date,
            'hours_worked': hours_worked,
            'status':       status,
            'rate_id':      rate_id,
        }).eq('att_id', att_id).execute()
        init_att_reg()

    def print_att(self):
        all_days = self.get_days()
        staff_id = self.staff.get('user_id')

        # Build rate_id -> label map for display, and a list of rate records
        # the edit form uses to let the user change the rate/job.
        rate_lookup  = {}   # rate_id -> display label
        rate_records = []   # all rate rows for this staff member
        for r in st.session_state.get('init_staffrate', []):
            if r.get('staff_id') == staff_id:
                lbl = r.get('rate_type') or '—'
                if r.get('description') and r.get('rate_type') in ('Per Job', 'Contract'):
                    lbl = f"{r.get('rate_type')}: {r.get('description')}"
                rate_lookup[r.get('rate_id')] = lbl
                rate_records.append(r)

        st.subheader('Days worked'.upper())

        # ── Status filter (default: Unpaid) ───────────────────────────────
        filter_key = f"att_filter_{staff_id}"
        if filter_key not in st.session_state:
            st.session_state[filter_key] = 'Unpaid'

        filter_col, _ = st.columns([2, 4])
        with filter_col:
            status_filter = st.selectbox(
                "Filter by status",
                options=['Unpaid', 'Paid', 'All'],
                key=filter_key,
                label_visibility="collapsed",
            )

        # Apply filter
        if status_filter == 'All':
            att_list = all_days
        else:
            att_list = [a for a in all_days
                        if str(a.get('status', '')).strip().lower() == status_filter.lower()]

        # Count metric
        count = len(att_list)
        label_map = {'Unpaid': 'Unpaid days', 'Paid': 'Paid days', 'All': 'Total days'}
        st.caption(f"**{count}** {label_map.get(status_filter, 'days')} shown")

        if not att_list:
            st.info(f"No {status_filter.lower()} days found." if status_filter != 'All' else "No days worked recorded yet.")
            return

        # ── Column headers ────────────────────────────────────────────────
        hc1, hc2, hc3, hc4, hc5, hc6 = st.columns([2, 3, 1.5, 1.5, 1, 1])
        hc1.markdown("**Date Attended**")
        hc2.markdown("**Rate / Job**")
        hc3.markdown("**Total Hours**")
        hc4.markdown("**Status**")
        hc5.markdown("**Edit**")
        hc6.markdown("**Delete**")
        st.divider()

        for row in att_list:
            att_id   = row.get('att_id')
            edit_key = f"att_edit_{att_id}"
            del_key  = f"att_del_{att_id}"

            # ── Delete confirmation ───────────────────────────────────────
            if st.session_state.get(del_key):
                with st.container(border=True):
                    st.warning(
                        f"Delete the record for **{row.get('att_date')}** "
                        f"({rate_lookup.get(row.get('rate_id'), '—')}, "
                        f"{row.get('hours_worked')} hrs, {row.get('status')})?"
                    )
                    dc1, dc2, _ = st.columns([1, 1, 4])
                    with dc1:
                        if st.button("✅ Yes, Delete", key=f"att_del_confirm_{att_id}", type="primary", use_container_width=True):
                            st.session_state.pop(del_key, None)
                            self.delete_att_row(att_id)
                            st.rerun()
                    with dc2:
                        if st.button("✖ Cancel", key=f"att_del_cancel_{att_id}", use_container_width=True):
                            st.session_state.pop(del_key, None)
                            st.rerun()
                continue  # skip the normal row while delete confirmation is open

            # ── Edit form ─────────────────────────────────────────────────
            if st.session_state.get(edit_key):
                with st.container(border=True):
                    st.markdown(f"**Editing record — {row.get('att_date')}**")

                    ec1, ec2, ec3, ec4 = st.columns(4)
                    with ec1:
                        try:
                            default_date = datetime.strptime(str(row.get('att_date', '')), "%Y-%m-%d").date()
                        except Exception:
                            default_date = datetime.today().date()
                        new_date = st.date_input(
                            "Date", value=default_date, format="DD-MM-YYYY",
                            key=f"att_edit_date_{att_id}"
                        )
                    with ec2:
                        if rate_records:
                            rate_labels = [rate_lookup.get(r.get('rate_id'), '—') for r in rate_records]
                            rate_id_map = {rate_lookup.get(r.get('rate_id'), '—'): r.get('rate_id') for r in rate_records}
                            current_label = rate_lookup.get(row.get('rate_id'), rate_labels[0])
                            default_idx = rate_labels.index(current_label) if current_label in rate_labels else 0
                            new_rate_label = st.selectbox(
                                "Rate / Job", options=rate_labels, index=default_idx,
                                key=f"att_edit_rate_{att_id}"
                            )
                            new_rate_id = rate_id_map.get(new_rate_label)
                        else:
                            st.info("No rates available.")
                            new_rate_id = row.get('rate_id')
                    with ec3:
                        new_hours = st.number_input(
                            "Total Hours", min_value=1, max_value=24,
                            value=int(row.get('hours_worked', 8) or 8),
                            key=f"att_edit_hours_{att_id}"
                        )
                    with ec4:
                        current_status = str(row.get('status', 'Unpaid'))
                        status_options = ['Paid', 'Unpaid']
                        status_idx = status_options.index(current_status) if current_status in status_options else 1
                        new_status = st.selectbox(
                            "Status", options=status_options, index=status_idx,
                            key=f"att_edit_status_{att_id}"
                        )

                    sv1, sv2, _ = st.columns([1, 1, 4])
                    with sv1:
                        if st.button("💾 Save", key=f"att_edit_save_{att_id}", type="primary", use_container_width=True):
                            self.update_att_row(
                                att_id       = att_id,
                                att_date     = new_date.isoformat(),
                                hours_worked = new_hours,
                                status       = new_status,
                                rate_id      = new_rate_id,
                            )
                            st.session_state.pop(edit_key, None)
                            st.rerun()
                    with sv2:
                        if st.button("✖ Cancel", key=f"att_edit_cancel_{att_id}", use_container_width=True):
                            st.session_state.pop(edit_key, None)
                            st.rerun()
                continue  # skip the normal row while the edit form is open

            # ── Normal read-only row ──────────────────────────────────────
            c1, c2, c3, c4, c5, c6 = st.columns([2, 3, 1.5, 1.5, 1, 1])
            c1.write(row.get('att_date', '—'))
            c2.write(rate_lookup.get(row.get('rate_id'), '—'))
            c3.write(row.get('hours_worked', '—'))
            status_val   = str(row.get('status', '—'))
            status_color = "green" if status_val.lower() == "paid" else "orange"
            c4.markdown(f"<span style='color:{status_color}; font-weight:600;'>{status_val}</span>", unsafe_allow_html=True)
            if c5.button("✏️", key=f"att_edit_btn_{att_id}", use_container_width=True, help="Edit this day"):
                st.session_state[edit_key] = True
                st.rerun()
            if c6.button("🗑️", key=f"att_del_btn_{att_id}", use_container_width=True, help="Delete this day"):
                st.session_state[del_key] = True
                st.rerun()

    def get_tot_days(self):
        return len(self.get_days())





# ─────────────────────────────────────────────────────────────────────────────
# Staff loans / advances
# ─────────────────────────────────────────────────────────────────────────────
class Loans:
    """Manage advances/loans given to a staff member.

    Status is derived from amounts:
      paid == 0            -> unsettled
      0 < paid < loan      -> partially settled
      paid >= loan         -> settled
    """

    STATUS_UNSETTLED = "unsettled"
    STATUS_PARTIAL   = "partially settled"
    STATUS_SETTLED   = "settled"

    def __init__(self, staff):
        self.staff = staff

    # ── Reads ────────────────────────────────────────────────────────────
    def get_loans(self):
        """All loan rows for this staff member (most recent first)."""
        loans = [
            l for l in st.session_state.get('init_loans', [])
            if l.get('staff_id') == self.staff.get('user_id')
        ]
        return sorted(loans, key=lambda l: str(l.get('loan_date', '')), reverse=True)

    def get_total_outstanding(self):
        """Sum of outstanding amounts across all not-fully-settled loans."""
        total = 0.0
        for l in self.get_loans():
            try:
                total += float(l.get('out_amount', 0) or 0)
            except (TypeError, ValueError):
                pass
        return total

    def has_unsettled(self):
        return self.get_total_outstanding() > 0

    # ── Helpers ──────────────────────────────────────────────────────────
    @staticmethod
    def _derive_status(loan_amount, paid_amount):
        loan = float(loan_amount or 0)
        paid = float(paid_amount or 0)
        if paid <= 0:
            return Loans.STATUS_UNSETTLED
        if paid >= loan:
            return Loans.STATUS_SETTLED
        return Loans.STATUS_PARTIAL

    # ── Writes ───────────────────────────────────────────────────────────
    def create_loan(self, loan_date, loan_amount, comments=None):
        loan_amount = float(loan_amount or 0)
        payload = {
            "staff_id":    self.staff.get('user_id'),
            "loan_date":   loan_date.isoformat() if hasattr(loan_date, 'isoformat') else loan_date,
            "loan_amount": loan_amount,
            "paid_amount": 0,
            "out_amount":  loan_amount,
            "status":      self._derive_status(loan_amount, 0),
            "comments":    (comments or "").strip() or None,
        }
        supabase.table("StaffLoans").insert(payload).execute()
        init_loans()

    def record_payment(self, loan_id, payment):
        """Add a repayment to an existing loan and recompute status/outstanding."""
        loan = next((l for l in self.get_loans() if l.get('loan_id') == loan_id), None)
        if not loan:
            raise ValueError("Loan not found.")
        loan_amount = float(loan.get('loan_amount', 0) or 0)
        new_paid    = float(loan.get('paid_amount', 0) or 0) + float(payment or 0)
        new_paid    = min(new_paid, loan_amount)          # never overpay
        out_amount  = max(loan_amount - new_paid, 0.0)
        supabase.table("StaffLoans").update({
            "paid_amount": new_paid,
            "out_amount":  out_amount,
            "status":      self._derive_status(loan_amount, new_paid),
        }).eq("loan_id", loan_id).execute()
        init_loans()

    def edit_loan_amount(self, loan_id, new_loan_amount):
        """Change the borrowed amount; keep paid as-is and recompute the rest."""
        loan = next((l for l in self.get_loans() if l.get('loan_id') == loan_id), None)
        if not loan:
            raise ValueError("Loan not found.")
        new_loan_amount = float(new_loan_amount or 0)
        paid       = min(float(loan.get('paid_amount', 0) or 0), new_loan_amount)
        out_amount = max(new_loan_amount - paid, 0.0)
        supabase.table("StaffLoans").update({
            "loan_amount": new_loan_amount,
            "paid_amount": paid,
            "out_amount":  out_amount,
            "status":      self._derive_status(new_loan_amount, paid),
        }).eq("loan_id", loan_id).execute()
        init_loans()

    def delete_loan(self, loan_id):
        supabase.table("StaffLoans").delete().eq("loan_id", loan_id).execute()
        init_loans()


# ─────────────────────────────────────────────────────────────────────────────
# Staff payments / payslips
# ─────────────────────────────────────────────────────────────────────────────
class StaffPayment:
    """Record and review payments made to a staff member.

    A payment stores the full money breakdown so a payslip can be
    reconstructed later:
        net_amount = gross_amount - loan_deduction - other_deduction
    Recording a payment also pushes the loan_deduction through
    Loans.record_payment() so the loan balance stays in sync.
    """

    def __init__(self, staff):
        self.staff = staff
        self.loans = Loans(staff=staff)

    # ── Reads ────────────────────────────────────────────────────────────
    def get_payments(self):
        """All payment rows for this staff member (most recent first)."""
        pays = [
            p for p in st.session_state.get('init_payments', [])
            if p.get('staff_id') == self.staff.get('user_id')
        ]
        return sorted(pays, key=lambda p: str(p.get('pay_date', '')), reverse=True)

    def get_total_paid(self):
        total = 0.0
        for p in self.get_payments():
            try:
                total += float(p.get('net_amount', 0) or 0)
            except (TypeError, ValueError):
                pass
        return total

    # ── Writes ───────────────────────────────────────────────────────────
    def create_payment(self, pay_date, gross_amount, loan_deduction=0.0,
                        other_deduction=0.0, method="Cash", status="Paid",
                        period_start=None, period_end=None, notes=None):
        """Insert a payment and settle the loan portion.

        Returns the inserted payment row (dict) so the caller can, e.g., pass
        it to a payslip generator.
        """
        gross = float(gross_amount or 0)
        loan  = max(float(loan_deduction or 0), 0.0)
        other = max(float(other_deduction or 0), 0.0)

        # Never let loan repayment exceed what is actually owed.
        outstanding = self.loans.get_total_outstanding()
        loan = min(loan, outstanding)

        net = gross - loan - other

        def _iso(d):
            return d.isoformat() if hasattr(d, 'isoformat') else (d or None)

        payload = {
            "staff_id":        self.staff.get('user_id'),
            "pay_date":        _iso(pay_date),
            "period_start":    _iso(period_start),
            "period_end":      _iso(period_end),
            "gross_amount":    gross,
            "loan_deduction":  loan,
            "other_deduction": other,
            "net_amount":      net,
            "method":          method,
            "status":          status,
            "pay_doc":         "",
            "pay_pdf":         "",
            "notes":           (notes or "").strip() or None,
        }

        result = supabase.table("StaffPayment").insert(payload).execute()

        # Apply the loan repayment portion across outstanding loans (oldest first).
        if loan > 0:
            self._apply_loan_repayment(loan)

        # Mark attendance days as Paid, oldest first, up to the gross amount
        # captured.  Days beyond what the payment covers stay Unpaid and roll
        # forward to the next salary computation.
        try:
            StaffAttendence(staff=self.staff).mark_days_paid_up_to(gross)
        except Exception as e:
            print(f"[create_payment] mark_days_paid_up_to failed: {e}")

        init_payments()
        return (result.data or [payload])[0]

    def _apply_loan_repayment(self, amount):
        """Distribute a repayment across the staff member's outstanding loans,
        oldest first, using the existing Loans.record_payment logic."""
        remaining = float(amount or 0)
        # Oldest first so the longest-standing debt is cleared first.
        loans_oldest = sorted(
            [l for l in self.loans.get_loans() if float(l.get('out_amount', 0) or 0) > 0],
            key=lambda l: str(l.get('loan_date', '')),
        )
        for loan in loans_oldest:
            if remaining <= 0:
                break
            owed = float(loan.get('out_amount', 0) or 0)
            pay  = min(owed, remaining)
            self.loans.record_payment(loan.get('loan_id'), pay)
            remaining -= pay
