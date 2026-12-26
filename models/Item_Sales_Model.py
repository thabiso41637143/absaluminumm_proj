import models.Model as _M
import re
from models.Model import *
from models.Item_Model import (
    load_item_catalogue,
    ensure_item_catalogue_loaded,
    catalogue_group_name,
    compose_item_description,
    _num,
    ITEM_VIEW_KEY,
)

# ---------------------------------------------------------------------------
# Session-state keys
# ---------------------------------------------------------------------------
SALE_VIEW_KEY = "sale_view"          # 'create' | 'list' | 'manage'

_SALE_FORM_KEYS = (
    "sale_items_df",
    "sale_catalogue_editor",
    "sale_catalogue_editor_src",
    "sale_group_filter",
    "sale_cust_name", "sale_cust_email", "sale_cust_phone",
    "sale_cust_address", "sale_notes",
    "sale_discount_toggle", "sale_discount_type", "sale_discount_value",
    "sale_finalise", "sale_results_status", "sale_result",
    "_sale_submission",
)


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
def load_item_sales():
    """Fetch ItemSales from Supabase into session state."""
    _M.get_item_sales()


def load_item_sale_lines(sale_id):
    """Fetch the line items for one sale."""
    try:
        return (
            supabase.table("ItemSaleLines")
            .select("*")
            .eq("sale_id", sale_id)
            .execute().data or []
        )
    except Exception as ex:
        print(f"[load_item_sale_lines] error: {ex}")
        return []


def ensure_sales_loaded():
    if "item_sales" not in st.session_state:
        load_item_sales()
    ensure_item_catalogue_loaded()


def get_next_sale_number():
    """Call the Postgres function that atomically generates the next SAL-YYYY-NNN."""
    try:
        result = supabase.rpc("generate_sale_number").execute()
        return result.data
    except Exception as ex:
        print(f"[get_next_sale_number] error: {ex}")
        return None


def _clear_sale_form():
    for k in _SALE_FORM_KEYS:
        st.session_state.pop(k, None)


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
class ItemSalesUI:
    """Sales page — create and manage individual product sales."""

    # ── Status badge colours ─────────────────────────────────────────────
    _STATUS_COLOURS = {
        "unpaid":        ("#fee2e2", "#b91c1c"),
        "partially paid":("#fef9c3", "#854d0e"),
        "pending":       ("#eff6ff", "#1d4ed8"),
        "paid":          ("#dcfce7", "#166534"),
        "cancelled":     ("#f3f4f6", "#6b7280"),
    }

    def __init__(self):
        ensure_sales_loaded()

    # ── Dispatcher ──────────────────────────────────────────────────────
    def set_sales_UI(self):
        hdr_col, refresh_col = st.columns([5, 1])
        with hdr_col:
            st.title("🛒 Item Sales")
        with refresh_col:
            st.write("")
            if st.button("🔄 Refresh", use_container_width=True, key="sales_refresh"):
                load_item_sales()
                load_item_catalogue()
                st.rerun()

        view = st.session_state.get(SALE_VIEW_KEY, "list")
        nav = {
            "📋 Sales List":   "list",
            "➕ New Sale":     "create",
            "⚙️ Manage Sales": "manage",
        }
        cols = st.columns(len(nav))
        for col, (label, target) in zip(cols, nav.items()):
            with col:
                btn_type = "primary" if view == target else "secondary"
                if st.button(label, key=f"sales_nav_{target}", type=btn_type,
                             use_container_width=True):
                    if target != view:
                        _clear_sale_form()
                    st.session_state[SALE_VIEW_KEY] = target
                    st.rerun()

        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.5rem 0 1rem 0;'>",
                    unsafe_allow_html=True)

        if view == "create":
            self._create_sale()
        elif view == "manage":
            self._manage_sales()
        else:
            self._list_sales()

    # ════════════════════════════════════════════════════════════════════
    # LIST VIEW
    # ════════════════════════════════════════════════════════════════════
    def _list_sales(self):
        sales = st.session_state.get("item_sales", []) or []

        # ── Metrics ─────────────────────────────────────────────────────
        total_val   = sum(_num(s.get("total_amount"), 0) for s in sales)
        total_paid  = sum(_num(s.get("paid_amount"),  0) for s in sales)
        total_out   = sum(_num(s.get("out_amount"),   0) for s in sales)
        m1, m2, m3, m4 = st.columns(4)
        with m1: st.metric("Total Sales",       len(sales))
        with m2: st.metric("💰 Total Value",    f"R {total_val:,.2f}")
        with m3: st.metric("✅ Collected",       f"R {total_paid:,.2f}")
        with m4: st.metric("⚠️ Outstanding",    f"R {total_out:,.2f}")

        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.5rem 0 1rem 0;'>",
                    unsafe_allow_html=True)

        # ── Status filter ────────────────────────────────────────────────
        statuses = ["All", "Unpaid", "Partially Paid", "Pending", "Paid", "Cancelled"]
        current  = st.session_state.get("sales_list_filter", "All")
        f_cols   = st.columns(len(statuses))
        for fc, opt in zip(f_cols, statuses):
            with fc:
                t = "primary" if current == opt else "secondary"
                if st.button(opt, key=f"sl_filter_{opt}", type=t, use_container_width=True):
                    st.session_state.sales_list_filter = opt
                    st.rerun()

        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.5rem 0 1rem 0;'>",
                    unsafe_allow_html=True)

        filtered = [s for s in sales
                    if current == "All" or
                    s.get("status", "").lower() == current.lower()]

        if not filtered:
            st.info("No sales found.")
            return

        rows = []
        for s in filtered:
            rows.append({
                "Sale #":      s.get("sale_numb") or "—",
                "Date":        str(s.get("sale_date") or "—"),
                "Customer":    s.get("customer_name") or "—",
                "Total":       _num(s.get("total_amount"), 0.0),
                "Paid":        _num(s.get("paid_amount"),  0.0),
                "Outstanding": _num(s.get("out_amount"),   0.0),
                "Status":      s.get("status") or "—",
                "PDF":         s.get("sale_pdf") or "",
            })

        df = pd.DataFrame(rows)
        st.dataframe(
            df,
            hide_index=True,
            width="stretch",
            column_config={
                "Sale #":      st.column_config.TextColumn("Sale #"),
                "Date":        st.column_config.TextColumn("Date"),
                "Customer":    st.column_config.TextColumn("Customer"),
                "Total":       st.column_config.NumberColumn("Total (R)",       format="R %.2f"),
                "Paid":        st.column_config.NumberColumn("Paid (R)",        format="R %.2f"),
                "Outstanding": st.column_config.NumberColumn("Outstanding (R)", format="R %.2f"),
                "Status":      st.column_config.TextColumn("Status"),
                "PDF":         st.column_config.LinkColumn("PDF", display_text="📄 View"),
            },
        )

    # ════════════════════════════════════════════════════════════════════
    # CREATE SALE  — 4-step flow
    # ════════════════════════════════════════════════════════════════════
    def _create_sale(self):
        # ── Step 3: show result ──────────────────────────────────────────
        if st.session_state.get("sale_results_status"):
            self._show_sale_result()
            if st.button("✖ Close", key="sale_result_close"):
                _clear_sale_form()
                st.session_state[SALE_VIEW_KEY] = "list"
                st.rerun()
            return

        # ── Step 2: summary + finalise ───────────────────────────────────
        if st.session_state.get("sale_finalise"):
            self._sale_summary()
            ec, fc, cc = st.columns(3)
            with ec:
                if st.button("✏️ Edit", use_container_width=True, key="sale_edit_btn"):
                    st.session_state.sale_finalise = False
                    st.rerun()
            with fc:
                if st.button("✅ Confirm Sale", type="primary",
                             use_container_width=True, key="sale_confirm_btn"):
                    self._submit_sale()
            with cc:
                if st.button("✖ Cancel", use_container_width=True, key="sale_cancel_btn"):
                    _clear_sale_form()
                    st.session_state[SALE_VIEW_KEY] = "list"
                    st.rerun()
            return

        # ── Step 1a: item picker ─────────────────────────────────────────
        st.markdown("### Step 1 — Select Items")
        self._item_picker()

        st.markdown("<hr style='border:1px solid #d1d5db; margin:1rem 0;'>",
                    unsafe_allow_html=True)

        # ── Step 1b: discount ────────────────────────────────────────────
        items_df = st.session_state.get("sale_items_df", pd.DataFrame())
        sub_total = float(items_df["total_price"].sum()) if not items_df.empty else 0.0

        if sub_total > 0:
            st.markdown("### Step 2 — Discount (optional)")
            self._discount_section(sub_total)

            st.markdown("<hr style='border:1px solid #d1d5db; margin:1rem 0;'>",
                        unsafe_allow_html=True)

            # ── Step 1c: customer details ────────────────────────────────
            st.markdown("### Step 3 — Customer Details")
            self._customer_form()

            st.markdown("<hr style='border:1px solid #d1d5db; margin:1rem 0;'>",
                        unsafe_allow_html=True)

            # ── Review button ────────────────────────────────────────────
            missing = self._missing()
            if missing:
                st.info("ℹ️ To continue please provide: " +
                        ", ".join(f"**{m}**" for m in missing))

            rc, _ = st.columns([1, 3])
            with rc:
                if st.button("📋 Review Sale", type="primary",
                             use_container_width=True,
                             disabled=bool(missing),
                             key="sale_review_btn"):
                    self._snapshot()
                    st.session_state.sale_finalise = True
                    st.rerun()

    # ── Item picker ──────────────────────────────────────────────────────
    def _group_filter_key(self):
        return st.session_state.get("sale_group_filter", "All Groups")

    def _item_picker(self):
        # Ensure system index is populated — may be stale from a blocked earlier load
        from models.Item_Model import (
            ensure_item_catalogue_loaded, load_item_catalogue,
            systems_for_item, catalogue_group_name, compose_item_description,
        )
        ensure_item_catalogue_loaded()
        if not st.session_state.get("_item_systems_idx"):
            load_item_catalogue()

        catalogue = st.session_state.get("item_catalogue", []) or []
        groups    = [g["group_name"] for g in st.session_state.get("item_groups", [])]

        # Group filter
        options = ["All Groups"] + groups
        current = self._group_filter_key()
        g_cols  = st.columns(min(len(options), 5))
        for gc, opt in zip(g_cols, options):
            with gc:
                t = "primary" if current == opt else "secondary"
                if st.button(opt, key=f"sale_gf_{opt}", type=t,
                             use_container_width=True):
                    st.session_state.sale_group_filter = opt
                    st.rerun()

        # System filter
        all_sys = sorted({
            sv.get("system_name")
            for sv in (st.session_state.get("item_systems") or [])
            if sv.get("system_name")
        })
        sys_opts    = ["All Systems"] + all_sys
        current_sys = st.selectbox(
            "System",
            sys_opts,
            index=sys_opts.index(
                st.session_state.get("sale_sys_filter", "All Systems")
            ) if st.session_state.get("sale_sys_filter", "All Systems") in sys_opts else 0,
            key="sale_sys_filter_select",
        )
        st.session_state.sale_sys_filter = current_sys

        # Build picker rows — one row per item × system variant
        rows = []
        for item in catalogue:
            gname = catalogue_group_name(item.get("group_id"))
            if current != "All Groups" and gname != current:
                continue
            stock = int(_num(item.get("quantity"), 0) or 0)
            svs = systems_for_item(item.get("item_id"))
            if not svs:
                continue
            for sv in svs:
                sname = sv.get("system_name") or "—"
                if current_sys != "All Systems" and sname != current_sys:
                    continue
                rows.append({
                    "Select":      False,
                    "Code":        item.get("code") or "—",
                    "System":      sname,
                    "Description": compose_item_description(item, sv),
                    "Group":       gname,
                    "Price":       _num(sv.get("price"), 0.0),
                    "Stock":       stock,
                    "Quantity":    1,
                })

        if not rows:
            st.info("No items in the selected group / system.")
            return

        picker = pd.DataFrame(rows)
        st.session_state["sale_catalogue_editor_src"] = picker.copy()

        st.caption("Tick the items you want to sell and set their quantities.")
        st.data_editor(
            picker,
            num_rows="fixed",
            width="stretch",
            key="sale_catalogue_editor",
            column_config={
                "Select":      st.column_config.CheckboxColumn("Select", default=False),
                "Code":        st.column_config.TextColumn("Code",        disabled=True),
                "System":      st.column_config.TextColumn("System",      disabled=True),
                "Description": st.column_config.TextColumn("Description", width="large", disabled=True),
                "Group":       st.column_config.TextColumn("Group",       disabled=True),
                "Price":       st.column_config.NumberColumn("Price (R)", format="R %.2f", disabled=True),
                "Stock":       st.column_config.NumberColumn("In Stock",  disabled=True),
                "Quantity":    st.column_config.NumberColumn("Qty",       min_value=1, step=1),
            },
        )

        ac, _ = st.columns([1, 4])
        with ac:
            if st.button("➕ Add to Cart", type="primary",
                         use_container_width=True, key="sale_add_to_cart"):
                self._add_to_cart()

        # Show current cart
        cart = st.session_state.get("sale_items_df", pd.DataFrame())
        if not cart.empty:
            st.markdown("#### 🛒 Cart")
            display = cart.copy()
            display["unit_price"]  = display["unit_price"].apply(lambda x: f"R {x:,.2f}")
            display["total_price"] = display["total_price"].apply(lambda x: f"R {x:,.2f}")
            st.dataframe(
                display,
                hide_index=True,
                width="stretch",
                column_config={
                    "description": st.column_config.TextColumn("Description"),
                    "unit_price":  st.column_config.TextColumn("Unit Price"),
                    "quantity":    st.column_config.NumberColumn("Qty"),
                    "total_price": st.column_config.TextColumn("Total"),
                },
            )
            sub = float(cart["total_price"].sum())
            st.markdown(
                f"<div style='text-align:right; font-weight:600; "
                f"font-size:1rem; color:#1f2937;'>Sub-total: R {sub:,.2f}</div>",
                unsafe_allow_html=True,
            )
            clear_col, _ = st.columns([1, 5])
            with clear_col:
                if st.button("🗑️ Clear Cart", key="sale_clear_cart",
                             use_container_width=True):
                    st.session_state.pop("sale_items_df", None)
                    st.rerun()

    def _add_to_cart(self):
        src = st.session_state.get("sale_catalogue_editor_src")
        if src is None:
            st.warning("⚠️ No items loaded yet.")
            return

        state  = st.session_state.get("sale_catalogue_editor") or {}
        df     = src.copy()

        # Apply edits
        for row_idx, changes in (state.get("edited_rows") or {}).items():
            for col, val in changes.items():
                if col in df.columns:
                    df.at[int(row_idx), col] = val

        selected = df[df["Select"] == True].copy()
        if selected.empty:
            st.warning("⚠️ Tick at least one item first.")
            return

        lines = []
        warnings = []
        for _, row in selected.iterrows():
            qty   = int(_num(row.get("Quantity"), 1) or 1)
            price = _num(row.get("Price"), 0.0) or 0.0
            stock = int(_num(row.get("Stock"), 0) or 0)
            code  = row.get("Code", "")

            if price <= 0:
                warnings.append(f"**{code}** has no price — skipped.")
                continue
            if qty < 1:
                qty = 1

            # Warn on low stock but don't block (DB trigger enforces it)
            if stock > 0 and qty > stock:
                warnings.append(
                    f"**{code}**: requested {qty}, only {stock} in stock. "
                    f"The database will reject this if stock is insufficient."
                )

            lines.append({
                "item_id":     None,   # will be resolved at submit time
                "code":        code,
                "description": row.get("Description") or code,
                "unit_price":  price,
                "quantity":    qty,
                "total_price": round(price * qty, 2),
            })

        for w in warnings:
            st.warning(f"⚠️ {w}")

        if not lines:
            return

        new_rows = pd.DataFrame(lines)
        existing = st.session_state.get("sale_items_df", pd.DataFrame())
        if existing.empty:
            st.session_state.sale_items_df = new_rows
        else:
            st.session_state.sale_items_df = pd.concat(
                [existing, new_rows], ignore_index=True
            )

        st.toast(f"{len(lines)} item(s) added to cart.", icon="🛒")
        st.rerun()

    # ── Discount section ─────────────────────────────────────────────────
    def _discount_section(self, sub_total):
        use_disc = st.checkbox("Apply Discount", value=False, key="sale_discount_toggle")
        if not use_disc:
            st.session_state["sale_discount_type"]  = None
            st.session_state["sale_discount_value"] = 0.0
            return

        c1, c2 = st.columns(2)
        with c1:
            st.selectbox("Discount Type", ["rand", "percent"],
                         format_func=lambda x: "Rand (R)" if x == "rand" else "Percentage (%)",
                         key="sale_discount_type")
        with c2:
            dtype = st.session_state.get("sale_discount_type", "rand")
            max_v = sub_total if dtype == "rand" else 100.0
            label = "Discount Amount (R)" if dtype == "rand" else "Discount (%)"
            st.number_input(label, min_value=0.0, max_value=float(max_v),
                            format="%0.2f", key="sale_discount_value")

        dtype  = st.session_state.get("sale_discount_type", "rand")
        dvalue = _num(st.session_state.get("sale_discount_value"), 0.0) or 0.0
        damount = dvalue if dtype == "rand" else round(sub_total * dvalue / 100, 2)
        total   = max(sub_total - damount, 0.0)

        st.markdown(
            f"<div style='background:#f9fafb; border:1px solid #d1d5db; "
            f"border-radius:8px; padding:0.8rem 1rem; margin-top:0.5rem;'>"
            f"Sub-total: <b>R {sub_total:,.2f}</b> &nbsp;·&nbsp; "
            f"Discount: <b>R {damount:,.2f}</b> &nbsp;·&nbsp; "
            f"<span style='color:#16a34a; font-weight:700;'>Total: R {total:,.2f}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )

    # ── Customer form ────────────────────────────────────────────────────
    def _customer_form(self):
        c1, c2 = st.columns(2)
        with c1:
            st.text_input("Customer Name *",    key="sale_cust_name",
                          placeholder="Full name or company")
            st.text_input("Phone",              key="sale_cust_phone",
                          placeholder="e.g. 071 234 5678")
        with c2:
            st.text_input("Email",              key="sale_cust_email",
                          placeholder="customer@email.com")
            st.text_input("Address",            key="sale_cust_address",
                          placeholder="Street, City")
        st.text_area("Notes",                   key="sale_notes",
                     placeholder="Any special instructions or references", height=80)

    # ── Validation ───────────────────────────────────────────────────────
    def _missing(self):
        missing = []
        cart = st.session_state.get("sale_items_df", pd.DataFrame())
        if cart.empty:
            missing.append("at least one item in the cart")
        name = str(st.session_state.get("sale_cust_name") or "").strip()
        if not name:
            missing.append("Customer Name")
        return missing

    # ── Snapshot ─────────────────────────────────────────────────────────
    def _snapshot(self):
        cart      = st.session_state.get("sale_items_df", pd.DataFrame()).copy()
        sub_total = float(cart["total_price"].sum()) if not cart.empty else 0.0
        dtype     = st.session_state.get("sale_discount_type")
        dvalue    = _num(st.session_state.get("sale_discount_value"), 0.0) or 0.0
        damount   = dvalue if dtype == "rand" else round(sub_total * dvalue / 100, 2)
        total     = max(sub_total - damount, 0.0)

        st.session_state["_sale_submission"] = {
            "cart":             cart,
            "sub_total":        sub_total,
            "discount_type":    dtype,
            "discount_value":   dvalue,
            "discount_amount":  damount,
            "total_amount":     total,
            "customer_name":    str(st.session_state.get("sale_cust_name")    or "").strip(),
            "customer_email":   str(st.session_state.get("sale_cust_email")   or "").strip(),
            "customer_phone":   str(st.session_state.get("sale_cust_phone")   or "").strip(),
            "customer_address": str(st.session_state.get("sale_cust_address") or "").strip(),
            "notes":            str(st.session_state.get("sale_notes")        or "").strip(),
            "sale_date":        date.today().isoformat(),
        }

    # ── Summary ──────────────────────────────────────────────────────────
    def _sale_summary(self):
        sub = st.session_state.get("_sale_submission", {})
        st.markdown("## 🧾 Sale Summary")
        st.caption("Review before confirming.")

        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Customer**")
                st.markdown(f"- **Name:** {sub.get('customer_name') or '—'}")
                st.markdown(f"- **Phone:** {sub.get('customer_phone') or '—'}")
                st.markdown(f"- **Email:** {sub.get('customer_email') or '—'}")
                st.markdown(f"- **Address:** {sub.get('customer_address') or '—'}")
                if sub.get("notes"):
                    st.markdown(f"- **Notes:** {sub['notes']}")
            with c2:
                st.markdown("**Totals**")
                st.markdown(f"- **Sub-total:** R {sub.get('sub_total', 0):,.2f}")
                dtype   = sub.get("discount_type")
                damount = sub.get("discount_amount", 0)
                if dtype and damount:
                    label = f"R {damount:,.2f}"
                    if dtype == "percent":
                        label += f" ({sub.get('discount_value', 0):.1f}%)"
                    st.markdown(f"- **Discount:** {label}")
                st.markdown(
                    f"<div style='margin-top:0.5rem; font-size:1.1rem; "
                    f"font-weight:700; color:#1f2937;'>Total: "
                    f"R {sub.get('total_amount', 0):,.2f}</div>",
                    unsafe_allow_html=True,
                )

        st.markdown("**Items**")
        cart = sub.get("cart", pd.DataFrame())
        if not cart.empty:
            disp = cart[["description", "unit_price", "quantity", "total_price"]].copy()
            disp["unit_price"]  = disp["unit_price"].apply(lambda x: f"R {x:,.2f}")
            disp["total_price"] = disp["total_price"].apply(lambda x: f"R {x:,.2f}")
            st.dataframe(
                disp, hide_index=True, width="stretch",
                column_config={
                    "description": st.column_config.TextColumn("Description"),
                    "unit_price":  st.column_config.TextColumn("Unit Price"),
                    "quantity":    st.column_config.NumberColumn("Qty"),
                    "total_price": st.column_config.TextColumn("Total"),
                },
            )

    # ── Submit ───────────────────────────────────────────────────────────
    def _submit_sale(self):
        sub = st.session_state.get("_sale_submission", {})
        if not sub:
            st.error("❌ Submission data missing — please go back and try again.")
            return

        # 1. Generate sale number
        with st.spinner("Generating sale number…"):
            sale_numb = get_next_sale_number()
        if not sale_numb:
            st.error("❌ Could not generate a sale number. Check the database connection.")
            return

        # 2. Build ItemSales payload
        total     = float(sub.get("total_amount", 0))
        sale_payload = {
            "sale_numb":        sale_numb,
            "sale_date":        sub.get("sale_date"),
            "customer_name":    sub.get("customer_name"),
            "customer_email":   sub.get("customer_email") or None,
            "customer_phone":   sub.get("customer_phone") or None,
            "customer_address": sub.get("customer_address") or None,
            "notes":            sub.get("notes") or None,
            "sub_total":        float(sub.get("sub_total", 0)),
            "discount_type":    sub.get("discount_type") or None,
            "discount_value":   float(sub.get("discount_value", 0)),
            "discount_amount":  float(sub.get("discount_amount", 0)),
            "total_amount":     total,
            "paid_amount":      0.0,
            "out_amount":       total,
            "status":           "Unpaid",
        }

        # 3. Build ItemSaleLines payload
        # Resolve item_id from the catalogue by matching code
        catalogue_by_code = {
            i.get("code"): i.get("item_id")
            for i in (st.session_state.get("item_catalogue") or [])
        }
        cart = sub.get("cart", pd.DataFrame())
        lines = []
        unresolved = []
        for _, row in cart.iterrows():
            item_id = catalogue_by_code.get(row.get("code"))
            if item_id is None:
                unresolved.append(row.get("code", "?"))
            lines.append({
                "item_id":     item_id,
                "description": str(row.get("description") or ""),
                "unit_price":  float(row.get("unit_price", 0)),
                "quantity":    int(row.get("quantity", 1)),
                "total_price": float(row.get("total_price", 0)),
            })

        if unresolved:
            st.warning(
                f"⚠️ The following item(s) could not be matched to the catalogue "
                f"and stock will not be deducted: **{', '.join(unresolved)}**. "
                f"This can happen if codes were changed after you opened the page — "
                f"click Refresh and try again to fix this."
            )

        try:
            # 4. Insert sale header
            with st.spinner("Saving sale…"):
                sale_resp = supabase.table("ItemSales").insert(sale_payload).execute()
                sale_id   = sale_resp.data[0]["sale_id"]

            # 5. Insert lines (triggers deduct stock)
            lines_with_id = [{**l, "sale_id": sale_id} for l in lines]
            with st.spinner("Saving line items…"):
                supabase.table("ItemSaleLines").insert(lines_with_id).execute()

            # 6. Call GAS to generate the sale document
            gas_url = st.session_state.get("_sale_gas_url", "")
            if gas_url:
                with st.spinner("⏳ Generating sale document… please wait."):
                    gas_resp = requests.get(
                        gas_url + sale_numb, timeout=120
                    )
                if gas_resp.status_code == 200 and gas_resp.text.strip():
                    try:
                        parsed = json.loads(gas_resp.text.strip())
                        link_upd = {}
                        if parsed.get("sale_pdf"):
                            link_upd["sale_pdf"] = parsed["sale_pdf"]
                        if parsed.get("sale_doc"):
                            link_upd["sale_doc"] = parsed["sale_doc"]
                        if link_upd:
                            supabase.table("ItemSales").update(link_upd)\
                                .eq("sale_id", sale_id).execute()
                    except json.JSONDecodeError:
                        st.warning("⚠️ Sale saved but document could not be generated.")
                else:
                    st.warning(
                        f"⚠️ Sale saved but document server returned "
                        f"HTTP {gas_resp.status_code}."
                    )

            # 7. Reload and show result
            load_item_sales()
            load_item_catalogue()   # refresh stock counts
            st.session_state["sale_result"] = {
                "sale_numb": sale_numb,
                "customer":  sub.get("customer_name"),
                "total":     total,
                "status":    "Unpaid",
            }
            st.session_state.sale_results_status = True
            st.session_state.sale_finalise       = False
            st.rerun()

        except Exception as ex:
            err = str(ex)
            if "Insufficient stock" in err:
                st.error(f"❌ Stock error: {err}")
            else:
                st.error(f"❌ Could not save the sale: {err}")
            print(f"[_submit_sale] error: {ex}")

    # ── Result card ──────────────────────────────────────────────────────
    def _show_sale_result(self):
        result = st.session_state.get("sale_result", {})
        st.success("✅ Sale confirmed!")
        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"**Sale #:** `{result.get('sale_numb', '—')}`")
                st.markdown(f"**Customer:** {result.get('customer', '—')}")
                st.markdown(f"**Status:** {result.get('status', '—')}")
            with c2:
                st.markdown(f"**Total:** R {float(result.get('total', 0)):,.2f}")
                # Fetch fresh links from DB
                sales = st.session_state.get("item_sales", [])
                match = next(
                    (s for s in sales if s.get("sale_numb") == result.get("sale_numb")),
                    {}
                )
                if match.get("sale_pdf"):
                    st.markdown(f"📄 [Open PDF]({match['sale_pdf']})")
                if match.get("sale_doc"):
                    st.markdown(f"📝 [Open Doc]({match['sale_doc']})")

    # ════════════════════════════════════════════════════════════════════
    # MANAGE SALES
    # ════════════════════════════════════════════════════════════════════
    def _manage_sales(self):
        sales = st.session_state.get("item_sales", []) or []
        if not sales:
            st.info("No sales yet.")
            return

        labels       = [f"{s.get('sale_numb')} — {s.get('customer_name')} "
                        f"(R {float(s.get('total_amount', 0)):,.2f})"
                        for s in sales]
        label_to_sale = dict(zip(labels, sales))

        chosen = st.selectbox("Select a sale to manage", labels,
                              index=None, key="manage_sale_select",
                              placeholder="Select sale")
        if not chosen:
            st.info("Pick a sale above.")
            return

        sale = label_to_sale[chosen]
        self._sale_tile(sale)

    def _sale_tile(self, sale):
        sale_id   = sale.get("sale_id")
        sale_numb = sale.get("sale_numb")
        status    = str(sale.get("status") or "Unpaid")
        total     = _num(sale.get("total_amount"), 0.0)
        paid      = _num(sale.get("paid_amount"),  0.0)
        out       = _num(sale.get("out_amount"),   0.0)

        # Status badge
        bg, fg = self._STATUS_COLOURS.get(status.lower(), ("#f3f4f6", "#6b7280"))
        st.markdown(
            f"<span style='background:{bg}; color:{fg}; padding:3px 12px; "
            f"border-radius:12px; font-size:0.82rem; font-weight:600;'>"
            f"{status}</span>",
            unsafe_allow_html=True,
        )

        st.markdown(f"### {sale.get('customer_name', '—')}")
        st.markdown(f"**Sale #:** `{sale_numb}` &nbsp;|&nbsp; **Date:** {sale.get('sale_date', '—')}")
        st.markdown(
            f"**Total:** R {total:,.2f} &nbsp;|&nbsp; "
            f"**Paid:** R {paid:,.2f} &nbsp;|&nbsp; "
            f"**Outstanding:** R {out:,.2f}"
        )

        # Document links
        if sale.get("sale_pdf"):
            st.markdown(f"📄 [PDF]({sale['sale_pdf']})")
        if sale.get("sale_doc"):
            st.markdown(f"📝 [Doc]({sale['sale_doc']})")

        st.markdown("<hr style='border:1px dotted #d1d5db; margin:0.6rem 0;'>",
                    unsafe_allow_html=True)

        # Line items expander
        with st.expander("📦 View Items"):
            lines = load_item_sale_lines(sale_id)
            if lines:
                ldf = pd.DataFrame(lines)[
                    ["description", "unit_price", "quantity", "total_price"]
                ].copy()
                ldf["unit_price"]  = ldf["unit_price"].apply(lambda x: f"R {float(x):,.2f}")
                ldf["total_price"] = ldf["total_price"].apply(lambda x: f"R {float(x):,.2f}")
                st.dataframe(ldf, hide_index=True, width="stretch",
                             column_config={
                                 "description": st.column_config.TextColumn("Description"),
                                 "unit_price":  st.column_config.TextColumn("Unit Price"),
                                 "quantity":    st.column_config.NumberColumn("Qty"),
                                 "total_price": st.column_config.TextColumn("Total"),
                             })
            else:
                st.info("No line items found.")

        # Action buttons
        action_key = f"manage_action_{sale_id}"
        current_action = st.session_state.get(action_key)

        if current_action is None:
            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button("💳 Payment", key=f"sale_pay_{sale_id}",
                             use_container_width=True):
                    st.session_state[action_key] = "payment"
                    st.rerun()
            with b2:
                if st.button("🔄 Status", key=f"sale_status_{sale_id}",
                             use_container_width=True):
                    st.session_state[action_key] = "status"
                    st.rerun()
            with b3:
                if st.button("🗑️ Delete", key=f"sale_del_{sale_id}",
                             use_container_width=True):
                    st.session_state[action_key] = "delete"
                    st.rerun()

            b4, b5, b6 = st.columns(3)
            with b4:
                if st.button("🔁 Regenerate", key=f"sale_regen_{sale_id}",
                             use_container_width=True):
                    st.session_state[action_key] = "regenerate"
                    st.rerun()
            with b5:
                if st.button("✉️ Email", key=f"sale_email_{sale_id}",
                             use_container_width=True):
                    st.session_state[action_key] = "email"
                    st.rerun()
            with b6:
                if st.button("💬 WhatsApp", key=f"sale_wa_{sale_id}",
                             use_container_width=True):
                    st.session_state[action_key] = "whatsapp"
                    st.rerun()

        elif current_action == "payment":
            self._record_payment(sale, action_key)

        elif current_action == "status":
            self._update_status(sale, action_key)

        elif current_action == "regenerate":
            self._regenerate_invoice(sale, action_key)

        elif current_action == "email":
            self._email_invoice(sale, action_key)

        elif current_action == "whatsapp":
            self._whatsapp_invoice(sale, action_key)

        elif current_action == "delete":
            st.error(
                f"Permanently delete sale **{sale_numb}** for "
                f"**{sale.get('customer_name')}**? "
                f"Stock will be restored. This cannot be undone."
            )
            yc, nc = st.columns(2)
            with yc:
                if st.button("🗑️ Yes, delete", type="primary",
                             key=f"sale_del_yes_{sale_id}", use_container_width=True):
                    self._delete_sale(sale, action_key)
            with nc:
                if st.button("✖ Cancel", key=f"sale_del_no_{sale_id}",
                             use_container_width=True):
                    st.session_state.pop(action_key, None)
                    st.rerun()

    # ── Payment recording ────────────────────────────────────────────────
    def _record_payment(self, sale, action_key):
        sale_id   = sale.get("sale_id")
        sale_numb = sale.get("sale_numb")
        total     = _num(sale.get("total_amount"), 0.0)
        paid      = _num(sale.get("paid_amount"),  0.0)
        out       = _num(sale.get("out_amount"),   0.0)

        st.markdown(f"**Record Payment — {sale_numb}**")
        st.markdown(f"Outstanding: **R {out:,.2f}**")
        new_payment = st.number_input(
            "Payment Amount (R)", min_value=0.0, max_value=float(out),
            format="%0.2f", key=f"pay_amount_{sale_id}"
        )

        sc, cc = st.columns(2)
        with sc:
            if st.button("💾 Save Payment", type="primary",
                         key=f"pay_save_{sale_id}", use_container_width=True):
                new_paid = paid + float(new_payment)
                new_out  = max(total - new_paid, 0.0)
                new_status = (
                    "Paid" if new_out <= 0
                    else "Partially Paid" if new_paid > 0
                    else "Unpaid"
                )
                try:
                    supabase.table("ItemSales").update({
                        "paid_amount": new_paid,
                        "out_amount":  new_out,
                        "status":      new_status,
                    }).eq("sale_id", sale_id).execute()
                    load_item_sales()
                    st.session_state.pop(action_key, None)
                    st.session_state.pop("manage_sale_select", None)
                    st.toast("Payment recorded.", icon="💳")
                    st.rerun()
                except Exception as ex:
                    st.error(f"❌ Could not record payment: {ex}")
        with cc:
            if st.button("✖ Cancel", key=f"pay_cancel_{sale_id}",
                         use_container_width=True):
                st.session_state.pop(action_key, None)
                st.rerun()

    # ── Status update ────────────────────────────────────────────────────
    def _update_status(self, sale, action_key):
        sale_id   = sale.get("sale_id")
        statuses  = ["Unpaid", "Paid", "Pending", "Cancelled", "Partially Paid"]
        current   = sale.get("status", "Unpaid")
        idx       = statuses.index(current) if current in statuses else 0

        st.markdown(f"**Update Status — {sale.get('sale_numb')}**")
        new_status = st.selectbox("New Status", statuses, index=idx,
                                  key=f"status_sel_{sale_id}")
        sc, cc = st.columns(2)
        with sc:
            if st.button("💾 Save Status", type="primary",
                         key=f"status_save_{sale_id}", use_container_width=True):
                try:
                    supabase.table("ItemSales").update({"status": new_status})\
                        .eq("sale_id", sale_id).execute()
                    load_item_sales()
                    st.session_state.pop(action_key, None)
                    st.session_state.pop("manage_sale_select", None)
                    st.toast(f"Status updated to {new_status}.", icon="🔄")
                    st.rerun()
                except Exception as ex:
                    st.error(f"❌ Could not update status: {ex}")
        with cc:
            if st.button("✖ Cancel", key=f"status_cancel_{sale_id}",
                         use_container_width=True):
                st.session_state.pop(action_key, None)
                st.rerun()

    # ── Delete sale ──────────────────────────────────────────────────────
    # ── Regenerate invoice document ──────────────────────────────────────
    def _regenerate_invoice(self, sale, action_key):
        sale_id   = sale.get("sale_id")
        sale_numb = sale.get("sale_numb")
        status    = sale.get("status", "Unpaid")

        st.markdown(f"**🔁 Regenerate Invoice — {sale_numb}**")
        st.caption(
            "Generates a fresh PDF/Doc copy of this sale invoice. "
            "Useful after a partial payment so you can give the customer "
            "an updated copy showing the amount still outstanding."
        )

        # Show current payment state
        total = _num(sale.get("total_amount"), 0.0)
        paid  = _num(sale.get("paid_amount"),  0.0)
        out   = _num(sale.get("out_amount"),   0.0)
        c1, c2, c3 = st.columns(3)
        with c1: st.metric("Total",       f"R {total:,.2f}")
        with c2: st.metric("Paid",        f"R {paid:,.2f}")
        with c3: st.metric("Outstanding", f"R {out:,.2f}")

        gc, cc = st.columns(2)
        with gc:
            if st.button("🔁 Generate Now", type="primary",
                         key=f"regen_go_{sale_id}", use_container_width=True):
                gas_url = st.session_state.get("_sale_gas_url", "")
                if not gas_url:
                    st.error("❌ GAS URL not configured.")
                else:
                    with st.spinner("⏳ Generating document… please wait."):
                        try:
                            resp = requests.get(gas_url + sale_numb, timeout=120)
                            if resp.status_code == 200 and resp.text.strip():
                                parsed = json.loads(resp.text.strip())
                                if parsed.get("error"):
                                    st.error(f"❌ GAS error: {parsed['error']}")
                                else:
                                    link_upd = {}
                                    if parsed.get("sale_pdf"):
                                        link_upd["sale_pdf"] = parsed["sale_pdf"]
                                    if parsed.get("sale_doc"):
                                        link_upd["sale_doc"] = parsed["sale_doc"]
                                    if link_upd:
                                        supabase.table("ItemSales").update(link_upd)\
                                            .eq("sale_id", sale_id).execute()
                                    load_item_sales()
                                    st.session_state.pop(action_key, None)
                                    st.session_state.pop("manage_sale_select", None)
                                    st.toast("Invoice regenerated.", icon="🔁")
                                    st.rerun()
                            else:
                                st.error(f"❌ GAS returned HTTP {resp.status_code}.")
                        except Exception as ex:
                            st.error(f"❌ {ex}")
        with cc:
            if st.button("✖ Cancel", key=f"regen_cancel_{sale_id}",
                         use_container_width=True):
                st.session_state.pop(action_key, None)
                st.rerun()

    # ── Email invoice ─────────────────────────────────────────────────────
    def _email_invoice(self, sale, action_key):
        sale_id   = sale.get("sale_id")
        sale_numb = sale.get("sale_numb")
        pdf_url   = sale.get("sale_pdf") or ""
        doc_url   = sale.get("sale_doc") or ""

        st.markdown(f"**✉️ Email Invoice — {sale_numb}**")

        if not pdf_url:
            st.warning(
                "⚠️ No PDF has been generated for this sale yet. "
                "Use **🔁 Regenerate** first, then come back to email it."
            )
            if st.button("✖ Cancel", key=f"email_cancel_nopdf_{sale_id}",
                         use_container_width=True):
                st.session_state.pop(action_key, None)
                st.rerun()
            return

        default_email = sale.get("customer_email") or ""
        default_subj  = f"Sales Invoice {sale_numb} — ABSALUMINUM (PTY) LTD"
        total         = _num(sale.get("total_amount"), 0.0)
        paid          = _num(sale.get("paid_amount"),  0.0)
        out           = _num(sale.get("out_amount"),   0.0)
        default_body  = (
            f"Dear {sale.get('customer_name', 'Customer')},\n\n"
            f"Please find your sales invoice {sale_numb} attached.\n\n"
            f"Total: R {total:,.2f}\n"
            f"Paid: R {paid:,.2f}\n"
            f"Outstanding: R {out:,.2f}\n\n"
            f"You can view your invoice here:\n{pdf_url}\n\n"
            f"Kind regards,\nABSALUMINUM (PTY) LTD"
        )

        to_email = st.text_input("To", value=default_email,
                                 key=f"email_to_{sale_id}")
        subject  = st.text_input("Subject", value=default_subj,
                                 key=f"email_subj_{sale_id}")
        body     = st.text_area("Message", value=default_body,
                                height=200, key=f"email_body_{sale_id}")

        sc, cc = st.columns(2)
        with sc:
            if st.button("✉️ Send Email", type="primary",
                         key=f"email_send_{sale_id}", use_container_width=True):
                if not to_email or "@" not in to_email:
                    st.warning("⚠️ Enter a valid email address.")
                else:
                    # Call GAS emailSalesInvoice handler
                    gas_base = st.session_state.get("_sale_gas_url", "")
                    email_url = gas_base.replace(
                        "menue=itemsSales&invNumb=",
                        "menue=emailSalesInvoice&invNumb="
                    ) + sale_numb + (
                        f"&subject={requests.utils.quote(subject)}"
                        f"&contents={requests.utils.quote(body)}"
                        f"&toEmail={requests.utils.quote(to_email)}"
                    )
                    with st.spinner("Sending email…"):
                        try:
                            resp = requests.get(email_url, timeout=60)
                            result = json.loads(resp.text.strip()) if resp.text.strip() else {}
                            if result.get("error"):
                                st.error(f"❌ {result['error']}")
                            else:
                                st.session_state.pop(action_key, None)
                                st.session_state.pop("manage_sale_select", None)
                                st.toast("Email sent.", icon="✉️")
                                st.rerun()
                        except Exception as ex:
                            st.error(f"❌ {ex}")
        with cc:
            if st.button("✖ Cancel", key=f"email_cancel_{sale_id}",
                         use_container_width=True):
                st.session_state.pop(action_key, None)
                st.rerun()

    # ── WhatsApp invoice ──────────────────────────────────────────────────
    def _whatsapp_invoice(self, sale, action_key):
        sale_id   = sale.get("sale_id")
        sale_numb = sale.get("sale_numb")
        pdf_url   = sale.get("sale_pdf") or ""
        phone     = str(sale.get("customer_phone") or "").strip()
        total     = _num(sale.get("total_amount"), 0.0)
        paid      = _num(sale.get("paid_amount"),  0.0)
        out       = _num(sale.get("out_amount"),   0.0)

        st.markdown(f"**💬 WhatsApp Invoice — {sale_numb}**")
        st.caption(
            "Two ways to send: attach the PDF automatically (Twilio), "
            "or open WhatsApp with a pre-filled message and press Send yourself."
        )

        if not pdf_url:
            st.warning(
                "⚠️ No PDF has been generated yet. "
                "Use **🔁 Regenerate** first so the PDF link can be included."
            )
            if st.button("✖ Cancel", key=f"wa_cancel_nopdf_{sale_id}",
                         use_container_width=True):
                st.session_state.pop(action_key, None)
                st.rerun()
            return

        # Normalise phone to international format for wa.me
        # South African numbers: 07X → 277X
        clean_phone = re.sub(r'\D', '', phone)
        if clean_phone.startswith("0") and len(clean_phone) == 10:
            wa_phone = "27" + clean_phone[1:]
        elif clean_phone.startswith("27"):
            wa_phone = clean_phone
        else:
            wa_phone = clean_phone

        default_msg = (
            f"Dear {sale.get('customer_name', 'Customer')},\n\n"
            f"Please find your ABSALUMINUM sales invoice {sale_numb} here:\n"
            f"{pdf_url}\n\n"
            f"Total: R {total:,.2f} | Paid: R {paid:,.2f} | Outstanding: R {out:,.2f}\n\n"
            f"Thank you for your business."
        )

        phone_input = st.text_input(
            "WhatsApp Number (with country code)",
            value=wa_phone, key=f"wa_phone_{sale_id}",
            placeholder="e.g. 27711234567"
        )
        message = st.text_area(
            "Message", value=default_msg,
            height=160, key=f"wa_msg_{sale_id}"
        )

        # Build wa.me link
        encoded_msg = requests.utils.quote(
            str(st.session_state.get(f"wa_msg_{sale_id}") or default_msg)
        )
        wa_number = re.sub(r'\D', '', str(
            st.session_state.get(f"wa_phone_{sale_id}") or wa_phone
        ))
        wa_link = f"https://wa.me/{wa_number}?text={encoded_msg}"

        # ── Option 1: Twilio — sends the PDF as a real attachment ─────────
        st.markdown("**Option 1 — Send PDF as attachment (Twilio)**")
        st.caption(
            "Sends the invoice PDF directly to the customer's WhatsApp. "
            "Requires Twilio credentials in .env."
        )
        if st.button("📎 Send PDF via WhatsApp (Twilio)", type="primary",
                     key=f"wa_twilio_{sale_id}", use_container_width=True):
            # Convert the Drive "view" link to a direct-download link Twilio can fetch
            m = re.search(r"/d/([a-zA-Z0-9_-]+)", pdf_url)
            direct_url = (
                f"https://drive.google.com/uc?export=download&id={m.group(1)}"
                if m else pdf_url
            )
            twilio_msg = str(st.session_state.get(f"wa_msg_{sale_id}") or default_msg)
            twilio_msg = twilio_msg.replace(pdf_url, "").strip()  # PDF is attached, drop the link
            twilio_to  = str(st.session_state.get(f"wa_phone_{sale_id}") or wa_phone)
            with st.spinner("Sending via WhatsApp…"):
                ok, info = send_whatsapp_pdf(twilio_to, direct_url, twilio_msg)
            if ok:
                st.success(f"✅ {info}")
            else:
                st.error(f"❌ {info}")

        st.markdown("---")

        # ── Option 2: wa.me link — free, user presses Send ───────────────
        st.markdown("**Option 2 — Open WhatsApp with a link (free)**")
        st.markdown(
            f"<a href='{wa_link}' target='_blank'>"
            f"<button style='background:#25D366; color:white; border:none; "
            f"padding:0.5rem 1.2rem; border-radius:8px; font-size:1rem; "
            f"cursor:pointer; width:100%;'>💬 Open WhatsApp</button></a>",
            unsafe_allow_html=True,
        )
        st.caption("Opens WhatsApp with the message and PDF link pre-filled. Press Send in WhatsApp to deliver it.")

        st.write("")
        if st.button("✖ Close", key=f"wa_cancel_{sale_id}",
                     use_container_width=True):
            st.session_state.pop(action_key, None)
            st.rerun()

    # ── Pay Sales tab (embedded in Payment page) ─────────────────────────
    def _pay_sales_tab(self):
        st.markdown("### 🛒 Pay Sale")
        st.caption("Select an outstanding sale and record a payment.")

        sales = st.session_state.get("item_sales", []) or []
        unpaid = [
            s for s in sales
            if _num(s.get("out_amount"), 0.0) > 0
            and str(s.get("status", "")).lower() not in ("paid", "cancelled")
        ]

        if not unpaid:
            st.success("✅ No sales are awaiting payment.")
            return

        labels = [
            f"{s.get('sale_numb')} · {s.get('customer_name')} "
            f"· Outstanding R {_num(s.get('out_amount'), 0.0):,.2f}"
            for s in unpaid
        ]
        label_to_sale = dict(zip(labels, unpaid))

        selected = st.radio("Select a sale to pay", labels,
                            key="payment_tab_sale_select")
        if not selected:
            return

        sale = label_to_sale[selected]
        self._record_payment(sale, action_key=f"pay_tab_action_{sale.get('sale_id')}")

    # ── Delete sale ──────────────────────────────────────────────────────
    def _delete_sale(self, sale, action_key):
        sale_id = sale.get("sale_id")
        try:
            # Lines cascade-delete via FK; restore_stock trigger fires per line
            supabase.table("ItemSales").delete().eq("sale_id", sale_id).execute()
            load_item_sales()
            load_item_catalogue()
            st.session_state.pop(action_key, None)
            st.session_state.pop("manage_sale_select", None)
            st.toast("Sale deleted and stock restored.", icon="🗑️")
            st.rerun()
        except Exception as ex:
            st.error(f"❌ Could not delete the sale: {ex}")
