from models.Model import *
from models.Qout_Manag_Model import *
import webbrowser


class InvManager:
    def __init__(self):
        if "loaded" not in st.session_state:
            self.update_database()

        if "view_next_inv" not in st.session_state and "view_prev_inv" not in st.session_state:
            st.session_state.view_next_inv = st.session_state.invoice_summary
            st.session_state.view_prev_inv = []

        if "inv_page" not in st.session_state:
            st.session_state.inv_page = 0

        if "inv_page_size" not in st.session_state:
            st.session_state.inv_page_size = 6

        self.reset_pages()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def reset_pages(self):
        for key in ("view_next_job", "view_prev_job", "view_next_qoute", "view_prev_qout"):
            st.session_state.pop(key, None)

    def update_database(self):
        init_data()
        st.session_state.loaded = True

    def close_inv(self):
        st.session_state.edit_inv = False
        st.session_state.inv_page = 0

    def next_list(self):
        data = self._filtered_data()
        total_pages = max(0, len(data) - 1) // st.session_state.inv_page_size
        if st.session_state.inv_page < total_pages:
            st.session_state.inv_page += 1

    def prev_list(self):
        if st.session_state.inv_page > 0:
            st.session_state.inv_page -= 1

    def _filtered_data(self):
        status_filter = st.session_state.get("inv_status_filter", "All")
        # By default exclude completed invoices; the "Complete" filter tab lets users see them explicitly
        all_data = [i for i in st.session_state.invoice_summary
                    if str(i.get('inv_status', '')).lower() != 'complete']
        if status_filter == "In Progress":
            return [i for i in all_data if str(i.get('inv_status', '')).lower() == 'inprogress']
        elif status_filter == "Complete":
            # Explicitly requested — return complete invoices from the full set
            return [i for i in st.session_state.invoice_summary
                    if str(i.get('inv_status', '')).lower() == 'complete']
        elif status_filter == "Outstanding":
            return [i for i in all_data if float(i.get('out_amount', 0) or 0) > 0]
        return all_data

    # ------------------------------------------------------------------
    # Main UI
    # ------------------------------------------------------------------

    def set_inv_UI(self):
        if st.session_state.get('update_invoice'):
            if st.session_state.get('send_email_flag'):
                self.email_inv()
            elif st.session_state.get('editing_invoice'):
                self._edit_inv_ui()
            else:
                self.fin_inv_conv()
            return

        # ── Header row ───────────────────────────────────────────────────
        hdr_col, refresh_col = st.columns([5, 1])
        with hdr_col:
            st.title("🧾 Manage Invoices")
        with refresh_col:
            st.write("")
            if st.button("🔄 Refresh", width='stretch'):
                self.update_database()
                st.session_state.inv_page = 0
                st.rerun()

        # ── Stats bar ────────────────────────────────────────────────────
        self._render_stats()

        # ── Status filter ────────────────────────────────────────────────
        filter_options = ["All", "In Progress", "Complete", "Outstanding"]
        current_filter = st.session_state.get("inv_status_filter", "All")
        cols = st.columns(len(filter_options))
        for i, opt in enumerate(filter_options):
            with cols[i]:
                btn_type = "primary" if current_filter == opt else "secondary"
                if st.button(opt, key=f"inv_filter_{opt}", type=btn_type, width='stretch'):
                    st.session_state.inv_status_filter = opt
                    st.session_state.inv_page = 0
                    st.rerun()

        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.5rem 0 1rem 0;'>", unsafe_allow_html=True)

        data = self._filtered_data()
        if not data:
            st.info("No invoices found for the selected filter.")
            self._render_close_button()
            return

        page      = st.session_state.inv_page
        size      = st.session_state.inv_page_size
        total     = len(data)
        last_page = max(0, (total - 1) // size)
        start     = page * size
        end       = min(start + size, total)
        page_data = data[start:end]

        for inv in page_data:
            with st.container(border=True):
                self.set_inv_tile(inv)

        self._render_pagination(page, last_page, total, start, end)

    def _render_stats(self):
        all_inv    = st.session_state.invoice_summary
        inprogress = sum(1 for i in all_inv if str(i.get('inv_status', '')).lower() == 'inprogress')
        complete   = sum(1 for i in all_inv if str(i.get('inv_status', '')).lower() == 'complete')
        outstanding_total = sum(float(i.get('out_amount', 0) or 0) for i in all_inv)
        total      = len(all_inv)

        c1, c2, c3, c4 = st.columns(4)
        with c1: st.metric("Total Invoices", total)
        with c2: st.metric("🚧 In Progress", inprogress)
        with c3: st.metric("✅ Complete", complete)
        with c4: st.metric("💰 Outstanding", f"R {outstanding_total:,.2f}")
        st.markdown("<hr style='border:1px solid #d1d5db; margin:0.5rem 0;'>", unsafe_allow_html=True)

    def _render_pagination(self, page, last_page, total, start, end):
        st.markdown("<hr style='border:1px solid #d1d5db; margin:1rem 0 0.5rem 0;'>", unsafe_allow_html=True)
        close_col, prev_col, info_col, next_col = st.columns([1, 1, 2, 1])
        with close_col:
            st.button("✖ Close", on_click=self.close_inv, width='stretch', key="inv_close_btn")
        with prev_col:
            st.button("◀ Prev", on_click=self.prev_list,
                      disabled=(page == 0), type="primary", width='stretch', key="inv_prev")
        with info_col:
            st.markdown(
                f"<p style='text-align:center; margin-top:0.5rem; color:#6b7280; font-size:0.9rem;'>"
                f"Page <b>{page + 1}</b> of <b>{last_page + 1}</b> &nbsp;·&nbsp; "
                f"Showing <b>{start + 1}–{end}</b> of <b>{total}</b></p>",
                unsafe_allow_html=True,
            )
        with next_col:
            st.button("Next ▶", on_click=self.next_list,
                      disabled=(page >= last_page), type="primary", width='stretch', key="inv_next")

    def _render_close_button(self):
        if st.button("✖ Close", key="inv_close_empty"):
            self.close_inv()
            st.rerun()

    # ------------------------------------------------------------------
    # Tile
    # ------------------------------------------------------------------

    def set_inv_tile(self, inv):
        status      = str(inv.get('inv_status', '')).lower()
        inv_numb    = inv.get('inv_numb')
        out_amount  = float(inv.get('out_amount', 0) or 0)
        total_amount = float(inv.get('total_amount', 0) or 0)
        paid_amount  = float(inv.get('paid_amount', 0) or 0)

        # ── Status badge ─────────────────────────────────────────────────
        if status == 'complete':
            badge_colour, badge_label = "#16a34a", "✅ COMPLETE"
        elif status == 'inprogress':
            badge_colour, badge_label = "#d97706", "🚧 IN PROGRESS"
        else:
            badge_colour, badge_label = "#6b7280", f"⚪ {status.upper()}"

        # ── Row: info (left) + PDF / Doc (right) ─────────────────────────
        if out_amount <= 0:
            chip_style = "background:#dcfce7; color:#166534; border:1px solid #86efac;"
            chip_text  = "💚 Fully Paid"
        else:
            chip_style = "background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5;"
            chip_text  = f"⚠️ Outstanding: R {out_amount:,.2f}"

        info_col, pdf_col, doc_col = st.columns([6, 1.2, 1.2], vertical_alignment="center")
        with info_col:
            st.markdown(
                f"<span style='background:{badge_colour}; color:white; padding:2px 10px; "
                f"border-radius:12px; font-size:0.78rem; font-weight:600;'>{badge_label}</span>"
                f"<span style='font-size:1.15rem; font-weight:700; margin-left:12px;'>{inv.get('inv_to', '—')}</span>"
                f"<span style='{chip_style} padding:2px 10px; border-radius:20px; font-size:0.8rem; "
                f"margin-left:12px;'>{chip_text}</span>"
                f"<br><span style='color:#6b7280;'>Invoice # <code>{inv_numb}</code></span>"
                f"&nbsp;&nbsp;·&nbsp;&nbsp;<b>Total:</b> R {total_amount:,.2f}"
                f"&nbsp;&nbsp;·&nbsp;&nbsp;<b>Paid:</b> R {paid_amount:,.2f}",
                unsafe_allow_html=True,
            )
        with pdf_col:
            if st.button("📄 PDF", key=f"pdf_{inv_numb}", width='stretch'):
                webbrowser.open(inv.get("inv_pdf", ""))
        with doc_col:
            if st.button("📝 Doc", key=f"doc_{inv_numb}", width='stretch'):
                webbrowser.open(inv.get("inv_doc", ""))
        # ── Action buttons ───────────────────────────────────────────────
        action_key     = f"inv_action_{inv_numb}"
        current_action = st.session_state.get(action_key)

        if current_action is None:
            b1, b2, b2w, b3, b4, b5, b6, b7 = st.columns(8)
            with b1:
                if st.button("✏️ Edit", key=f"edit_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "edit"
                    st.rerun()
            with b2:
                if st.button("✉️ Email", key=f"email_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "email"
                    st.rerun()
            with b2w:
                if st.button("💬 WhatsApp", key=f"wa_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "whatsapp"
                    st.rerun()
            with b3:
                if st.button("📋 Clone", key=f"clone_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "clone"
                    st.rerun()

            with b4:
                if st.button("💳 Payment", key=f"payment_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "payment"
                    st.rerun()
            with b5:
                if st.button("🔁 To Quote", key=f"toquote_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "toquote"
                    st.rerun()

            with b6:
                if st.button("⏪ Incomplete", key=f"incomplete_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "incomplete"
                    st.rerun()
            with b7:
                if st.button("🗑️ Delete", key=f"delete_{inv_numb}", width='stretch'):
                    st.session_state[action_key] = "delete"
                    st.rerun()
        elif current_action == "edit":
            st.session_state.pop(action_key, None)
            self.edit_inv(inv=inv)

        elif current_action == "email":
            st.session_state.pop(action_key, None)
            st.session_state.selected_qoutation = {'invoice': inv}
            st.session_state.send_email_flag = True
            st.session_state.update_invoice = True
            st.rerun()

        elif current_action == "whatsapp":
            self._whatsapp_inv(inv, action_key)

        elif current_action == "clone":
            st.session_state.pop(action_key, None)
            self.clone_inv(inv=inv)

        elif current_action == "payment":
            self.update_inv_payment(inv=inv, action_key=action_key)

        elif current_action == "toquote":
            st.warning(f"Convert invoice **#{inv_numb}** back to a Quotation? This will remove the invoice record.")
            yes_col, no_col = st.columns(2)
            with yes_col:
                if st.button("✔ Yes, convert", key=f"yes_toquote_{inv_numb}", type="primary", width='stretch'):
                    st.session_state.pop(action_key, None)
                    self.inv_to_qout(inv=inv)
            with no_col:
                if st.button("✖ Cancel", key=f"no_toquote_{inv_numb}", width='stretch'):
                    st.session_state.pop(action_key, None)
                    st.rerun()

        elif current_action == "incomplete":
            st.warning(f"Mark invoice **#{inv_numb}** as Incomplete (back to In Progress)?")
            yes_col, no_col = st.columns(2)
            with yes_col:
                if st.button("✔ Yes", key=f"yes_incomplete_{inv_numb}", type="primary", width='stretch'):
                    st.session_state.pop(action_key, None)
                    self.mark_as_incomplete(inv=inv)
            with no_col:
                if st.button("✖ Cancel", key=f"no_incomplete_{inv_numb}", width='stretch'):
                    st.session_state.pop(action_key, None)
                    st.rerun()

        elif current_action == "delete":
            st.error(f"Permanently delete invoice **#{inv_numb}** for **{inv.get('inv_to')}**? This cannot be undone.")
            yes_col, no_col = st.columns(2)
            with yes_col:
                if st.button("🗑️ Yes, delete", key=f"yes_del_{inv_numb}", type="primary", width='stretch'):
                    st.session_state.pop(action_key, None)
                    self.delete_inv(inv=inv)
            with no_col:
                if st.button("✖ Cancel", key=f"no_del_{inv_numb}", width='stretch'):
                    st.session_state.pop(action_key, None)
                    st.rerun()

    def _whatsapp_inv(self, inv, action_key):
        inv_numb = inv.get("inv_numb")
        pdf_url  = inv.get("inv_pdf") or ""
        details  = st.session_state.get("_inv_details_idx", {}).get(inv_numb) or {}
        phone    = str(details.get("cust_numb") or inv.get("cust_numb") or "").strip()
        total    = float(inv.get("total_amount") or 0)

        st.markdown(f"**💬 WhatsApp Invoice — {inv_numb}**")

        if not pdf_url:
            st.warning("⚠️ This invoice has no PDF yet, so there is nothing to send.")
            if st.button("✖ Close", key=f"wa_close_nopdf_{inv_numb}", width='stretch'):
                st.session_state.pop(action_key, None)
                st.rerun()
            return

        # Normalise to international format. South African 07X... -> 277X...
        digits = re.sub(r"\D", "", phone)
        if digits.startswith("0") and len(digits) == 10:
            digits = "27" + digits[1:]

        default_msg = (
            f"Dear {inv.get('inv_to') or 'Customer'},\n\n"
            f"Please find your ABSALUMINUM invoice {inv_numb} here:\n"
            f"{pdf_url}\n\n"
            f"Total Amount: R {total:,.2f}\n\n"
            f"Thank you for your business."
        )

        phone_key, msg_key = f"wa_phone_{inv_numb}", f"wa_msg_{inv_numb}"
        st.text_input("WhatsApp Number (with country code)", value=digits,
                      key=phone_key, placeholder="e.g. 27711234567")
        st.text_area("Message", value=default_msg, height=160, key=msg_key)

        wa_number = re.sub(r"\D", "", str(st.session_state.get(phone_key) or digits))
        message   = str(st.session_state.get(msg_key) or default_msg)

        # Option 1: send the PDF as a real attachment via Twilio
        if st.button("📎 Send PDF via WhatsApp (Twilio)", type="primary",
                     key=f"wa_twilio_{inv_numb}", width='stretch'):
            if not wa_number:
                st.error("Enter a WhatsApp number first.")
            else:
                m = re.search(r"/d/([a-zA-Z0-9_-]+)", pdf_url)
                direct_url = (f"https://drive.google.com/uc?export=download&id={m.group(1)}"
                              if m else pdf_url)
                twilio_msg = message.replace(pdf_url, "").strip()  # PDF is attached
                with st.spinner("Sending via WhatsApp…"):
                    ok, info = send_whatsapp_pdf(wa_number, direct_url, twilio_msg)
                if ok:
                    st.success(f"✅ {info}")
                else:
                    st.error(f"❌ {info}")

        # Option 2: open WhatsApp with the message and PDF link pre-filled
        st.link_button("💬 Open WhatsApp (send manually)",
                       f"https://wa.me/{wa_number}?text={requests.utils.quote(message)}",
                       width='stretch')

        if st.button("✖ Close", key=f"wa_close_{inv_numb}", width='stretch'):
            st.session_state.pop(action_key, None)
            st.rerun()

    def _back_button(self, action_key, inv_numb, suffix):
        if st.button("← Back", key=f"back_{suffix}_{inv_numb}"):
            st.session_state.pop(action_key, None)
            st.rerun()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def inv_to_qout(self, inv):
        supabase.table("QouteSummary").update({"status": "Waiting"}).eq("inv_numb", inv.get("inv_numb")).execute()
        supabase.table("InvoiceSummary").delete().eq("inv_numb", inv.get("inv_numb")).execute()
        self.update_database()
        st.session_state.view_next_inv = st.session_state.invoice_summary
        st.session_state.view_prev_inv = []
        st.session_state.inv_page = 0
        self.close_inv()
        st.rerun()

    def email_inv(self):
        inv = Qoute_Manager()
        inv.send_email()

    def edit_inv(self, inv):
        """Load invoice into edit mode via InvQouteUI."""
        inv_numb = inv.get("inv_numb")
        details  = st.session_state.get("_inv_details_idx", {}).get(inv_numb, {})
        items    = st.session_state.get("_items_idx", {}).get(inv_numb, [])
        totals   = st.session_state.get("_inv_totals_idx", {}).get(inv_numb, {})

        # Pre-populate session state so InvQouteUI's edit path picks it up
        def _parse_date(val):
            from datetime import datetime, date as date_type
            if isinstance(val, date_type) and not isinstance(val, datetime):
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

        from datetime import date as date_type, timedelta
        parsed_date    = _parse_date(details.get("inv_date"))    or date_type.today()
        parsed_duedate = _parse_date(details.get("inv_duedate")) or (parsed_date + timedelta(days=30))

        st.session_state.edit_qout_inv = {
            "Invto":        details.get("inv_to") or "",
            "cust_tax":     str(details.get("cust_tax") or ""),
            "email":        details.get("cust_email") or "",
            "contnumb":     str(details.get("cust_numb") or ""),
            "adr":          details.get("cust_address") or "",
            "custtype":     details.get("cust_group"),
            "Invnumb":      str(details.get("inv_numb") or ""),
            "date":         parsed_date,
            "duedate":      parsed_duedate,
            "order_number": details.get("order_number") or "",
        }

        # Always force-write the date keys so stale strings from a prior run don't survive
        st.session_state["date"]         = parsed_date
        st.session_state["duedate"]      = parsed_duedate
        st.session_state["order_number"] = details.get("order_number") or ""

        # Load existing items into the confirmed items DataFrame
        df = pd.DataFrame(items)
        if not df.empty:
            df.rename(columns={
                "total_price":      "Total amount",
                "unit_price":       "Unit price",
                "item_description": "Description",
                "quantity":         "Quantity",
            }, inplace=True)
            df.drop(columns=[c for c in ["inv_numb", "item_id"] if c in df.columns], inplace=True)
        else:
            df = pd.DataFrame(columns=["Description", "Unit price", "Quantity", "Total amount"])
        st.session_state.material_df      = df
        st.session_state.edit_material_df = pd.DataFrame(columns=["Description", "Unit price", "Quantity"])

        # Stash the original totals so save_edit_inv can write them back
        st.session_state._editing_inv_totals = totals
        st.session_state._editing_inv_numb   = inv_numb

        # Signal which flow to use
        st.session_state.update_invoice  = True
        st.session_state.editing_invoice = True
        st.rerun()

    def _edit_inv_ui(self):
        """Full-page edit UI for an existing invoice."""
        inv_numb = st.session_state.get("_editing_inv_numb")

        st.markdown(
            f"<p style='font-size:1.1rem; font-weight:700; color:#2563eb;'>"
            f"✏️ Editing Invoice #{inv_numb}</p>",
            unsafe_allow_html=True,
        )

        # Build a GAS URL that regenerates the invoice document for this number.
        # We use menue=updateInvoice so GAS PATCHes the existing InvoiceSummary row
        # instead of inserting a new one (which would cause a duplicate-key error).
        gas_url = (
            "https://script.google.com/macros/s/"
            "AKfycbw5AToPOc7vpUhNGLLQ-9SEaWiXTXkBRDny8AiLBPwgUwCV"
            "KsLwqrAJWkjOUVhZd7k9qA/exec?option=supabaseDB&menue=updateInvoice&invNumb="
            + str(inv_numb)
        )

        # Reuse InvQouteUI in edit mode (edit_qout_inv is already populated).
        # Pass the GAS URL so gen_ui's summary step uses it, but we intercept
        # the finalise button ourselves below and replace it with "Generate Invoice".
        inv_ui = InvQouteUI(invQouteUrl=gas_url.rsplit(str(inv_numb), 1)[0])

        # We override gen_ui's Step 2 (summary + finalise) so we can swap the
        # "Finalise Details" button for "Generate Invoice" and drop "Confirm Save".
        if st.session_state.get("results_status", False):
            # Step 3 — show the result card then exit edit mode
            self._print_inv_update_result()
            if st.button("✖ Close", key="close_edit_inv_result"):
                self._exit_edit_mode()
            return

        if st.session_state.get("finalise_details", False):
            # Step 2 — summary view with our custom action buttons
            inv_ui.summary()

            col_edit, col_generate, col_cancel = st.columns([1, 1, 1])
            with col_edit:
                if st.button("✏️ Edit Details", width='stretch', key="edit_details_inv"):
                    # Restore form values and go back to Step 1
                    for key in ("Invto", "cust_tax", "email", "contnumb", "adr",
                                "custtype", "Invnumb", "date", "duedate", "order_number"):
                        st.session_state[key] = st.session_state.get(key)
                    st.session_state.edit_qout_inv = {
                        "Invto":        st.session_state.get("Invto"),
                        "cust_tax":     st.session_state.get("cust_tax"),
                        "email":        st.session_state.get("email"),
                        "contnumb":     st.session_state.get("contnumb"),
                        "adr":          st.session_state.get("adr"),
                        "custtype":     st.session_state.get("custtype"),
                        "Invnumb":      st.session_state.get("Invnumb"),
                        "date":         st.session_state.get("date"),
                        "duedate":      st.session_state.get("duedate"),
                        "order_number": st.session_state.get("order_number"),
                    }
                    st.session_state.finalise_details = False
                    st.session_state._editing_draft = True
                    st.rerun()
            with col_generate:
                if st.button("🔄 Generate Invoice", type="primary",
                             width='stretch', key="generate_inv_btn"):
                    self._save_and_regenerate_inv(gas_url)
            with col_cancel:
                if st.button("✖ Cancel", width='stretch', key="cancel_inv_summary"):
                    st.session_state.finalise_details = False
                    st.rerun()
            return

        # Step 1 — the edit form
        inv_ui.gen_ui(gen_message="📋 Review Invoice")

        # "Cancel Edit" sits below the form at all times
        cancel_col, _ = st.columns([1, 4])
        with cancel_col:
            if st.button("✖ Cancel Edit", key="cancel_edit_inv"):
                self._exit_edit_mode()

    def _print_inv_update_result(self):
        """Display the invoice-updated result card with correct heading and hyperlinks."""
        st.success("✅ Invoice Updated")

        data = st.session_state.get("qoute_results")
        if data is None or (hasattr(data, "empty") and data.empty):
            return

        # Normalise to a plain dict
        if hasattr(data, "to_dict"):
            row = data.iloc[0].to_dict() if not data.empty else {}
        else:
            row = data

        inv_numb   = row.get("inv_numb",   "—")
        inv_name   = row.get("inv_name",   row.get("inv_to", "—"))
        inv_status = row.get("inv_status", "—")
        inv_doc    = row.get("inv_doc",    "")
        inv_pdf    = row.get("inv_pdf",    "")

        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"**Invoice No:** `{inv_numb}`")
                st.markdown(f"**Name:** {inv_name}")
                st.markdown(f"**Status:** {inv_status}")
            with c2:
                if inv_doc:
                    st.markdown(f"📝 [Open Document]({inv_doc})")
                else:
                    st.markdown("📝 Doc: —")
                if inv_pdf:
                    st.markdown(f"📄 [Open PDF]({inv_pdf})")
                else:
                    st.markdown("📄 PDF: —")

    def _exit_edit_mode(self):
        """Clean up all edit-mode session state and return to the invoice list."""
        for key in ("update_invoice", "editing_invoice", "finalise_details",
                    "results_status", "_editing_inv_numb", "_editing_inv_totals",
                    "_editing_draft", "qoute_results"):
            st.session_state.pop(key, None)
        st.session_state.update_invoice  = False
        st.session_state.editing_invoice = False
        st.session_state.edit_qout_inv   = {}
        st.rerun()

    def _save_and_regenerate_inv(self, gas_url: str):
        """
        1. Update InvoiceDetails / Items / Totals / InvoiceSummary in Supabase.
        2. Call GAS to regenerate the PDF/Doc.
        3. Write the new PDF/Doc links back to InvoiceSummary.
        The invoice number (primary key) is never changed.
        """
        # Read from the snapshot taken when "Review Invoice" was clicked
        sub      = st.session_state.get("_submission", {})
        inv_numb = st.session_state.get("_editing_inv_numb")
        items_df = sub.get("material_df", st.session_state.material_df)

        if not inv_numb:
            st.error("❌ Invoice number is missing — please close and reopen the editor.")
            return

        # ── Build payloads (inv_numb excluded from updates — it's the PK) ─
        items = [
            {
                "inv_numb":         int(inv_numb),
                "item_description": row["Description"],
                "unit_price":       float(row["Unit price"]),
                "quantity":         int(row["Quantity"]),
                "total_price":      float(row["Total amount"]),
            }
            for _, row in items_df.iterrows()
        ]

        inv_details_upd = {
            "inv_to":       sub.get("Invto"),
            "inv_duedate":  sub.get("duedate").isoformat() if sub.get("duedate") else None,
            "cust_email":   sub.get("email"),
            "cust_numb":    sub.get("contnumb"),
            "cust_address": sub.get("adr"),
            "cust_tax":     int(sub.get("cust_tax") or 0),
            "order_number": sub.get("order_number") or None,
        }

        new_total = float(sub.get("tot_bal") or 0)
        paid      = float(
            (st.session_state.get("_editing_inv_totals") or {}).get("paid_amount") or 0
        )
        totals_upd = {
            "total_balance":     new_total,
            "total_inctax":      float(sub.get("tax_input") or 0),
            "total_lessdisc":    float(sub.get("less_disc") or 0),
            "sub_total":         float(sub.get("sub_tot") or 0),
            "deposit":           float(sub.get("dep_input") or 0),
            "installation_cost": float(sub.get("inst_cost_input") or 0),
            "discount":          float(sub.get("discount_input_value") or 0),
        }

        try:
            # ── Step 1: persist all changes to Supabase ───────────────────
            with st.spinner("💾 Updating invoice details..."):
                supabase.table("InvoiceDetails").update(inv_details_upd)\
                    .eq("inv_numb", inv_numb).execute()

                supabase.table("Items").delete().eq("inv_numb", inv_numb).execute()
                supabase.table("Items").insert(items).execute()

                supabase.table("Totals").update(totals_upd)\
                    .eq("inv_numb", inv_numb).execute()

                out_amount = max(new_total - paid, 0)
                supabase.table("InvoiceSummary").update({
                    "total_amount": new_total,
                    "out_amount":   out_amount,
                }).eq("inv_numb", inv_numb).execute()

            # ── Step 2: call GAS to regenerate the PDF/Doc ────────────────
            with st.spinner("⏳ Regenerating invoice document... Please wait."):
                gas_resp = requests.get(gas_url, timeout=120)

            print(f"[GAS regen] status={gas_resp.status_code}")
            print(f"[GAS regen] body={gas_resp.text[:500]}")

            if gas_resp.status_code != 200:
                st.error(
                    f"❌ Document server returned HTTP {gas_resp.status_code}. "
                    f"Invoice data was saved — open the invoice in Manage Invoices to retry."
                )
                return

            raw = gas_resp.text.strip()
            if not raw:
                st.error(
                    "❌ Document server returned an empty response. "
                    "Invoice data was saved — open the invoice in Manage Invoices to retry."
                )
                return

            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as je:
                st.error(f"❌ Could not parse the server response: {je}\n\nRaw: {raw[:300]}")
                return

            # ── Step 3: write new PDF/Doc links back to InvoiceSummary ────
            if isinstance(parsed, dict):
                link_upd = {}
                if parsed.get("inv_pdf"):
                    link_upd["inv_pdf"] = parsed["inv_pdf"]
                if parsed.get("inv_doc"):
                    link_upd["inv_doc"] = parsed["inv_doc"]
                if link_upd:
                    with st.spinner("🔗 Updating document links..."):
                        supabase.table("InvoiceSummary").update(link_upd)\
                            .eq("inv_numb", inv_numb).execute()

            # ── Done — show result card then clean up ─────────────────────
            self.update_database()
            st.session_state.qoute_results   = pd.DataFrame([parsed])
            st.session_state.results_status  = True
            st.session_state.finalise_details = False
            st.rerun()

        except requests.exceptions.Timeout:
            st.error(
                "❌ The request to the document server timed out. "
                "Invoice data was saved — open the invoice in Manage Invoices to retry."
            )
        except Exception as e:
            st.error(f"❌ An unexpected error occurred: {e}")
            print(f"[_save_and_regenerate_inv] error: {e}")

    def update_inv_payment(self, inv, action_key):
        """Inline payment capture form — records a new payment against the invoice."""
        inv_numb    = inv.get("inv_numb")
        total       = float(inv.get("total_amount", 0) or 0)
        paid_so_far = float(inv.get("paid_amount", 0) or 0)
        outstanding = float(inv.get("out_amount", 0) or 0)

        st.markdown(
            f"<p style='font-weight:700; color:#2563eb; margin-bottom:4px;'>"
            f"💳 Record Payment — Invoice #{inv_numb}</p>",
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            m1, m2, m3 = st.columns(3)
            with m1: st.metric("Total", f"R {total:,.2f}")
            with m2: st.metric("Paid So Far", f"R {paid_so_far:,.2f}")
            with m3: st.metric("Outstanding", f"R {outstanding:,.2f}")

            new_payment = st.number_input(
                "New Payment Amount (R)",
                min_value=0.00,
                max_value=float(outstanding),
                format="%.2f",
                key=f"new_payment_{inv_numb}",
            )

            if new_payment > 0:
                new_paid        = paid_so_far + new_payment
                new_outstanding = max(total - new_paid, 0)
                st.markdown(
                    f"<p style='color:#6b7280; font-size:0.88rem;'>"
                    f"After this payment: Paid = <b>R {new_paid:,.2f}</b> "
                    f"· Outstanding = <b>R {new_outstanding:,.2f}</b></p>",
                    unsafe_allow_html=True,
                )

            save_col, cancel_col = st.columns(2)
            with save_col:
                if st.button("💾 Save Payment", key=f"save_pmt_{inv_numb}", type="primary", width='stretch'):
                    if new_payment <= 0:
                        st.warning("Please enter a payment amount greater than R 0.")
                    else:
                        new_paid        = paid_so_far + new_payment
                        new_outstanding = max(total - new_paid, 0)
                        new_status      = "complete" if new_outstanding == 0 else "inprogress"
                        try:
                            with st.spinner("Saving payment..."):
                                supabase.table("InvoiceSummary").update({
                                    "paid_amount": new_paid,
                                    "out_amount":  new_outstanding,
                                    "inv_status":  new_status,
                                }).eq("inv_numb", inv_numb).execute()
                            st.success(f"✅ Payment of R {new_payment:,.2f} recorded.")
                            self.update_database()
                            st.session_state.pop(action_key, None)
                            st.rerun()
                        except Exception as e:
                            st.error(f"Failed to save payment: {e}")
                            print(f"[update_inv_payment] error: {e}")
            with cancel_col:
                if st.button("✖ Cancel", key=f"cancel_pmt_{inv_numb}", width='stretch'):
                    st.session_state.pop(action_key, None)
                    st.rerun()

    def clone_inv(self, inv):
        """Duplicate an invoice to a new invoice number and insert as a fresh draft."""
        src_numb = inv.get("inv_numb")
        details  = st.session_state.get("_inv_details_idx", {}).get(src_numb, {})
        items    = st.session_state.get("_items_idx", {}).get(src_numb, [])
        totals   = st.session_state.get("_inv_totals_idx", {}).get(src_numb, {})

        try:
            with st.spinner("📋 Cloning invoice..."):
                # Get a fresh invoice number from the generator
                new_gen = supabase.table("invGenerator").insert({"status": "used"}).execute()
                if not new_gen.data:
                    st.error("Could not generate a new invoice number.")
                    return
                new_gen_id  = new_gen.data[0]["gen_id"]
                cust_group  = details.get("cust_group", "")
                # Build the new invoice number in the same format
                new_inv_numb = int(f"{st.session_state.customer_category[0].get('starting_number', 1)}"
                                   f"{date.today().year}{new_gen_id}") \
                    if st.session_state.customer_category else int(f"{date.today().year}{new_gen_id}")

                # Clone InvoiceDetails
                new_details = {k: v for k, v in details.items()
                               if k not in ("inv_numb",)}
                new_details["inv_numb"]   = new_inv_numb
                new_details["inv_date"]   = date.today().isoformat()
                new_details["inv_duedate"]= (date.today() + timedelta(days=30)).isoformat()
                supabase.table("InvoiceDetails").insert(new_details).execute()

                # Clone Items
                new_items = []
                for item in items:
                    new_item = {k: v for k, v in item.items()
                                if k not in ("item_id", "inv_numb")}
                    new_item["inv_numb"] = new_inv_numb
                    new_items.append(new_item)
                if new_items:
                    supabase.table("Items").insert(new_items).execute()

                # Clone Totals
                new_totals = {k: v for k, v in totals.items()
                              if k not in ("inv_numb",)}
                new_totals["inv_numb"] = new_inv_numb
                supabase.table("Totals").insert(new_totals).execute()

                # Create a fresh QouteSummary entry for the clone (status=Waiting)
                src_qout = st.session_state.get("_qout_summary_idx", {}).get(src_numb, {})
                new_qout = {k: v for k, v in src_qout.items()
                            if k not in ("inv_numb", "qoute_pdf", "qoute_doc")}
                new_qout["inv_numb"]      = new_inv_numb
                new_qout["status"]        = "Waiting"
                new_qout["payed_amount"]  = 0
                new_qout["oust_amount"]   = totals.get("total_balance", 0)
                new_qout["qoute_pdf"]     = ""
                new_qout["qoute_doc"]     = ""
                supabase.table("QouteSummary").insert(new_qout).execute()

            st.success(f"✅ Invoice cloned as new draft #{new_inv_numb}.")
            self.update_database()
            st.rerun()
        except Exception as e:
            st.error(f"Clone failed: {e}")
            print(f"[clone_inv] error: {e}")

    def delete_inv(self, inv):
        supabase.table("InvoiceDetails").delete().eq("inv_numb", inv.get("inv_numb")).execute()
        supabase.table("InvoiceSummary").delete().eq("inv_numb", inv.get("inv_numb")).execute()
        self.update_database()
        self.close_inv()
        st.rerun()

    def fin_inv_conv(self):
        qm = Qoute_Manager()
        qm.fin_inv_conv()

    def mark_as_incomplete(self, inv):
        respond = (
            supabase.table("InvoiceSummary")
            .update({"inv_status": "inprogress"})
            .eq("inv_numb", inv.get("inv_numb"))
            .execute()
        )
        if respond.data:
            self.update_database()
            self.close_inv()
            st.rerun()

    # ------------------------------------------------------------------
    # Summary table view
    # ------------------------------------------------------------------

    def show_inv_tables(self):
        # Exclude completed invoices from the summary list view
        active_invoices = [i for i in st.session_state.invoice_summary
                           if str(i.get('inv_status', '')).lower() != 'complete']
        inv_df = pd.DataFrame(active_invoices)
        if inv_df.empty:
            st.info("No active invoices found.")
            return
        inv_df = inv_df.drop(columns=[c for c in ["inv_id", "inv_doc"] if c in inv_df.columns])

        inv_df["total_amount"] = inv_df["total_amount"].apply(fmt_currency)
        inv_df["paid_amount"]  = inv_df["paid_amount"].apply(fmt_currency)
        inv_df["out_amount"]   = inv_df["out_amount"].apply(fmt_currency)
        inv_df["inv_date"]     = pd.to_datetime(inv_df["inv_date"], errors="coerce").dt.strftime("%d %b %Y")

        st.dataframe(
            inv_df,
            hide_index=True,
            width="stretch",      # replaces deprecated width='stretch'
            column_config={
                "inv_numb":     st.column_config.TextColumn("Inv Number"),
                "inv_to":       st.column_config.TextColumn("Invoiced To"),
                "total_amount": st.column_config.TextColumn("Total (R)"),
                "paid_amount":  st.column_config.TextColumn("Paid (R)"),
                "out_amount":   st.column_config.TextColumn("Outstanding (R)"),
                "inv_date":     st.column_config.TextColumn("Date"),
                "inv_status":   st.column_config.TextColumn("Status"),
                "inv_name":     st.column_config.TextColumn("Invoice Name"),
                "inv_pdf":      st.column_config.LinkColumn("Invoice", display_text="View Invoice"),
            },
        )

    def list_inv(self):
        hdr_col, refresh_col = st.columns([5, 1])
        with hdr_col:
            st.title("🧾 Invoices")
        with refresh_col:
            st.write("")
            if st.button("🔄 Refresh", width='stretch', key="inv_list_refresh"):
                self.update_database()
                st.rerun()

        if st.session_state.invoice_summary:
            self._render_stats()
            self.show_inv_tables()
        else:
            st.info("No invoices found.")
