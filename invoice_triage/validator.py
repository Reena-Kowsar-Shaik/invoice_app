from __future__ import annotations

from datetime import date

from .models import (
    DuplicateMatch,
    ExtractedInvoice,
    LedgerRecord,
    TriageStatus,
    ValidationCheck,
)
from .normalize import (
    days_between_iso,
    format_money,
    is_ambiguous_slash_date,
    normalize_invoice_number,
    normalize_vendor,
    round_money,
)

LINE_TOLERANCE = 0.02
LOW_CONFIDENCE_THRESHOLD = 0.80
DEFAULT_HIGH_VALUE_THRESHOLD = 5000.0


def detect_duplicates(
    invoice: ExtractedInvoice,
    ledger: list[LedgerRecord],
    file_hash: str = "",
) -> list[DuplicateMatch]:
    """Compare incoming invoice against existing ledger records to stop double payments."""
    matches: list[DuplicateMatch] = []
    seen_ids: set[str] = set()

    norm_vendor = normalize_vendor(invoice.vendor_name)
    norm_inv = normalize_invoice_number(invoice.invoice_number)

    for rec in ledger:
        if rec.status == "rejected":
            continue

        if file_hash and rec.file_hash and rec.file_hash == file_hash:
            seen_ids.add(rec.id)
            matches.append(
                DuplicateMatch(
                    match_type="exact_file",
                    confidence=1.0,
                    reason=(
                        f"Identical file (SHA-256 match) already processed as "
                        f"{rec.invoice_number} ({rec.status.upper()})."
                    ),
                    matched_record=rec,
                )
            )
            continue

        rec_vendor = rec.vendor_normalized or normalize_vendor(rec.vendor_name)
        rec_inv = rec.invoice_number_normalized or normalize_invoice_number(
            rec.invoice_number
        )

        same_vendor = bool(
            norm_vendor
            and rec_vendor
            and (
                norm_vendor == rec_vendor
                or norm_vendor in rec_vendor
                or rec_vendor in norm_vendor
            )
        )

        # Exact invoice number + vendor match
        if (
            same_vendor
            and norm_inv
            and invoice.invoice_number.strip().upper() == rec.invoice_number.strip().upper()
        ):
            seen_ids.add(rec.id)
            paid_note = f" (paid {rec.paid_at[:10]})" if rec.paid_at else ""
            matches.append(
                DuplicateMatch(
                    match_type="exact_invoice",
                    confidence=0.99,
                    reason=(
                        f"Exact invoice number {rec.invoice_number} for {rec.vendor_name} "
                        f"is already {rec.status.upper()}{paid_note}."
                    ),
                    matched_record=rec,
                )
            )
            continue

        # Normalized invoice number match (e.g. 'INV 2026/0418' vs 'INV-2026-0418')
        if same_vendor and len(norm_inv) >= 3 and norm_inv == rec_inv:
            seen_ids.add(rec.id)
            paid_note = f" (paid {rec.paid_at[:10]})" if rec.paid_at else ""
            matches.append(
                DuplicateMatch(
                    match_type="normalized_invoice",
                    confidence=0.96,
                    reason=(
                        f'Invoice # "{invoice.invoice_number}" normalizes to '
                        f'"{rec.invoice_number}" from {rec.vendor_name}, which is already '
                        f"{rec.status.upper()}{paid_note}."
                    ),
                    matched_record=rec,
                )
            )
            continue

        # Probable duplicate: same vendor + exact total + invoice date within 7 days
        amount_matches = (
            abs(round_money(invoice.total) - round_money(rec.total)) <= 0.01
        )
        date_gap = (
            days_between_iso(rec.invoice_date, invoice.invoice_date)
            if invoice.invoice_date and rec.invoice_date
            else None
        )
        if (
            rec.id not in seen_ids
            and same_vendor
            and amount_matches
            and invoice.total > 0
            and date_gap is not None
            and abs(date_gap) <= 7
        ):
            seen_ids.add(rec.id)
            matches.append(
                DuplicateMatch(
                    match_type="probable_amount_date",
                    confidence=0.82,
                    reason=(
                        f"Same vendor ({rec.vendor_name}), exact total "
                        f"({format_money(rec.total, rec.currency)}), and invoice date within "
                        f"{abs(date_gap)} day(s) of {rec.invoice_number}."
                    ),
                    matched_record=rec,
                )
            )

    matches.sort(key=lambda m: m.confidence, reverse=True)
    return matches


def validate_invoice(
    invoice: ExtractedInvoice,
    ledger: list[LedgerRecord],
    *,
    file_hash: str = "",
    reference_date_iso: str | None = None,
    high_value_threshold: float = DEFAULT_HIGH_VALUE_THRESHOLD,
) -> tuple[list[ValidationCheck], list[DuplicateMatch], TriageStatus, str]:
    """Run all deterministic accounts-payable controls and assign Safe / Review / Hold triage."""
    checks: list[ValidationCheck] = []
    duplicates = detect_duplicates(invoice, ledger, file_hash=file_hash)
    ref_iso = reference_date_iso or date.today().isoformat()

    # 1. Duplicate protection
    for dup in duplicates:
        is_probable = dup.match_type == "probable_amount_date"
        checks.append(
            ValidationCheck(
                id=f"dup-{dup.matched_record.id}",
                code="PROBABLE_DUPLICATE" if is_probable else "DUPLICATE_INVOICE",
                title=(
                    "Potential duplicate invoice (vendor, amount & date match)"
                    if is_probable
                    else "Duplicate invoice detected — already in council ledger"
                ),
                detail=dup.reason,
                severity="warning" if is_probable else "critical",
                field="invoice_number",
            )
        )

    # 2. Required fields
    if not invoice.vendor_name.strip():
        checks.append(
            ValidationCheck(
                id="req-vendor",
                code="MISSING_VENDOR",
                title="Missing vendor name",
                detail="Supplier name could not be extracted reliably.",
                severity="critical",
                field="vendor_name",
            )
        )

    if not invoice.invoice_number.strip():
        checks.append(
            ValidationCheck(
                id="req-inv-no",
                code="MISSING_INVOICE_NUMBER",
                title="Missing invoice number",
                detail="Cannot safely guard against double payment without an invoice number.",
                severity="critical",
                field="invoice_number",
            )
        )

    if invoice.total <= 0:
        checks.append(
            ValidationCheck(
                id="req-total",
                code="INVALID_TOTAL",
                title="Missing or non-positive invoice total",
                detail="Invoice total must be positive (route net credits to credit-note workflow).",
                severity="critical",
                field="total",
            )
        )

    # 3. Council Purchase Order policy
    if not invoice.po_number.strip():
        checks.append(
            ValidationCheck(
                id="po-missing",
                code="MISSING_PO",
                title="No Purchase Order (PO) reference",
                detail="Council AP policy requires a PO number or budget-holder exception sign-off before payment.",
                severity="warning",
                field="po_number",
            )
        )

    # 4. Line-item & total arithmetic reconciliation
    if not invoice.line_items:
        checks.append(
            ValidationCheck(
                id="lines-empty",
                code="NO_LINE_ITEMS",
                title="No line items extracted",
                detail="Verify itemized charges directly against the document before approving.",
                severity="warning",
                field="line_items",
            )
        )
    else:
        computed_subtotal = 0.0
        for item in invoice.line_items:
            expected_line = round_money(item.quantity * item.unit_price)
            actual_line = round_money(item.line_total)
            computed_subtotal += actual_line

            if abs(expected_line - actual_line) > LINE_TOLERANCE:
                checks.append(
                    ValidationCheck(
                        id=f"line-math-{item.id}",
                        code="LINE_MATH_MISMATCH",
                        title=f'Line item arithmetic mismatch: "{item.description[:42]}"',
                        detail=(
                            f"{item.quantity} x {format_money(item.unit_price, invoice.currency)} = "
                            f"{format_money(expected_line, invoice.currency)}, but invoice lists "
                            f"{format_money(actual_line, invoice.currency)}."
                        ),
                        severity="critical",
                        field="line_items",
                    )
                )

            if item.confidence < LOW_CONFIDENCE_THRESHOLD:
                checks.append(
                    ValidationCheck(
                        id=f"line-conf-{item.id}",
                        code="LOW_CONFIDENCE_LINE",
                        title=f"Low OCR confidence on line item ({round(item.confidence * 100)}%)",
                        detail=f'"{item.description}" came from a degraded/smudged area — verify against the scan.',
                        severity="warning",
                        field="line_items",
                    )
                )

        computed_subtotal = round_money(computed_subtotal)
        if abs(computed_subtotal - round_money(invoice.subtotal)) > LINE_TOLERANCE:
            checks.append(
                ValidationCheck(
                    id="subtotal-mismatch",
                    code="SUBTOTAL_MISMATCH",
                    title="Line items do not sum to stated subtotal",
                    detail=(
                        f"Line items sum to {format_money(computed_subtotal, invoice.currency)}, "
                        f"whereas stated subtotal is {format_money(invoice.subtotal, invoice.currency)}."
                    ),
                    severity="critical",
                    field="subtotal",
                )
            )

    expected_total = round_money(invoice.subtotal + invoice.tax_amount)
    actual_total = round_money(invoice.total)
    diff = round_money(actual_total - expected_total)
    if abs(diff) > LINE_TOLERANCE:
        checks.append(
            ValidationCheck(
                id="total-mismatch",
                code="TOTAL_MISMATCH",
                title="Subtotal + tax does not equal invoice total",
                detail=(
                    f"{format_money(invoice.subtotal, invoice.currency)} + "
                    f"{format_money(invoice.tax_amount, invoice.currency)} = "
                    f"{format_money(expected_total, invoice.currency)}, but printed total is "
                    f"{format_money(actual_total, invoice.currency)} (difference of "
                    f"{format_money(abs(diff), invoice.currency)})."
                ),
                severity="critical",
                field="total",
            )
        )

    # 5. VAT sanity check
    if (
        invoice.currency.upper() == "GBP"
        and invoice.tax_amount == 0
        and invoice.subtotal >= 100
        and not invoice.vendor_vat_id.strip()
    ):
        checks.append(
            ValidationCheck(
                id="zero-vat-check",
                code="ZERO_TAX_NO_VAT_ID",
                title="Zero VAT charged and no VAT registration shown",
                detail="Confirm supplier is below the VAT threshold or exempt before posting as zero-rated.",
                severity="warning",
                field="tax_amount",
            )
        )

    # 6. Date sanity & ambiguity checks
    if not invoice.invoice_date.strip():
        checks.append(
            ValidationCheck(
                id="date-missing",
                code="MISSING_DATE",
                title="Missing or unparseable invoice date",
                detail="Check the invoice date manually on the document.",
                severity="warning",
                field="invoice_date",
            )
        )
    else:
        age_days = days_between_iso(invoice.invoice_date, ref_iso)
        if age_days is not None and age_days < -3:
            checks.append(
                ValidationCheck(
                    id="date-future",
                    code="FUTURE_INVOICE_DATE",
                    title="Invoice date is in the future",
                    detail=f"Invoice date {invoice.invoice_date} is {abs(age_days)} days ahead of {ref_iso}.",
                    severity="warning",
                    field="invoice_date",
                )
            )
        elif age_days is not None and age_days > 90:
            checks.append(
                ValidationCheck(
                    id="date-stale",
                    code="STALE_INVOICE",
                    title=f"Aged invoice ({age_days} days old)",
                    detail=f"Dated {invoice.invoice_date} ({age_days} days ago). Confirm it was not settled in a prior period.",
                    severity="warning",
                    field="invoice_date",
                )
            )

        if invoice.due_date.strip():
            term_days = days_between_iso(invoice.invoice_date, invoice.due_date)
            if term_days is not None and term_days < 0:
                checks.append(
                    ValidationCheck(
                        id="due-before-issue",
                        code="DUE_BEFORE_INVOICE_DATE",
                        title="Due date precedes invoice date",
                        detail=f"Due date ({invoice.due_date}) is earlier than invoice date ({invoice.invoice_date}).",
                        severity="critical",
                        field="due_date",
                    )
                )

    if is_ambiguous_slash_date(invoice.raw_invoice_date) or is_ambiguous_slash_date(
        invoice.raw_due_date
    ):
        shown = invoice.raw_invoice_date or invoice.raw_due_date
        checks.append(
            ValidationCheck(
                id="date-ambiguous",
                code="AMBIGUOUS_DATE_FORMAT",
                title="Ambiguous numeric date format (DD/MM vs MM/DD)",
                detail=f'Document shows "{shown}". Confirm day/month ordering against supplier locale.',
                severity="warning",
                field="invoice_date",
            )
        )

    # 7. Core extraction confidence thresholds
    conf_fields = [
        ("vendor_name", "Vendor Name"),
        ("invoice_number", "Invoice Number"),
        ("invoice_date", "Invoice Date"),
        ("subtotal", "Subtotal"),
        ("tax_amount", "Tax / VAT"),
        ("total", "Total Amount"),
    ]
    for key, label in conf_fields:
        score = getattr(invoice.confidence, key, 1.0)
        if score < LOW_CONFIDENCE_THRESHOLD:
            checks.append(
                ValidationCheck(
                    id=f"conf-{key}",
                    code="LOW_FIELD_CONFIDENCE",
                    title=f"Low extraction confidence on {label} ({round(score * 100)}%)",
                    detail=f"Scan quality or layout made {label} uncertain. Verify directly against the document preview.",
                    severity="warning",
                    field=key,
                )
            )

    # 8. High-value governance threshold
    if invoice.total >= high_value_threshold:
        checks.append(
            ValidationCheck(
                id="high-value",
                code="HIGH_VALUE_APPROVAL",
                title=f"High-value invoice (>= {format_money(high_value_threshold, invoice.currency)})",
                detail="Exceeds standard clerk approval threshold; requires senior finance counter-sign.",
                severity="warning",
                field="total",
            )
        )

    critical_count = sum(1 for c in checks if c.severity == "critical")
    warning_count = sum(1 for c in checks if c.severity == "warning")

    if critical_count > 0:
        triage_status: TriageStatus = "hold"
        first_crit = next(c for c in checks if c.severity == "critical")
        summary = f"{critical_count} critical blocker{'s' if critical_count > 1 else ''}: {first_crit.title}."
    elif warning_count > 0:
        triage_status = "review"
        first_warn = next(c for c in checks if c.severity == "warning")
        summary = f"{warning_count} item{'s' if warning_count > 1 else ''} need human review: {first_warn.title}."
    else:
        triage_status = "safe"
        summary = (
            "All totals reconcile, dates are valid, extraction confidence is high, "
            "and no duplicate exists in the payment ledger."
        )
        checks.append(
            ValidationCheck(
                id="all-clear",
                code="ALL_CHECKS_PASSED",
                title="All automated controls passed",
                detail="Line items, subtotal, VAT, and total reconcile within £0.02 rounding tolerance; no ledger duplicates found.",
                severity="info",
            )
        )

    return checks, duplicates, triage_status, summary
