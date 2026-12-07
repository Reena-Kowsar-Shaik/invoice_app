# Questions & Assumptions — Westbrook Borough Council AP Tool

A city council accounts payable team operates under strict public-sector audit, procurement, and data-protection rules. Below are the questions I would ask the council before rolling this out in production, alongside the explicit assumptions I made to keep moving without blocking.

---

## 1. Questions I Would Ask the Council

### Duplicate Payment & Ledger Rules (Addressing *"Last month one invoice was paid twice"*)
1. **What is the source of truth for already-paid invoices?** Does the ERP/finance system (e.g., Civica, Agresso/Unit4, SAP, Oracle) expose a read-only API or nightly CSV export of historical invoices and BACS runs?
2. **How are supplier re-submissions and credit notes handled?** If a vendor re-sends an invoice with a slightly modified number (e.g. `INV-0418` vs `INV 0418-R`) or splits a credit note across two bills, should the tool hard-block or route to a senior AP officer?
3. **Should duplicate detection span multi-entity departments** (e.g., Housing vs Highways) or stay scoped per ledger/cost centre?

### Procurement & Approval Policy
4. **Is a Purchase Order (PO) strictly mandatory ("No PO, No Pay"),** and what are the permitted exception categories (e.g., emergency callouts, utilities, statutory fees)?
5. **What is the monetary threshold** above which a clerk cannot solo-approve and a budget holder / senior finance officer must counter-sign?
6. **What rounding tolerance is acceptable for VAT?** (For instance, 20% VAT on `£1,139.99` is `£227.998`, commonly rounded to `£228.00`.)

### Data Protection, Privacy & AI Governance
7. **Can invoice PDFs and scans leave the UK/EU for LLM processing?** Supplier invoices can contain sole-trader bank details, names, and phone numbers (PII). Does the council require a zero-data-retention enterprise API agreement, UK/EU regional endpoints, or an on-premise/self-hosted OCR + LLM pipeline?
8. **How long must audit logs (who approved/overrode what, and why) be retained** for Freedom of Information (FOI) and external audit requirements?

### Downstream Export & Workflow
9. **What output format does the payment system import?** (CSV batch, JSON webhook, SFTP drop, or direct API?)
10. **What are the top 3 real-world failure modes clerks hit weekly?** (Handwritten tradesperson slips, multi-page utility bills, or credit notes?)

---

## 2. Assumptions I Made

| Area | Assumption Made | Where Implemented |
| :--- | :--- | :--- |
| **Triage Model** | Clerks need a 3-state decision: **Safe to Approve** (green), **Needs Human Review** (amber), and **Hold / Do Not Pay** (red) — never silent auto-payment. | `invoice_triage/validator.py` |
| **Duplicate Protection** | Four-layer check against the council ledger: (1) exact SHA-256 file hash, (2) exact `(vendor, invoice_number)`, (3) normalized `(vendor, invoice_number)` stripping punctuation/corporate suffixes, and (4) probable match on `(vendor, total, date within 7 days)`. | `detect_duplicates()` in `invoice_triage/validator.py` |
| **PO Policy** | Missing PO triggers an amber **Needs Human Review** warning (not a hard delete) so emergency callouts can still be routed with a budget-holder note. | `MISSING_PO` check in `invoice_triage/validator.py` |
| **Math Tolerance** | `£0.02` tolerance on line items (`qty * unit_price`), subtotal sum, and `subtotal + tax == total` to allow standard 1p–2p VAT rounding without letting real overcharges slip through. | `LINE_TOLERANCE = 0.02` in `invoice_triage/validator.py` |
| **Locale & Dates** | UK council context (`GBP` default), while explicitly flagging ambiguous slash dates like `04/05/2026` (`DD/MM` vs `MM/DD`) and invoices older than 90 days. | `is_ambiguous_slash_date()` & `STALE_INVOICE` in `invoice_triage/` |
| **High-Value Threshold** | Default `£5,000` threshold requiring senior counter-sign, adjustable by the clerk/admin in the sidebar. | Sidebar setting in `app.py` |
| **Ledger Persistence** | Local SQLite (`data/council_ledger.db`) seeded with 4 realistic historical council invoices stands in for the council ERP ledger during the prototype. | `invoice_triage/ledger.py` |
| **Zero-Key Evaluation** | Reviewers should be able to test the full workflow immediately without configuring an API key (via Sample Replay Mode on the 6 bundled test invoices) while still supporting live multimodal Gemini extraction on any uploaded file when `GEMINI_API_KEY` is supplied. | `invoice_triage/extractor.py` |
