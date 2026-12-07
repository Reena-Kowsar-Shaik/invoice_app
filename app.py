from __future__ import annotations

import json
import os
from dotenv import load_dotenv
import pandas as pd
import streamlit as st

from invoice_triage.extractor import extract_invoice
from invoice_triage.ledger import LedgerStore
from invoice_triage.models import ExtractedInvoice, LedgerStatus, LineItem
from invoice_triage.normalize import format_money
from invoice_triage.pdf_preview import render_document_pages
from invoice_triage.samples import SAMPLE_DEFINITIONS, SAMPLES_DIR
from invoice_triage.validator import validate_invoice

load_dotenv()

st.set_page_config(
    page_title="Council AP Invoice Triage",
    page_icon="🏛️",
    layout="wide",
)


def get_secret_api_key() -> str:
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


@st.cache_resource
def get_ledger_store() -> LedgerStore:
    return LedgerStore()


def guess_mime_type(file_name: str, reported_type: str | None = None) -> str:
    if reported_type and reported_type in {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/webp",
    }:
        return reported_type
    lower = file_name.lower()
    if lower.endswith(".pdf"):
        return "application/pdf"
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


def load_into_workspace(
    *,
    file_bytes: bytes,
    file_name: str,
    mime_type: str,
    api_key: str,
    prefer_sample_replay: bool,
) -> None:
    extracted, mode, model, file_hash = extract_invoice(
        file_bytes=file_bytes,
        file_name=file_name,
        mime_type=mime_type,
        api_key=api_key,
        prefer_sample_replay=prefer_sample_replay,
    )
    st.session_state["doc_bytes"] = file_bytes
    st.session_state["doc_name"] = file_name
    st.session_state["doc_mime"] = mime_type
    st.session_state["file_hash"] = file_hash
    st.session_state["extraction_mode"] = mode
    st.session_state["model_name"] = model
    st.session_state["invoice"] = extracted
    st.session_state["rotation_deg"] = 0
    st.session_state["last_error"] = ""


def confidence_tag(score: float) -> str:
    pct = round(score * 100)
    if pct >= 80:
        return f"{pct}%"
    return f"{pct}% ⚠️ Verify"


def main() -> None:
    ledger = get_ledger_store()

    # Sidebar settings
    with st.sidebar:
        st.header("🏛️ Westbrook Council AP")
        st.caption("AI Extraction + Deterministic Controls")

        server_key = get_secret_api_key()
        user_key = st.text_input(
            "Gemini API Key (optional)",
            type="password",
            placeholder="Using server key" if server_key else "Paste AIza... for custom files",
            help="Built-in 6 sample invoices work without a key. Add a free Google AI Studio key to extract custom PDFs or scans.",
        )
        effective_key = user_key.strip() or server_key
        prefer_sample_replay = st.checkbox(
            "Use Sample Replay for built-in samples",
            value=not bool(effective_key),
            help="Deterministic replay of the 6 test cases (great for offline testing).",
        )

        st.divider()
        clerk_name = st.text_input("Reviewed By", value="R. Singh (AP Clerk)")
        high_value_limit = st.number_input(
            "Senior Sign-off Threshold (£)",
            min_value=500.0,
            max_value=100000.0,
            value=5000.0,
            step=500.0,
        )

        st.divider()
        records = ledger.list_records()
        st.metric("Ledger Records", len(records))
        if st.button("Reset Demo Ledger", width="stretch"):
            ledger.reset()
            st.toast("Payment ledger reset to 4 historical records.")
            st.rerun()

    st.title("The Invoice That Almost Got Paid")
    st.caption(
        "Upload a supplier invoice (PDF or scan) to extract structured fields, verify arithmetic & PO policy, and stop duplicate payments."
    )

    tab_review, tab_ledger = st.tabs(
        ["🔍 Invoice Review Workspace", f"📒 Payment Ledger ({len(records)})"]
    )

    with tab_ledger:
        st.subheader("Council Accounts Payable Ledger")
        st.write(
            "Every uploaded invoice is checked against these records using file SHA-256 hash, "
            "normalized invoice number, and vendor + amount + date proximity."
        )
        df_ledger = pd.DataFrame(
            [
                {
                    "Status": r.status.upper(),
                    "Vendor": r.vendor_name,
                    "Invoice #": r.invoice_number,
                    "PO #": r.po_number or "—",
                    "Invoice Date": r.invoice_date or "—",
                    "Total": format_money(r.total, r.currency),
                    "Reviewed By": r.reviewed_by,
                    "Notes": r.notes,
                }
                for r in records
            ]
        )
        st.dataframe(df_ledger, width="stretch", hide_index=True)

    with tab_review:
        # Upload + Sample Picker
        up_col, sample_col = st.columns([1, 2], gap="large")

        with up_col:
            st.subheader("1. Upload Invoice")
            uploaded = st.file_uploader(
                "PDF, PNG, JPG, or WebP",
                type=["pdf", "png", "jpg", "jpeg", "webp"],
                label_visibility="collapsed",
            )
            if uploaded is not None:
                raw_bytes = uploaded.getvalue()
                if st.button(
                    f"Extract '{uploaded.name}'",
                    type="primary",
                    width="stretch",
                ):
                    try:
                        with st.spinner("Extracting and running AP controls..."):
                            load_into_workspace(
                                file_bytes=raw_bytes,
                                file_name=uploaded.name,
                                mime_type=guess_mime_type(uploaded.name, uploaded.type),
                                api_key=effective_key,
                                prefer_sample_replay=prefer_sample_replay,
                            )
                        st.rerun()
                    except Exception as exc:
                        st.session_state["last_error"] = str(exc)

        with sample_col:
            st.subheader("Or Load a Council Test Invoice (Clean & Messy)")
            cols = st.columns(3)
            for idx, sample in enumerate(SAMPLE_DEFINITIONS):
                badge = {"safe": "🟢", "review": "🟡", "hold": "🔴"}[
                    sample.expected_triage
                ]
                with cols[idx % 3]:
                    if st.button(
                        f"{badge} {sample.title}",
                        key=f"sample-{sample.id}",
                        help=sample.subtitle,
                        width="stretch",
                    ):
                        sample_bytes = (SAMPLES_DIR / sample.file_name).read_bytes()
                        try:
                            with st.spinner(f"Processing {sample.file_name}..."):
                                load_into_workspace(
                                    file_bytes=sample_bytes,
                                    file_name=sample.file_name,
                                    mime_type=sample.mime_type,
                                    api_key=effective_key,
                                    prefer_sample_replay=prefer_sample_replay,
                                )
                            st.rerun()
                        except Exception as exc:
                            st.session_state["last_error"] = str(exc)

        if st.session_state.get("last_error"):
            st.error(st.session_state["last_error"])

        invoice: ExtractedInvoice | None = st.session_state.get("invoice")
        if invoice is None:
            st.info(
                "Select one of the 6 test invoices above (try **02 · GreenLeaf Grounds** for duplicate blocking "
                "or **03 · Severn Valley Plumbing** for a noisy scan) or upload your own PDF/image."
            )
            return

        st.divider()

        # Split Workspace: Document Preview (left) vs Trust Triage + Editable Fields (right)
        left_col, right_col = st.columns([5, 7], gap="large")

        with left_col:
            st.subheader(f"Source Document: `{st.session_state['doc_name']}`")
            rot_cols = st.columns([1, 1, 2])
            with rot_cols[0]:
                if st.button("↺ Rotate -2°", help="Deskew tilted scan"):
                    st.session_state["rotation_deg"] = (
                        st.session_state.get("rotation_deg", 0) - 2
                    )
            with rot_cols[1]:
                if st.button("↻ Rotate +90°"):
                    st.session_state["rotation_deg"] = (
                        st.session_state.get("rotation_deg", 0) + 90
                    )
            with rot_cols[2]:
                st.caption(
                    f"Mode: `{st.session_state['extraction_mode']}` · "
                    f"SHA-256: `{st.session_state['file_hash'][:12]}…`"
                )

            pages = render_document_pages(
                st.session_state["doc_bytes"],
                st.session_state["doc_mime"],
                rotate_deg=st.session_state.get("rotation_deg", 0),
            )
            for idx, page_img in enumerate(pages, start=1):
                st.image(
                    page_img,
                    caption=f"Page {idx} of {len(pages)}",
                    width="stretch",
                )

            with st.expander("AI Evidence & Raw Extracted JSON"):
                for ev in invoice.evidence:
                    st.markdown(f"- {ev}")
                st.json(invoice.model_dump())

        with right_col:
            # Run deterministic validation on current (possibly clerk-edited) invoice
            checks, duplicates, triage_status, summary_reason = validate_invoice(
                invoice,
                records,
                file_hash=st.session_state["file_hash"],
                high_value_threshold=float(high_value_limit),
            )

            # Triage Banner
            if triage_status == "safe":
                st.success(f"🟢 **SAFE TO APPROVE** — {summary_reason}")
            elif triage_status == "review":
                st.warning(f"🟡 **NEEDS HUMAN REVIEW** — {summary_reason}")
            else:
                st.error(f"🔴 **HOLD / DO NOT PAY** — {summary_reason}")

            # Duplicate Comparison Box
            if duplicates:
                with st.container(border=True):
                    st.markdown("#### 🚨 Duplicate Payment Protection")
                    for dup in duplicates:
                        rec = dup.matched_record
                        st.markdown(
                            f"**{round(dup.confidence * 100)}% match** — {dup.reason}"
                        )
                        c1, c2, c3, c4 = st.columns(4)
                        c1.metric("Ledger Inv #", rec.invoice_number)
                        c2.metric("Status", rec.status.upper())
                        c3.metric("Amount", format_money(rec.total, rec.currency))
                        c4.metric("Handled By", rec.reviewed_by)

            # Verification Controls List
            with st.expander(
                f"Automated Verification Checks ({len(checks)})", expanded=True
            ):
                for chk in checks:
                    icon = {"critical": "🔴", "warning": "🟡", "info": "🟢"}[
                        chk.severity
                    ]
                    st.markdown(
                        f"{icon} **{chk.title}** (`{chk.code}`)  \n"
                        f"<span style='color:#475569;font-size:0.88em'>{chk.detail}</span>",
                        unsafe_allow_html=True,
                    )

            # Editable Structured Fields
            st.subheader("Structured Fields (Editable — Live Re-validation)")
            doc_key = st.session_state["file_hash"][:10]
            conf = invoice.confidence

            f1, f2 = st.columns(2)
            with f1:
                vendor_name = st.text_input(
                    f"Vendor Name ({confidence_tag(conf.vendor_name)})",
                    value=invoice.vendor_name,
                    key=f"vendor-{doc_key}",
                )
                invoice_number = st.text_input(
                    f"Invoice Number ({confidence_tag(conf.invoice_number)})",
                    value=invoice.invoice_number,
                    key=f"invno-{doc_key}",
                )
                raw_inv_hint = (
                    f" [raw: {invoice.raw_invoice_date}]"
                    if invoice.raw_invoice_date
                    and invoice.raw_invoice_date != invoice.invoice_date
                    else ""
                )
                invoice_date = st.text_input(
                    f"Invoice Date ({confidence_tag(conf.invoice_date)}){raw_inv_hint}",
                    value=invoice.invoice_date,
                    key=f"invdate-{doc_key}",
                )
                vendor_vat_id = st.text_input(
                    "VAT / Tax ID",
                    value=invoice.vendor_vat_id,
                    key=f"vatid-{doc_key}",
                )

            with f2:
                currency = st.text_input(
                    f"Currency ({confidence_tag(conf.currency)})",
                    value=invoice.currency,
                    key=f"curr-{doc_key}",
                ).upper()
                po_number = st.text_input(
                    f"Purchase Order / PO # ({confidence_tag(conf.po_number)})",
                    value=invoice.po_number,
                    placeholder="Missing — enter PO or flag",
                    key=f"pono-{doc_key}",
                )
                due_date = st.text_input(
                    f"Due Date ({confidence_tag(conf.due_date)})",
                    value=invoice.due_date,
                    key=f"duedate-{doc_key}",
                )
                t_cols = st.columns(3)
                subtotal = t_cols[0].number_input(
                    f"Subtotal ({confidence_tag(conf.subtotal)})",
                    value=float(invoice.subtotal),
                    step=0.01,
                    key=f"sub-{doc_key}",
                )
                tax_amount = t_cols[1].number_input(
                    f"VAT / Tax ({confidence_tag(conf.tax_amount)})",
                    value=float(invoice.tax_amount),
                    step=0.01,
                    key=f"tax-{doc_key}",
                )
                total = t_cols[2].number_input(
                    f"Total ({confidence_tag(conf.total)})",
                    value=float(invoice.total),
                    step=0.01,
                    key=f"tot-{doc_key}",
                )

            # Editable Line Items Table
            st.markdown("**Line Items**")
            items_df = pd.DataFrame(
                [
                    {
                        "Description": item.description,
                        "Qty": item.quantity,
                        "Unit Price": item.unit_price,
                        "Amount": item.line_total,
                        "Confidence": f"{round(item.confidence * 100)}%",
                    }
                    for item in invoice.line_items
                ]
            )
            edited_df = st.data_editor(
                items_df,
                num_rows="dynamic",
                width="stretch",
                hide_index=True,
                key=f"lines-{doc_key}",
                disabled=["Confidence"],
            )

            # Sync edits back into session invoice
            updated_items: list[LineItem] = []
            for idx, row in edited_df.iterrows():
                orig_conf = (
                    invoice.line_items[idx].confidence
                    if idx < len(invoice.line_items)
                    else 1.0
                )
                orig_note = (
                    invoice.line_items[idx].note
                    if idx < len(invoice.line_items)
                    else ""
                )
                updated_items.append(
                    LineItem(
                        id=f"li-{idx + 1}",
                        description=str(row.get("Description", "") or ""),
                        quantity=float(row.get("Qty", 0) or 0),
                        unit_price=float(row.get("Unit Price", 0) or 0),
                        line_total=float(row.get("Amount", 0) or 0),
                        confidence=orig_conf,
                        note=orig_note,
                    )
                )

            updated_invoice = invoice.model_copy(
                update={
                    "vendor_name": vendor_name,
                    "vendor_vat_id": vendor_vat_id,
                    "invoice_number": invoice_number,
                    "po_number": po_number,
                    "invoice_date": invoice_date,
                    "due_date": due_date,
                    "currency": currency,
                    "subtotal": float(subtotal),
                    "tax_amount": float(tax_amount),
                    "total": float(total),
                    "line_items": updated_items,
                }
            )
            if updated_invoice != invoice:
                st.session_state["invoice"] = updated_invoice
                st.rerun()

            # Clerk Decision Bar
            st.subheader("Clerk Decision & Audit Log")
            decision_note = st.text_input(
                "Audit Note (optional)",
                placeholder="e.g. Budget holder confirmed verbal PO / supplier contacted for credit note",
                key=f"note-{doc_key}",
            )

            override_ok = True
            if triage_status == "hold":
                override_ok = st.checkbox(
                    "I confirm a senior finance officer authorized overriding this HOLD blocker.",
                    value=False,
                    key=f"override-{doc_key}",
                )

            b1, b2, b3, b4 = st.columns(4)

            def save_decision(status: LedgerStatus) -> None:
                ledger.add_record(
                    file_hash=st.session_state["file_hash"],
                    file_name=st.session_state["doc_name"],
                    vendor_name=updated_invoice.vendor_name,
                    invoice_number=updated_invoice.invoice_number,
                    po_number=updated_invoice.po_number,
                    invoice_date=updated_invoice.invoice_date,
                    due_date=updated_invoice.due_date,
                    currency=updated_invoice.currency,
                    total=updated_invoice.total,
                    status=status,
                    reviewed_by=clerk_name,
                    notes=decision_note or summary_reason,
                    triage_status=triage_status,
                )
                st.toast(
                    f"Saved {updated_invoice.invoice_number} as {status.upper()} in council ledger."
                )
                st.rerun()

            if b1.button(
                "✅ Approve",
                type="primary" if triage_status == "safe" else "secondary",
                disabled=(triage_status == "hold" and not override_ok),
                width="stretch",
            ):
                save_decision("approved")

            if b2.button("🟡 Flag for Review", width="stretch"):
                save_decision("review")

            if b3.button("🛑 Reject / Return", width="stretch"):
                save_decision("rejected")

            export_payload = json.dumps(
                {
                    "triage_status": triage_status,
                    "summary": summary_reason,
                    "file_hash": st.session_state["file_hash"],
                    "invoice": updated_invoice.model_dump(),
                    "checks": [c.model_dump() for c in checks],
                },
                indent=2,
            )
            b4.download_button(
                "⬇ Export JSON",
                data=export_payload,
                file_name=f"{updated_invoice.invoice_number or 'invoice'}-verified.json",
                mime="application/json",
                width="stretch",
            )


if __name__ == "__main__":
    main()
