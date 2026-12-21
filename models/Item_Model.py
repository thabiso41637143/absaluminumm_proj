import models.Model as _M
from models.Model import *

# ---------------------------------------------------------------------------
# Session-state keys
# ---------------------------------------------------------------------------
ITEM_VIEW_KEY = "items_page_view"

_CREATE_PAGE_FORM_KEYS = (
    "material_df", "edit_material_df", "materials_editor",
    "edit items", "current_status", "edit_qout_inv",
    "Invto", "cust_tax", "email", "contnumb", "adr",
    "custtype", "Invnumb", "date", "duedate", "order_number",
    "sub_tot", "less_disc", "tax_amount", "tot_bal",
    "discount_input_value", "inst_cost_input", "tax_input", "dep_input",
    "_inst_cost_subtotal", "_dep_total_am", "_editing_draft",
    "finalise_details", "results_status", "qoute_results", "_submission",
    "update_qoutation", "edit_qoutation", "update_invoice", "editing_invoice",
    "edit_qoute", "edit_inv", "selected_qoute", "send_email_flag",
)


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
def load_item_catalogue():
    """(Re)fetch catalogue, groups, system variants and systems master; rebuild indexes."""
    _M.get_item_groups()
    _M.get_item_catalogue()
    _M.get_item_systems()
    _M.get_systems_master()
    rebuild_catalogue_indexes()
    return (st.session_state.get("item_groups_ready", False) and
            st.session_state.get("item_catalogue_ready", False))


def rebuild_catalogue_indexes():
    catalogue = st.session_state.get("item_catalogue",  []) or []
    groups    = st.session_state.get("item_groups",     []) or []
    systems   = st.session_state.get("item_systems",    []) or []
    masters   = st.session_state.get("systems_master",  []) or []

    st.session_state._catalogue_idx    = {i.get("item_id"): i for i in catalogue}
    st.session_state._group_name_idx   = {g["group_id"]: g["group_name"] for g in groups}
    st.session_state._systems_master_idx = {s["systems_ref_id"]: s for s in masters}

    g_idx = {}
    for item in catalogue:
        g_idx.setdefault(item.get("group_id"), []).append(item)
    st.session_state._group_items_idx = g_idx

    s_idx = {}
    for sv in systems:
        # Flatten the nested Systems join so callers can do sv["system_name"]
        nested = sv.get("Systems") or {}
        sv["system_name"] = nested.get("system_name") or sv.get("system_name") or "—"
        sv["spec"]        = nested.get("spec")        or sv.get("spec")        or ""
        s_idx.setdefault(sv.get("item_id"), []).append(sv)
    st.session_state._item_systems_idx = s_idx


def ensure_item_catalogue_loaded():
    if ("item_catalogue" not in st.session_state or
            "item_groups" not in st.session_state or
            "item_systems" not in st.session_state or
            "_item_systems_idx" not in st.session_state):
        load_item_catalogue()


def catalogue_group_name(group_id):
    return st.session_state.get("_group_name_idx", {}).get(group_id, "—")


def systems_for_item(item_id):
    """Return list of system-variant dicts for a given item_id."""
    return st.session_state.get("_item_systems_idx", {}).get(item_id, [])


def get_systems_master():
    """Return the Systems master list."""
    return st.session_state.get("systems_master", []) or []


def system_by_ref_id(systems_ref_id):
    """Return a Systems master row by its PK."""
    return st.session_state.get("_systems_master_idx", {}).get(systems_ref_id)


def _num(value, default=None):
    try:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def compose_item_description(item, system_variant=None):
    """Build an invoice line description from a catalogue row + optional system variant."""
    # Use the system spec if provided, otherwise fall back to description
    if system_variant and system_variant.get("spec"):
        base = str(system_variant["spec"]).strip()
    else:
        base = str(item.get("description") or "").strip()

    extras = []
    casement = str(item.get("casement") or "").strip()
    length   = item.get("length_mm")
    width    = item.get("width_mm")
    length   = int(length) if length is not None else None
    width    = int(width)  if width  is not None else None

    if casement:
        extras.append(casement)
    if length and width:
        extras.append(f"{length} × {width} mm")
    elif length:
        extras.append(f"{length} mm")
    elif width:
        extras.append(f"{width} mm")

    if extras:
        base = f"{base} — {', '.join(extras)}" if base else ", ".join(extras)

    code = str(item.get("code") or "").strip()
    if code:
        base = f"{base} [{code}]" if base else f"[{code}]"
    return base


def _fold_editor_state(editor_key, base_df):
    state = st.session_state.get(editor_key, {}) or {}
    df = base_df.copy()
    for row_idx, changes in (state.get("edited_rows") or {}).items():
        for col, val in changes.items():
            if col in df.columns:
                df.at[int(row_idx), col] = val
    for row in (state.get("added_rows") or []):
        if isinstance(row, dict):
            df = pd.concat([df, pd.DataFrame([row], columns=df.columns)], ignore_index=True)
    deleted = state.get("deleted_rows") or []
    if deleted:
        df = df.drop(index=[int(i) for i in deleted]).reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
class ItemCatalogueUI:

    def __init__(self):
        ensure_item_catalogue_loaded()

    # ── navigation ──────────────────────────────────────────────────────────
    def _set_view(self, view):
        st.session_state[ITEM_VIEW_KEY] = view
        st.rerun()

    def _view(self):
        return st.session_state.get(ITEM_VIEW_KEY, "list")

    # ── main dispatcher ─────────────────────────────────────────────────────
    def set_items_UI(self):
        hdr_col, refresh_col = st.columns([5, 1])
        with hdr_col:
            st.title("📦 Items")
        with refresh_col:
            st.write("")
            if st.button("🔄 Refresh", use_container_width=True, key="items_refresh"):
                load_item_catalogue()
                st.rerun()

        if not (st.session_state.get("item_groups_ready") and
                st.session_state.get("item_catalogue_ready") and
                st.session_state.get("item_systems_ready")):
            st.error(
                "ItemCatalogue / ItemGroups / ItemSystems tables not found or failed to load. "
                "Run the migration SQL in Supabase, then Refresh."
            )

        view = self._view()
        nav = {
            "➕ Add Item":           "add",
            "✏️ Update Item":        "update",
            "🗑️ Delete Items":       "delete",
            "⚙️ Manage Systems":     "systems",
            "🧾 Invoice from Items": "invoice",
        }
        cols = st.columns(len(nav))
        for col, (label, target) in zip(cols, nav.items()):
            with col:
                btn_type = "primary" if view == target else "secondary"
                if st.button(label, key=f"items_nav_{target}",
                             type=btn_type, use_container_width=True):
                    self._set_view("list" if view == target else target)

        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.5rem 0 1rem 0;'>",
                    unsafe_allow_html=True)

        if   view == "add":     self.add_item()
        elif view == "update":  self.update_item()
        elif view == "delete":  self.delete_items()
        elif view == "systems": self.manage_systems()
        elif view == "invoice": self.generate_document()
        else:                   self.list_items()

    # ── group filter (shared) ───────────────────────────────────────────────
    def _group_filter(self, key="items_group_filter"):
        groups  = [g["group_name"] for g in st.session_state.get("item_groups", [])]
        options = ["All Groups"] + groups
        current = st.session_state.get(key, "All Groups")
        cols = st.columns(min(len(options), 6))
        for col, opt in zip(cols, options):
            with col:
                t = "primary" if current == opt else "secondary"
                if st.button(opt, key=f"gf_{key}_{opt}", type=t,
                             use_container_width=True):
                    st.session_state[key] = opt
                    st.rerun()
        return current

    # ════════════════════════════════════════════════════════════════════════
    # LIST VIEW
    # ════════════════════════════════════════════════════════════════════════
    def list_items(self):
        catalogue = st.session_state.get("item_catalogue", []) or []
        groups    = st.session_state.get("item_groups",    []) or []
        systems   = st.session_state.get("item_systems",   []) or []

        total_qty = sum(int(_num(i.get("quantity"), 0) or 0) for i in catalogue)
        used_grps = len({i.get("group_id") for i in catalogue})
        # Stock value: quantity × lowest system price per item (avoids
        # double-counting items that have multiple system variants)
        total_val = 0.0
        for item in catalogue:
            qty = int(_num(item.get("quantity"), 0) or 0)
            if qty <= 0:
                continue
            svs = systems_for_item(item.get("item_id"))
            if svs:
                min_price = min(_num(sv.get("price"), 0.0) or 0.0 for sv in svs)
                total_val += min_price * qty

        m1, m2, m3, m4 = st.columns(4)
        with m1: st.metric("Total Items",     len(catalogue))
        with m2: st.metric("🗂️ Groups In Use", f"{used_grps} / {len(groups)}")
        with m3: st.metric("📦 Total Qty",     total_qty)
        with m4: st.metric("💰 Stock Value",   f"R {total_val:,.2f}")

        group_filter = self._group_filter()
        search = st.text_input(
            "🔍 Search by code, description or casement",
            key="items_search_field",
        )

        rows = []
        for item in catalogue:
            gname = catalogue_group_name(item.get("group_id"))
            if group_filter != "All Groups" and gname != group_filter:
                continue
            haystack = " ".join(str(item.get(k) or "") for k in
                                ("code", "description", "casement")).lower()
            if search.strip() and search.strip().lower() not in haystack:
                continue

            svs = systems_for_item(item.get("item_id"))
            lv  = item.get("length_mm")
            wv  = item.get("width_mm")

            if svs:
                for sv in svs:
                    rows.append({
                        "Group":       gname,
                        "Code":        item.get("code") or "—",
                        "Description": item.get("description") or "—",
                        "System":      sv.get("system_name") or "—",
                        "Spec":        sv.get("spec") or "—",
                        "Casement":    item.get("casement") or "—",
                        "Length":      str(int(lv)) if lv is not None else "—",
                        "Width":       str(int(wv)) if wv is not None else "—",
                        "Qty":         int(_num(item.get("quantity"), 0) or 0),
                        "Price":       _num(sv.get("price"), 0.0),
                        "Sketch":      item.get("sketch") or "",
                    })
            else:
                rows.append({
                    "Group":       gname,
                    "Code":        item.get("code") or "—",
                    "Description": item.get("description") or "—",
                    "System":      "—",
                    "Spec":        "—",
                    "Casement":    item.get("casement") or "—",
                    "Length":      str(int(lv)) if lv is not None else "—",
                    "Width":       str(int(wv)) if wv is not None else "—",
                    "Qty":         int(_num(item.get("quantity"), 0) or 0),
                    "Price":       0.0,
                    "Sketch":      item.get("sketch") or "",
                })

        if rows:
            display = pd.DataFrame(rows)
            csv = display.to_csv(index=False).encode("utf-8")
            st.download_button("⬇️ Download CSV", data=csv,
                               file_name=f"items_{date.today().isoformat()}.csv",
                               mime="text/csv")
            st.dataframe(
                display, hide_index=True, width="stretch",
                column_config={
                    "Group":       st.column_config.TextColumn("Group"),
                    "Code":        st.column_config.TextColumn("Code"),
                    "Description": st.column_config.TextColumn("Description"),
                    "System":      st.column_config.TextColumn("System"),
                    "Spec":        st.column_config.TextColumn("Spec", width="large"),
                    "Casement":    st.column_config.TextColumn("Casement"),
                    "Length":      st.column_config.TextColumn("Length (mm)"),
                    "Width":       st.column_config.TextColumn("Width (mm)"),
                    "Qty":         st.column_config.NumberColumn("Qty"),
                    "Price":       st.column_config.NumberColumn("Price", format="R %.2f"),
                    "Sketch":      st.column_config.LinkColumn("Sketch", display_text="🖼️ View"),
                },
            )
        else:
            st.info("No items match the current filter.")

    # ════════════════════════════════════════════════════════════════════════
    # ADD ITEM
    # ════════════════════════════════════════════════════════════════════════
    def _group_options(self):
        return [g["group_name"] for g in st.session_state.get("item_groups", [])]

    def _group_id_by_name(self, name):
        for g in st.session_state.get("item_groups", []):
            if g["group_name"] == name:
                return g["group_id"]
        return None

    def add_group_control(self):
        new_group = st.text_input("New group name (e.g. Burglar Bars)",
                                  key="items_new_group_name")
        add_col, _ = st.columns([1, 3])
        with add_col:
            if st.button("➕ Add Group", key="items_add_group_btn",
                         use_container_width=True):
                name = (new_group or "").strip()
                if not name:
                    st.warning("⚠️ Type the new group name first.")
                else:
                    existing = {g["group_name"].lower()
                                for g in st.session_state.item_groups}
                    if name.lower() in existing:
                        st.warning(f'\u26a0\ufe0f Group "{name}" already exists.')
                    else:
                        try:
                            sort_order = max(
                                [int(_num(g.get("sort_order"), 0) or 0)
                                 for g in st.session_state.item_groups] or [0]
                            ) + 1
                            supabase.table("ItemGroups")\
                                .insert({"group_name": name,
                                         "sort_order": sort_order})\
                                .execute()
                            load_item_catalogue()
                            st.toast(f'Group \'{name}\' added.', icon='✅')
                            st.rerun()
                        except Exception as ex:
                            st.error(f"❌ Could not add group: {ex}")

    def add_item(self):
        st.markdown("#### ➕ Add New Item")

        with st.container(border=True):
            st.markdown("**Item Group**")
            groups = self._group_options()
            if not groups:
                st.info("No groups yet — create one below.")
            else:
                st.selectbox("Group", groups, key="items_add_group",
                             index=None, placeholder="Select group")
            self.add_group_control()

        with st.container(border=True):
            st.markdown("**Item Details**")
            c1, c2 = st.columns(2)
            with c1:
                st.text_input("Code", key="items_add_code",
                              placeholder="e.g. DPTT1812(A1)-28")
                st.text_input("Description", key="items_add_description",
                              placeholder="e.g. Window")
                st.number_input("Length (mm)", min_value=0, step=1,
                                key="items_add_length")
                st.number_input("Quantity", min_value=0, step=1,
                                key="items_add_qty")
            with c2:
                st.text_input("Casement", key="items_add_casement",
                              placeholder="e.g. 28 Casement")
                st.number_input("Width (mm)", min_value=0, step=1,
                                key="items_add_width")
                st.text_input("Sketch URL", key="items_add_sketch",
                              placeholder="Link to drawing")

        st.markdown("#### System Variants")
        st.caption("Associate at least one system and set its price. "
                   "You can add more systems after saving via Manage Systems.")

        masters = get_systems_master()
        if not masters:
            st.warning("⚠️ No systems defined yet. "
                       "Go to **Manage Systems → Systems Master** to add one first.")
        else:
            with st.container(border=True):
                sv1, sv2 = st.columns(2)
                with sv1:
                    sys_names = [s["system_name"] for s in masters]
                    st.selectbox("System", sys_names, index=None,
                                 key="items_add_sys_name",
                                 placeholder="Select system")
                    # Show spec preview
                    chosen_sys_name = st.session_state.get("items_add_sys_name")
                    if chosen_sys_name:
                        sys_obj = next(
                            (s for s in masters if s["system_name"] == chosen_sys_name), {}
                        )
                        if sys_obj.get("spec"):
                            st.caption(f"📋 {sys_obj['spec']}")
                with sv2:
                    st.number_input("Price (R)", min_value=0.0, format="%0.2f",
                                    key="items_add_sys_price")

        if st.button("💾 Save Item", type="primary",
                     key="items_add_save", use_container_width=True):
            self._do_add_item()

    def _do_add_item(self):
        errors = []
        group_name  = st.session_state.get("items_add_group")
        code        = str(st.session_state.get("items_add_code") or "").strip()
        description = str(st.session_state.get("items_add_description") or "").strip()
        length      = int(_num(st.session_state.get("items_add_length"), 0) or 0)
        width       = int(_num(st.session_state.get("items_add_width"),  0) or 0)
        qty         = int(_num(st.session_state.get("items_add_qty"),    0) or 0)
        casement    = str(st.session_state.get("items_add_casement") or "").strip()
        sketch      = str(st.session_state.get("items_add_sketch") or "").strip() or None
        group_id    = self._group_id_by_name(group_name) if group_name else None

        sys_name    = str(st.session_state.get("items_add_sys_name") or "").strip()
        sys_price   = _num(st.session_state.get("items_add_sys_price"), 0.0)

        # Look up the systems_ref_id from the master
        masters   = get_systems_master()
        sys_obj   = next((s for s in masters if s["system_name"] == sys_name), None)
        sys_ref_id = sys_obj["systems_ref_id"] if sys_obj else None

        if not group_id:    errors.append("Select a **Group**.")
        if not code:        errors.append("**Code** is required.")
        if not description: errors.append("**Description** is required.")
        if not sys_ref_id:  errors.append("**System** is required.")
        if not sys_price or sys_price <= 0:
            errors.append("**Price** must be greater than R 0.")

        if errors:
            for e in errors: st.warning(f"⚠️ {e}")
            return

        payload = {
            "group_id":    group_id,
            "code":        code,
            "description": description,
            "length_mm":   length if length > 0 else None,
            "width_mm":    width  if width  > 0 else None,
            "quantity":    qty,
            "casement":    casement or None,
            "sketch":      sketch,
        }
        try:
            resp    = supabase.table("ItemCatalogue").insert(payload).execute()
            item_id = resp.data[0]["item_id"]
            supabase.table("ItemSystems").insert({
                "item_id":        item_id,
                "systems_ref_id": sys_ref_id,
                "price":          sys_price,
            }).execute()
            load_item_catalogue()
            for k in ("items_add_code", "items_add_description",
                      "items_add_casement", "items_add_sketch",
                      "items_add_sys_name"):
                st.session_state.pop(k, None)
            st.toast(f'Item \'{code}\' saved.', icon='✅')
            st.rerun()
        except Exception as ex:
            err = str(ex).lower()
            if "duplicate key" in err or "unique" in err:
                st.error(f'❌ Code \'{code}\' already exists.')
            else:
                st.error(f"❌ Could not save item: {ex}")

    # ════════════════════════════════════════════════════════════════════════
    # UPDATE ITEM
    # ════════════════════════════════════════════════════════════════════════
    def _item_label(self, item):
        gname = catalogue_group_name(item.get("group_id"))
        return f"{item.get('code', '—')} ({gname})"

    def _selectbox_items(self):
        catalogue   = st.session_state.get("item_catalogue", []) or []
        labels      = [self._item_label(i) for i in catalogue]
        label_to_item = dict(zip(labels, catalogue))
        return labels, label_to_item

    def update_item(self):
        st.markdown("#### ✏️ Update Item")
        labels, label_to_item = self._selectbox_items()
        if not labels:
            st.info("No items yet.")
            return

        chosen = st.selectbox("Select item", labels, index=None,
                              key="items_update_select",
                              placeholder="Select item")
        if not chosen:
            st.info("Pick an item above.")
            return

        item    = label_to_item[chosen]
        item_id = item.get("item_id")

        if st.session_state.get("_items_update_current_id") != item_id:
            for k in list(st.session_state.keys()):
                if k.startswith("items_upd_"):
                    st.session_state.pop(k, None)
            st.session_state["_items_update_current_id"] = item_id
            st.rerun()
            return

        groups        = self._group_options()
        current_group = catalogue_group_name(item.get("group_id"))

        st.markdown("**Item Details**")
        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                gi = groups.index(current_group) if current_group in groups else None
                st.selectbox("Group", groups, index=gi, key="items_upd_group")
                st.text_input("Code",        value=item.get("code") or "",
                              key="items_upd_code")
                st.text_input("Description", value=item.get("description") or "",
                              key="items_upd_description")
                st.number_input("Length (mm)", min_value=0, step=1,
                                value=int(_num(item.get("length_mm"), 0) or 0),
                                key="items_upd_length")
                st.number_input("Quantity", min_value=0, step=1,
                                value=int(_num(item.get("quantity"), 0) or 0),
                                key="items_upd_qty")
            with c2:
                st.text_input("Casement", value=item.get("casement") or "",
                              key="items_upd_casement")
                st.number_input("Width (mm)", min_value=0, step=1,
                                value=int(_num(item.get("width_mm"), 0) or 0),
                                key="items_upd_width")
                st.text_input("Sketch URL", value=item.get("sketch") or "",
                              key="items_upd_sketch")

            sc, cc = st.columns(2)
            with sc:
                if st.button("💾 Save Item Details", type="primary",
                             key=f"items_upd_save_{item_id}",
                             use_container_width=True):
                    self._do_update_item(item_id)
            with cc:
                if st.button("✖ Cancel", key=f"items_upd_cancel_{item_id}",
                             use_container_width=True):
                    st.session_state.pop("items_update_select", None)
                    st.session_state.pop("_items_update_current_id", None)
                    st.rerun()

        # System variants for this item
        st.markdown("**System Prices**")
        self._item_associations_panel_inline(item_id)

    def _do_update_item(self, item_id):
        errors  = []
        group_n = st.session_state.get("items_upd_group")
        code    = str(st.session_state.get("items_upd_code") or "").strip()
        desc    = str(st.session_state.get("items_upd_description") or "").strip()
        length  = int(_num(st.session_state.get("items_upd_length"), 0) or 0)
        width   = int(_num(st.session_state.get("items_upd_width"),  0) or 0)
        qty     = int(_num(st.session_state.get("items_upd_qty"),    0) or 0)
        gid     = self._group_id_by_name(group_n) if group_n else None

        if not gid:  errors.append("Select a **Group**.")
        if not code: errors.append("**Code** is required.")
        if not desc: errors.append("**Description** is required.")
        if errors:
            for e in errors: st.warning(f"⚠️ {e}")
            return

        try:
            supabase.table("ItemCatalogue").update({
                "group_id":    gid,
                "code":        code,
                "description": desc,
                "length_mm":   length if length > 0 else None,
                "width_mm":    width  if width  > 0 else None,
                "quantity":    qty,
                "casement":    str(st.session_state.get("items_upd_casement") or "").strip() or None,
                "sketch":      str(st.session_state.get("items_upd_sketch") or "").strip() or None,
            }).eq("item_id", item_id).execute()
            load_item_catalogue()
            st.session_state.pop("items_update_select", None)
            st.session_state.pop("_items_update_current_id", None)
            st.toast(f'Item \'{code}\' updated.', icon='✅')
            st.rerun()
        except Exception as ex:
            st.error(f"❌ Could not update item: {ex}")

    # ════════════════════════════════════════════════════════════════════════
    # MANAGE SYSTEMS
    # ════════════════════════════════════════════════════════════════════════
    def manage_systems(self):
        st.markdown("#### ⚙️ Manage Systems")

        tab_master, tab_assoc = st.tabs(["🏷️ Systems Master", "🔗 Item Associations"])

        with tab_master:
            self._systems_master_panel()

        with tab_assoc:
            self._item_associations_panel()

    # ── Systems master panel ─────────────────────────────────────────────────
    def _systems_master_panel(self):
        st.caption("Define the brands/systems available across all items.")
        masters = get_systems_master()

        # ── existing systems ────────────────────────────────────────────────
        if masters:
            for sys in masters:
                ref_id = sys.get("systems_ref_id")
                skey   = f"smaster_{ref_id}"
                with st.container(border=True):
                    h1, h2 = st.columns([5, 1])
                    with h1:
                        st.markdown(f"**{sys.get('system_name')}**")
                        if sys.get("spec"):
                            st.caption(sys["spec"])
                        else:
                            st.caption("_No spec defined_")
                    with h2:
                        if st.button("✏️", key=f"sme_{ref_id}",
                                     use_container_width=True, help="Edit"):
                            st.session_state[f"{skey}_editing"] = True
                            st.rerun()

                    if st.session_state.get(f"{skey}_editing"):
                        e1, e2 = st.columns(2)
                        with e1:
                            st.text_input("System Name",
                                          value=sys.get("system_name") or "",
                                          key=f"{skey}_name")
                        with e2:
                            st.text_area("Spec",
                                         value=sys.get("spec") or "",
                                         key=f"{skey}_spec", height=90)
                        sc, cc = st.columns(2)
                        with sc:
                            if st.button("💾 Save", type="primary",
                                         key=f"{skey}_save",
                                         use_container_width=True):
                                new_name = str(st.session_state.get(f"{skey}_name") or "").strip()
                                new_spec = str(st.session_state.get(f"{skey}_spec") or "").strip() or None
                                if not new_name:
                                    st.warning("⚠️ System Name is required.")
                                else:
                                    try:
                                        supabase.table("Systems").update({
                                            "system_name": new_name,
                                            "spec":        new_spec,
                                        }).eq("systems_ref_id", ref_id).execute()
                                        load_item_catalogue()
                                        st.session_state.pop(f"{skey}_editing", None)
                                        st.toast("System updated.", icon="✅")
                                        st.rerun()
                                    except Exception as ex:
                                        st.error(f"❌ {ex}")
                        with cc:
                            if st.button("✖ Cancel", key=f"{skey}_cancel",
                                         use_container_width=True):
                                st.session_state.pop(f"{skey}_editing", None)
                                st.rerun()
        else:
            st.info("No systems defined yet — add one below.")

        # ── add new system ──────────────────────────────────────────────────
        st.markdown("**➕ Add New System**")
        with st.container(border=True):
            na1, na2 = st.columns(2)
            with na1:
                st.text_input("System Name", key="new_master_name",
                              placeholder="e.g. AGW")
            with na2:
                st.text_area("Spec", key="new_master_spec", height=90,
                             placeholder="e.g. AGW profiles with 6mm clear glass")
            if st.button("💾 Save System", type="primary",
                         key="new_master_save", use_container_width=True):
                name = str(st.session_state.get("new_master_name") or "").strip()
                spec = str(st.session_state.get("new_master_spec") or "").strip() or None
                if not name:
                    st.warning("⚠️ System Name is required.")
                else:
                    try:
                        supabase.table("Systems").insert({
                            "system_name": name,
                            "spec":        spec,
                        }).execute()
                        load_item_catalogue()
                        st.session_state.pop("new_master_name", None)
                        st.session_state.pop("new_master_spec",  None)
                        st.toast(f"System '{name}' added.", icon="✅")
                        st.rerun()
                    except Exception as ex:
                        err = str(ex).lower()
                        if "unique" in err or "duplicate" in err:
                            st.error(f"❌ A system called '{name}' already exists.")
                        else:
                            st.error(f"❌ {ex}")

    # ── Item associations panel ──────────────────────────────────────────────
    def _item_associations_panel(self):
        st.caption("Link an item to a system and set a price. "
                   "The spec comes from the system definition above.")

        masters  = get_systems_master()
        if not masters:
            st.warning("⚠️ Add at least one system in the **Systems Master** tab first.")
            return

        labels, label_to_item = self._selectbox_items()
        if not labels:
            st.info("No items yet — add an item first.")
            return

        chosen = st.selectbox("Select item", labels, index=None,
                              key="assoc_item_select",
                              placeholder="Select item")
        if not chosen:
            st.info("Pick an item above to manage its system prices.")
            return

        item    = label_to_item[chosen]
        item_id = item.get("item_id")
        st.markdown(
            f"**{item.get('code')}** &nbsp;·&nbsp; "
            f"{item.get('description')} &nbsp;·&nbsp; "
            f"{catalogue_group_name(item.get('group_id'))}"
        )
        st.markdown("<hr style='border:1px dotted #d1d5db; margin:0.4rem 0 0.8rem 0;'>",
                    unsafe_allow_html=True)

        # ── existing associations ────────────────────────────────────────────
        svs = systems_for_item(item_id)
        associated_ref_ids = {sv.get("systems_ref_id") for sv in svs}

        if svs:
            st.markdown("**Current prices**")
            for sv in svs:
                sid    = sv.get("system_id")
                skey   = f"assoc_{sid}"
                sname  = sv.get("system_name") or "—"
                price  = _num(sv.get("price"), 0.0) or 0.0
                spec   = sv.get("spec") or ""

                with st.container(border=True):
                    h1, h2, h3 = st.columns([3, 2, 1])
                    with h1:
                        st.markdown(f"**{sname}**")
                        if spec:
                            st.caption(spec)
                    with h2:
                        st.markdown(f"R {price:,.2f}")
                    with h3:
                        if st.button("✏️", key=f"ae_{sid}",
                                     use_container_width=True, help="Edit price"):
                            st.session_state[f"{skey}_editing"] = True
                            st.rerun()
                        if st.button("🗑️", key=f"ad_{sid}",
                                     use_container_width=True, help="Remove"):
                            st.session_state[f"{skey}_confirm_del"] = True
                            st.rerun()

                    # ── edit price ───────────────────────────────────────────
                    if st.session_state.get(f"{skey}_editing"):
                        st.number_input("New Price (R)", min_value=0.0,
                                        format="%0.2f", value=price,
                                        key=f"{skey}_price")
                        sc2, cc2 = st.columns(2)
                        with sc2:
                            if st.button("💾 Save Price", type="primary",
                                         key=f"{skey}_save",
                                         use_container_width=True):
                                new_price = _num(st.session_state.get(f"{skey}_price"), 0.0)
                                if not new_price or new_price <= 0:
                                    st.warning("⚠️ Price must be greater than R 0.")
                                else:
                                    try:
                                        supabase.table("ItemSystems").update({
                                            "price": new_price,
                                        }).eq("system_id", sid).execute()
                                        load_item_catalogue()
                                        st.session_state.pop(f"{skey}_editing", None)
                                        st.toast("Price updated.", icon="✅")
                                        st.rerun()
                                    except Exception as ex:
                                        st.error(f"❌ {ex}")
                        with cc2:
                            if st.button("✖ Cancel", key=f"{skey}_cancel",
                                         use_container_width=True):
                                st.session_state.pop(f"{skey}_editing", None)
                                st.rerun()

                    # ── confirm delete ───────────────────────────────────────
                    if st.session_state.get(f"{skey}_confirm_del"):
                        st.error(f"Remove **{sname}** from this item?")
                        y2, n2 = st.columns(2)
                        with y2:
                            if st.button("🗑️ Yes", type="primary",
                                         key=f"{skey}_del_yes",
                                         use_container_width=True):
                                try:
                                    supabase.table("ItemSystems")\
                                        .delete().eq("system_id", sid).execute()
                                    load_item_catalogue()
                                    st.session_state.pop(f"{skey}_confirm_del", None)
                                    st.toast("Association removed.", icon="🗑️")
                                    st.rerun()
                                except Exception as ex:
                                    st.error(f"❌ {ex}")
                        with n2:
                            if st.button("✖ Cancel", key=f"{skey}_del_no",
                                         use_container_width=True):
                                st.session_state.pop(f"{skey}_confirm_del", None)
                                st.rerun()
        else:
            st.info("No systems associated with this item yet.")

        # ── add new association ──────────────────────────────────────────────
        # Only show systems not already linked to this item
        available = [s for s in masters
                     if s.get("systems_ref_id") not in associated_ref_ids]

        st.markdown("**➕ Associate a System**")
        if not available:
            st.success("✅ All available systems are already linked to this item.")
            return

        with st.container(border=True):
            sys_labels    = [s["system_name"] for s in available]
            sys_label_map = {s["system_name"]: s for s in available}

            chosen_sys = st.selectbox(
                "System", sys_labels, index=None,
                key=f"new_assoc_sys_{item_id}",
                placeholder="Select system"
            )

            # Show spec preview
            if chosen_sys:
                preview_spec = sys_label_map[chosen_sys].get("spec") or ""
                if preview_spec:
                    st.caption(f"📋 Spec: {preview_spec}")

            st.number_input("Price (R)", min_value=0.0, format="%0.2f",
                            key=f"new_assoc_price_{item_id}")

            if st.button("💾 Add Association", type="primary",
                         key=f"new_assoc_save_{item_id}",
                         use_container_width=True):
                if not chosen_sys:
                    st.warning("⚠️ Select a system first.")
                else:
                    assoc_price = _num(
                        st.session_state.get(f"new_assoc_price_{item_id}"), 0.0
                    )
                    if not assoc_price or assoc_price <= 0:
                        st.warning("⚠️ Price must be greater than R 0.")
                    else:
                        ref_id = sys_label_map[chosen_sys]["systems_ref_id"]
                        try:
                            supabase.table("ItemSystems").insert({
                                "item_id":        item_id,
                                "systems_ref_id": ref_id,
                                "price":          assoc_price,
                            }).execute()
                            load_item_catalogue()
                            st.session_state.pop(f"new_assoc_sys_{item_id}",   None)
                            st.session_state.pop(f"new_assoc_price_{item_id}", None)
                            st.toast(
                                f"'{chosen_sys}' linked to this item at "
                                f"R {assoc_price:,.2f}.", icon="✅"
                            )
                            st.rerun()
                        except Exception as ex:
                            err = str(ex).lower()
                            if "unique" in err or "duplicate" in err:
                                st.error(f"❌ '{chosen_sys}' is already linked to this item.")
                            else:
                                st.error(f"❌ {ex}")

    def _item_associations_panel_inline(self, item_id):
        """Compact associations view embedded inside Update Item."""
        svs = systems_for_item(item_id)
        masters = get_systems_master()
        associated_ref_ids = {sv.get("systems_ref_id") for sv in svs}

        if svs:
            for sv in svs:
                sid   = sv.get("system_id")
                skey  = f"upd_assoc_{sid}"
                sname = sv.get("system_name") or "—"
                price = _num(sv.get("price"), 0.0) or 0.0
                with st.container(border=True):
                    h1, h2, h3 = st.columns([3, 2, 1])
                    with h1: st.markdown(f"**{sname}**")
                    with h2: st.markdown(f"R {price:,.2f}")
                    with h3:
                        if st.button("✏️", key=f"ui_ae_{sid}",
                                     use_container_width=True):
                            st.session_state[f"{skey}_editing"] = True
                            st.rerun()
                        if st.button("🗑️", key=f"ui_ad_{sid}",
                                     use_container_width=True):
                            st.session_state[f"{skey}_del"] = True
                            st.rerun()
                    if st.session_state.get(f"{skey}_editing"):
                        st.number_input("New Price (R)", min_value=0.0,
                                        format="%0.2f", value=price,
                                        key=f"{skey}_price")
                        sc2, cc2 = st.columns(2)
                        with sc2:
                            if st.button("💾 Save", type="primary",
                                         key=f"{skey}_save",
                                         use_container_width=True):
                                new_p = _num(st.session_state.get(f"{skey}_price"), 0.0)
                                if not new_p or new_p <= 0:
                                    st.warning("⚠️ Price must be > R 0.")
                                else:
                                    try:
                                        supabase.table("ItemSystems").update(
                                            {"price": new_p}
                                        ).eq("system_id", sid).execute()
                                        load_item_catalogue()
                                        st.session_state.pop(f"{skey}_editing", None)
                                        st.toast("Price updated.", icon="✅")
                                        st.rerun()
                                    except Exception as ex:
                                        st.error(f"❌ {ex}")
                        with cc2:
                            if st.button("✖", key=f"{skey}_cancel",
                                         use_container_width=True):
                                st.session_state.pop(f"{skey}_editing", None)
                                st.rerun()
                    if st.session_state.get(f"{skey}_del"):
                        st.error(f"Remove **{sname}**?")
                        y2, n2 = st.columns(2)
                        with y2:
                            if st.button("Yes", type="primary",
                                         key=f"{skey}_del_yes",
                                         use_container_width=True):
                                try:
                                    supabase.table("ItemSystems").delete()\
                                        .eq("system_id", sid).execute()
                                    load_item_catalogue()
                                    st.session_state.pop(f"{skey}_del", None)
                                    st.rerun()
                                except Exception as ex:
                                    st.error(f"❌ {ex}")
                        with n2:
                            if st.button("Cancel", key=f"{skey}_del_no",
                                         use_container_width=True):
                                st.session_state.pop(f"{skey}_del", None)
                                st.rerun()
        else:
            st.info("No systems linked — add one below.")

        available = [s for s in masters
                     if s.get("systems_ref_id") not in associated_ref_ids]
        if not available:
            st.caption("All systems are already linked.")
            return

        st.markdown("**➕ Add**")
        with st.container(border=True):
            sys_names = [s["system_name"] for s in available]
            sys_map   = {s["system_name"]: s for s in available}
            st.selectbox("System", sys_names, index=None,
                         key=f"ui_new_assoc_sys_{item_id}",
                         placeholder="Select system")
            st.number_input("Price (R)", min_value=0.0, format="%0.2f",
                            key=f"ui_new_assoc_price_{item_id}")
            if st.button("💾 Add", type="primary",
                         key=f"ui_new_assoc_save_{item_id}",
                         use_container_width=True):
                chosen_sys = st.session_state.get(f"ui_new_assoc_sys_{item_id}")
                new_p      = _num(st.session_state.get(f"ui_new_assoc_price_{item_id}"), 0.0)
                if not chosen_sys:
                    st.warning("⚠️ Select a system.")
                elif not new_p or new_p <= 0:
                    st.warning("⚠️ Price must be > R 0.")
                else:
                    ref_id = sys_map[chosen_sys]["systems_ref_id"]
                    try:
                        supabase.table("ItemSystems").insert({
                            "item_id":        item_id,
                            "systems_ref_id": ref_id,
                            "price":          new_p,
                        }).execute()
                        load_item_catalogue()
                        st.session_state.pop(f"ui_new_assoc_sys_{item_id}",   None)
                        st.session_state.pop(f"ui_new_assoc_price_{item_id}", None)
                        st.toast(f"'{chosen_sys}' linked.", icon="✅")
                        st.rerun()
                    except Exception as ex:
                        st.error(f"❌ {ex}")

    # ════════════════════════════════════════════════════════════════════════
    # DELETE ITEMS
    # ════════════════════════════════════════════════════════════════════════
    def delete_items(self):
        st.markdown("#### 🗑️ Delete Items")
        labels, label_to_item = self._selectbox_items()
        if not labels:
            st.info("No items to delete yet.")
            return

        chosen = st.multiselect("Select items to delete", labels,
                                key="items_delete_select")
        if not chosen:
            st.info("Pick at least one item above.")
            return

        st.error(
            f"Permanently delete {len(chosen)} item(s) and all their "
            f"system variants? This cannot be undone."
        )
        yc, nc = st.columns(2)
        with yc:
            if st.button("🗑️ Yes, delete", type="primary",
                         key="items_delete_confirm",
                         use_container_width=True):
                failed = []
                for label in chosen:
                    item    = label_to_item.get(label, {})
                    item_id = item.get("item_id")
                    if not item_id: continue
                    try:
                        # ItemSystems cascade-deletes via FK
                        supabase.table("ItemCatalogue")\
                            .delete().eq("item_id", item_id).execute()
                    except Exception as ex:
                        failed.append(f"{item.get('code')}: {ex}")
                load_item_catalogue()
                st.session_state.pop("items_delete_select", None)
                if failed:
                    st.error("❌ Some could not be deleted:\n- " + "\n- ".join(failed))
                else:
                    st.toast("Selected item(s) deleted.", icon="🗑️")
                    st.rerun()
        with nc:
            if st.button("✖ Cancel", key="items_delete_cancel",
                         use_container_width=True):
                st.session_state.pop("items_delete_select", None)
                st.rerun()

    # ════════════════════════════════════════════════════════════════════════
    # INVOICE / QUOTATION PICKER
    # ════════════════════════════════════════════════════════════════════════
    def generate_document(self):
        st.markdown("#### 🧾 Generate Invoice / Quotation from Items")

        # Always ensure systems are freshly indexed — the index may be stale
        # if ItemSystems was blocked by RLS on a previous session load.
        ensure_item_catalogue_loaded()
        if not st.session_state.get("_item_systems_idx"):
            load_item_catalogue()

        catalogue = st.session_state.get("item_catalogue", []) or []
        if not catalogue:
            st.info("No catalogue items yet.")
            return

        group_filter = self._group_filter(key="inv_group_filter")

        # ── system filter ──────────────────────────────────────────────────
        all_sys_names = sorted({
            sv.get("system_name") for sv in
            (st.session_state.get("item_systems") or [])
            if sv.get("system_name")
        })
        sys_options = ["All Systems"] + all_sys_names
        current_sys = st.selectbox(
            "System",
            sys_options,
            index=sys_options.index(
                st.session_state.get("inv_sys_filter", "All Systems")
            ) if st.session_state.get("inv_sys_filter", "All Systems") in sys_options else 0,
            key="inv_sys_filter_select",
        )
        st.session_state.inv_sys_filter = current_sys

        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.4rem 0 0.8rem 0;'>",
                    unsafe_allow_html=True)
        st.caption(
            "Tick the items to include. "
            "You can edit **Description**, **Length**, **Width**, **Price** "
            "and **Qty** before creating the document — "
            "changes here do not affect the catalogue."
        )

        rows = []
        for item in catalogue:
            gname = catalogue_group_name(item.get("group_id"))
            if group_filter != "All Groups" and gname != group_filter:
                continue

            svs = systems_for_item(item.get("item_id"))
            if not svs:
                continue  # skip items with no priced system variant

            for sv in svs:
                sname = sv.get("system_name") or "—"
                if current_sys != "All Systems" and sname != current_sys:
                    continue

                lv = item.get("length_mm")
                wv = item.get("width_mm")
                rows.append({
                    "Select":      False,
                    "Code":        item.get("code") or "—",
                    "Description": item.get("description") or "—",
                    "System":      sname,
                    "Group":       gname,
                    "Length":      int(lv) if lv is not None else 0,
                    "Width":       int(wv) if wv is not None else 0,
                    "Price":       _num(sv.get("price"), 0.0),
                    "Quantity":    1,
                    # stash system_id for description building
                    "_spec":       sv.get("spec") or "",
                })

        if not rows:
            st.info("No items match the current filter.")
            return

        picker = pd.DataFrame(rows)
        # Stash without the hidden _spec column for the editor
        display_cols = ["Select", "Code", "Description", "System",
                        "Group", "Length", "Width", "Price", "Quantity"]
        picker_display = picker[display_cols].copy()
        st.session_state["catalogue_pick_editor_src"]  = picker.copy()   # full (with _spec)
        st.session_state["catalogue_pick_display_src"] = picker_display.copy()

        st.data_editor(
            picker_display,
            num_rows="fixed",
            width="stretch",
            key="catalogue_pick_editor",
            column_config={
                "Select":      st.column_config.CheckboxColumn("Select", default=False),
                "Code":        st.column_config.TextColumn("Code",        disabled=True),
                "Description": st.column_config.TextColumn("Description", width="large"),
                "System":      st.column_config.TextColumn("System",      disabled=True),
                "Group":       st.column_config.TextColumn("Group",       disabled=True),
                "Length":      st.column_config.NumberColumn("Length (mm)", min_value=0, step=1),
                "Width":       st.column_config.NumberColumn("Width (mm)",  min_value=0, step=1),
                "Price":       st.column_config.NumberColumn("Price (R)",  format="R %.2f", min_value=0.0),
                "Quantity":    st.column_config.NumberColumn("Qty",        min_value=1, step=1),
            },
        )

        inv_col, qout_col = st.columns(2)
        with inv_col:
            if st.button("🧾 Create Invoice", type="primary",
                         key="items_create_invoice",
                         use_container_width=True):
                self._push_items_to_document(mode="Invoice")
        with qout_col:
            if st.button("📋 Create Quotation",
                         key="items_create_qoutation",
                         use_container_width=True):
                self._push_items_to_document(mode="Quotation")

    def _push_items_to_document(self, mode):
        src_full    = st.session_state.get("catalogue_pick_editor_src")
        src_display = st.session_state.get("catalogue_pick_display_src")
        if src_display is None:
            st.warning("⚠️ No picker data found — please try again.")
            return

        folded = _fold_editor_state("catalogue_pick_editor", src_display)

        lines = []
        for i, row in folded.iterrows():
            if not bool(row.get("Select", False)):
                continue

            price = _num(row.get("Price"), 0.0) or 0.0
            qty   = int(_num(row.get("Quantity"), 1) or 1)
            if qty < 1: qty = 1

            desc   = str(row.get("Description") or "").strip()
            length = int(_num(row.get("Length"), 0) or 0)
            width  = int(_num(row.get("Width"),  0) or 0)
            code   = str(row.get("Code") or "").strip()
            system = str(row.get("System") or "").strip()

            # Pull spec from the full source row (stashed with _spec key)
            spec = ""
            if src_full is not None and i < len(src_full):
                spec = str(src_full.iloc[i].get("_spec") or "").strip()

            # Build the invoice line: use spec as base if available,
            # otherwise the (possibly edited) description
            base = spec if spec else desc
            if system and system != "—":
                base = f"[{system}] {base}" if base else f"[{system}]"
            if length and width:
                base = f"{base} — {length} × {width} mm"
            elif length:
                base = f"{base} — {length} mm"
            elif width:
                base = f"{base} — {width} mm"
            if code and code != "—":
                base = f"{base} [{code}]"

            if price <= 0:
                st.warning(f"⚠️ {code} ({system}) has no price — skipped.")
                continue

            lines.append({
                "Description":  base,
                "Unit price":   price,
                "Quantity":     qty,
                "Total amount": round(price * qty, 2),
            })

        if not lines:
            st.warning("⚠️ Tick at least one item before creating the document.")
            return

        for key in _CREATE_PAGE_FORM_KEYS:
            st.session_state.pop(key, None)
        st.session_state.pop("catalogue_pick_editor",      None)
        st.session_state.pop("catalogue_pick_editor_src",  None)
        st.session_state.pop("catalogue_pick_display_src", None)

        st.session_state.material_df = pd.DataFrame(lines)
        st.session_state.edit_material_df = pd.DataFrame(
            columns=["Description", "Unit price", "Quantity"]
        )
        st.session_state.edit_qout_inv = {}
        st.session_state.create_mode = mode
        st.session_state["_prev_create_mode"] = mode

        st.toast(f"{len(lines)} item(s) staged for the {mode.lower()}", icon="🧾")
        try:
            st.switch_page("pages/Qoutation and Invoices.py")
        except Exception as ex:
            print(f"[switch_page] error: {ex}")
            st.info(
                f"Items staged. Open **Qoutation and Invoices** and choose "
                f"**Generate {mode}** — the items are already loaded."
            )
