# Verification Log — 6 Test Invoices (Clean & Messy)

All 6 test invoices in `samples/` were generated with `scripts/generate_samples.py`, processed through `invoice_triage.extractor` + `invoice_triage.validator` against the seeded SQLite council ledger (`invoice_triage.ledger`), and verified both via `python -m unittest tests/test_verification.py` and interactively in the Streamlit UI.

---

## Summary Matrix

| # | Sample File | Condition / Messiness | Expected Triage | Actual Triage | Key Controls Triggered |
|---|---|---|---|---|---|
| 1 | `01_clean_it_services.pdf` | Clean digital PDF, valid PO, 3 line items, 20% VAT | `safe` | `safe` | `ALL_CHECKS_PASSED` |
| 2 | `02_duplicate_grounds_maintenance.pdf` | Re-issued copy of paid invoice (`INV 2026/0418` vs `INV-2026-0418`) | `hold` | `hold` | `DUPLICATE_INVOICE` (96% normalized match) |
| 3 | `03_messy_scan_plumbing.png` | Tilted (`2.6°`), noisy scan, smudge on inv # & line 2, verbal PO | `review` | `review` | `MISSING_PO`, `LOW_FIELD_CONFIDENCE`, `LOW_CONFIDENCE_LINE` |
| 4 | `04_math_error_stationery.pdf` | Printed total `£818.00` vs `£640 + £128 = £768.00` (£50 overcharge) | `hold` | `hold` | `TOTAL_MISMATCH` |
| 5 | `05_ambiguous_date_catering.png` | Skewed scan, `04/05/2026` vs `04/19/2026` MM/DD format, `£0` VAT, stale | `review` | `review` | `AMBIGUOUS_DATE_FORMAT`, `STALE_INVOICE`, `LOW_FIELD_CONFIDENCE`, `ZERO_TAX_NO_VAT_ID` |
| 6 | `06_discount_rounding_facilities.pdf` | Negative discount line (`-£60.00`) + 1p VAT rounding (`£227.998 -> £228.00`) | `safe` | `safe` | `ALL_CHECKS_PASSED` |

---

## Detailed Case Notes & What Got Caught / Refined

### 1. `01_clean_it_services.pdf` — Apex Civic IT Solutions Ltd
- **What we tested**: Baseline clean digital invoice (`INV-2026-1092`, `PO-CC-8821`, `£1,584.00`), plus **re-uploading the same file after approving it**.
- **Check result**: Initial upload passed all checks (`safe`). After clicking **Approve** in the workspace, re-uploading the exact same PDF immediately triggered `DUPLICATE_INVOICE` (`exact_file`, 100% SHA-256 match) and flipped triage to `hold`.
- **How checked**: Verified line math (`850 + 380 + 90 = 1320`, `1320 + 264 = 1584`) manually and via `test_reuploading_approved_invoice_triggers_exact_file_duplicate`.

### 2. `02_duplicate_grounds_maintenance.pdf` — GreenLeaf Grounds Maintenance Ltd
- **What we tested**: Exact scenario from the prompt (*"Last month one invoice was paid twice"*). The supplier re-sent invoice `INV-2026-0418` (`£1,450.00`, already paid `2026-11-18`) formatted slightly differently as `INV 2026/0418` with a footer `"RE-ISSUED COPY FOR ACCOUNTS"`.
- **What a naive string check got wrong**: A naive `==` comparison on `invoice_number` missed `INV 2026/0418` vs `INV-2026-0418`.
- **Fix & verification**: Added `normalize_invoice_number()` (strips punctuation/whitespace) and `normalize_vendor()` (strips corporate suffixes like `Ltd`) in `invoice_triage/normalize.py`. Now caught at **96% confidence** as a critical `DUPLICATE_INVOICE` hold, showing the original clerk (`A. Patel`) and paid date side-by-side.

### 3. `03_messy_scan_plumbing.png` — Severn Valley Plumbing & Heating
- **What we tested**: Degraded scan rotated `2.6°`, Gaussian blur, scanner speckles, coffee-ring stain, red `"SCANNED COPY"` stamp, smudge over `SVP-9041` and line 2 (`£85.50`), and `"PO REF: (Emergency - verbal)"`.
- **What needed careful handling**:
  1. Extracting `"Emergency - verbal"` into `po_number` would falsely satisfy a non-empty PO check! Prompt rule #5 explicitly instructs the extractor to return `""` when no formal PO number exists.
  2. Even though the numbers happen to add up (`600.50 + 120.10 = 720.60`), the smudged `SVP-9041` (`64%` confidence) and smudged line 2 (`68%` confidence) must NOT be rubber-stamped as `safe`.
- **Fix & verification**: Added `LOW_FIELD_CONFIDENCE` and `LOW_CONFIDENCE_LINE` (<80% threshold) plus `↺ Rotate -2°` deskew control in the document previewer so the clerk can straighten the scan and verify visually.

### 4. `04_math_error_stationery.pdf` — Midlands Office & Print Supplies
- **What we tested**: Supplier invoice where line items (`£370.00 + £270.00 = £640.00`) and 20% VAT (`£128.00`) sum to `£768.00`, but the printed `TOTAL DUE` says `£818.00` (a `£50.00` error).
- **Risk caught**: LLMs sometimes "hallucinate math corrections" and output `768.00` instead of the printed `818.00`. Prompt rule #1 explicitly forbids fixing printed numbers, and `validate_invoice()` catches the `£50.00` discrepancy as a critical `TOTAL_MISMATCH` hold.

### 5. `05_ambiguous_date_catering.png` — Harbourview Civic Catering Co.
- **What we tested**: Slightly skewed scan with `Date: 04/05/2026`, `Due Date: 04/19/2026` (US `MM/DD/YYYY` format alongside UK `£` currency), and `VAT / Tax: £0.00` with no VAT registration number.
- **What got caught**:
  - `AMBIGUOUS_DATE_FORMAT`: `04/05/2026` alone could mean 4 May (UK) or 5 April (US).
  - `STALE_INVOICE`: Dated `2026-04-05` (> 240 days old relative to `2026-12-07`), raising prior-period duplicate risk.
  - `ZERO_TAX_NO_VAT_ID`: Flags `£0.00` VAT on a `£393.00` GBP invoice without a VAT number.

### 6. `06_discount_rounding_facilities.pdf` — Thames Cleaning & Facilities Group
- **What we tested**: Multi-line invoice containing a negative discount line (`-£60.00`) and fractional VAT (`20% of £1,139.99 = £227.998`, rounded to `£228.00`).
- **What a naive validator got wrong**: Rejecting negative line items or requiring exact `0.00` equality on tax/subtotal triggers false positives on legitimate discounts and 1p rounding.
- **Fix & verification**: Allowed negative discount lines when `total > 0` and used `LINE_TOLERANCE = 0.02`. Verified it cleanly triages as `safe`.
