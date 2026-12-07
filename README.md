# The Invoice That Almost Got Paid: <Shaik Reena Kowsar>

## The problem, in my words

Westbrook Borough Council's accounts payable team receives hundreds of supplier invoices every week as clean PDFs, noisy scans, and re-sent copies. Retyping them into the payment system manually is slow and error-prone — and last month the same invoice was paid twice.

The goal isn't "fully autonomous AI payments" (which would be unsafe for public funds). It's a **human-in-the-loop triage and verification workspace**: AI reads the messy document into structured fields, and deterministic code checks the math, purchase order rules, date sanity, scan confidence, and the council's payment ledger so a clerk immediately knows:
- 🟢 **Safe to Approve** — everything reconciles and no duplicate exists
- 🟡 **Needs Human Review** — missing PO, low scan confidence on a smudged field, ambiguous date, or high value
- 🔴 **Hold / Do Not Pay** — duplicate/near-duplicate of an already-paid invoice or arithmetic mismatch

---

## Questions I asked (and the answers), and questions I'd still ask

*Note: No live council stakeholder call took place during this challenge, so I documented the full discovery list in [docs/QUESTIONS_AND_ASSUMPTIONS.md](docs/QUESTIONS_AND_ASSUMPTIONS.md).*

Key questions I would ask the council before production rollout:
1. **ERP / Ledger source of truth**: Does your payment system expose a read-only API or nightly export of paid/in-flight invoices so duplicate detection works across all departments and clerks?
2. **PO exception policy**: Is "No PO, No Pay" a hard block, or can emergency callout invoices (like emergency plumbing) be routed to a budget holder for retrospective sign-off?
3. **Data residency & PII**: Supplier invoices can include sole-trader bank details and personal contact info. Do you require a zero-retention enterprise LLM endpoint in the UK/EU, or an on-premise OCR + model setup?
4. **High-value & VAT rounding policy**: Above what £ threshold does an invoice require a second senior counter-signature, and what rounding tolerance (e.g. `£0.01–£0.02`) is standard?
5. **Downstream export format**: Does the payment system expect CSV BACS batches, JSON, or a direct webhook?

---

## Assumptions I made

- **3-tier triage instead of binary pass/fail**: Clerks need `Safe`, `Review`, and `Hold` so clean invoices move fast while edge cases never slip through.
- **4-layer duplicate detection**: Checking only exact `invoice_number` misses re-issued copies like `INV 2026/0418` vs `INV-2026-0418`. I implemented checks on (1) SHA-256 file hash, (2) exact `(vendor, invoice #)`, (3) normalized `(vendor, invoice #)` ignoring punctuation and corporate suffixes (`Ltd`, `Group`), and (4) probable match on `(vendor, total, date within 7 days)`.
- **Deterministic math over LLM trust**: The AI extractor is explicitly instructed *not* to "fix" broken totals; all line-item (`qty * unit_price`), subtotal, and `subtotal + tax == total` checks run in deterministic Python with a `£0.02` VAT rounding tolerance.
- **PO policy**: Missing PO numbers trigger a `Needs Human Review` warning rather than a silent pass or hard failure.
- **Zero-key demoability + live AI**: Built-in Sample Replay Mode lets reviewers test all 6 realistic invoices immediately without an API key, while entering a free `GEMINI_API_KEY` enables live multimodal extraction on any custom PDF or scan.
- **Local SQLite ledger**: `data/council_ledger.db` (seeded with 4 realistic historical council payments) stands in for the council ERP database.

Full table of assumptions: [docs/QUESTIONS_AND_ASSUMPTIONS.md](docs/QUESTIONS_AND_ASSUMPTIONS.md).

---

## What I built and how to run it

A pure **Python + Streamlit** web application with zero separate frontend build step:

- `app.py` — Side-by-side Streamlit clerk workspace (document preview with `-2°` deskew / `+90°` rotate, triage verdict banner, duplicate comparison box, automated verification checks, editable structured fields & line-item table with live re-validation, clerk decision audit bar, JSON export, and Payment Ledger tab).
- `invoice_triage/extractor.py` — Multimodal Google Gemini (`gemini-2.5-flash`) structured JSON extractor via `google-genai` + Pydantic schema, with Sample Replay fallback for the 6 bundled test invoices.
- `invoice_triage/validator.py` & `invoice_triage/normalize.py` — Deterministic duplicate, arithmetic, PO, VAT, date, confidence, and threshold controls.
- `invoice_triage/ledger.py` — SQLite ledger store (`data/council_ledger.db`) seeded with historical paid invoices.
- `invoice_triage/pdf_preview.py` — Renders PDF pages (`pypdfium2`) and scanned images (`Pillow`) right inside the workspace.
- `scripts/generate_samples.py` — Generates 6 realistic test invoices (clean PDFs, a re-issued duplicate, a tilted/smudged/coffee-stained scan, a £50 overcharge math error, an ambiguous `MM/DD` date scan, and a discount + 1p rounding invoice) into `samples/`.

### Run Locally

```bash
# 1. Create and activate a virtual environment (recommended)
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. (Optional) Add a free Gemini API key for live extraction on custom files
# Copy .env.example to .env and set GEMINI_API_KEY=your_key
# (Or paste it directly in the app's sidebar!)

# 4. Run the Streamlit app
streamlit run app.py
```

Open `http://localhost:8501` in your browser.

---

## How I checked it works

1. **Automated test suite (`unittest`)**:
   ```bash
   python -m unittest discover -s tests -v
   ```
   Covers all 6 test invoices in `samples/`, duplicate detection after approving an invoice, probable duplicate detection, due-date ordering errors, high-value threshold escalation, and PDF/PNG preview rendering.
2. **Verification Log**: Documented every test invoice, what failed or needed calibration, and how it was verified in [docs/VERIFICATION_LOG.md](docs/VERIFICATION_LOG.md).
3. **Interactive end-to-end check**: Ran `streamlit run app.py` locally and walked through all 6 samples, live field editing, and approving/re-uploading to confirm duplicate blocking.

---

## How I used AI tools

- **Coding & architecture**: Used an AI coding assistant to scaffold the modular Python package (`invoice_triage/`), Streamlit workspace (`app.py`), synthetic messy invoice generator (`scripts/generate_samples.py`), and `unittest` test cases. I reviewed every rule, threshold (`LINE_TOLERANCE = 0.02`, `LOW_CONFIDENCE_THRESHOLD = 0.80`), normalization edge case, and UI safety guard (requiring explicit confirmation before overriding a `HOLD` blocker) myself.
- **Runtime document extraction**: Used Google Gemini (`gemini-2.5-flash`) with multimodal input (`PDF` / `PNG` / `JPG`) and Pydantic `response_schema` for structured extraction, intentionally keeping all financial verification, duplicate matching, and approval gating in deterministic Python rather than letting the LLM decide what is safe to pay.

---

## What I'd do next with more time

1. **ERP / Finance System Connector**: Sync historical invoices and vendor master lists (including bank account/sort-code change alerts to prevent supplier impersonation fraud) from Unit4/Civica/Xero.
2. **Line-by-Line Bounding Box Highlights**: Use document layout coordinates so clicking a warning in the checklist highlights the exact region on the invoice image.
3. **Purchase Order 3-Way Matching**: Cross-check extracted line items and unit prices against the council's PO & goods-received records, not just checking whether a PO string exists.
4. **Role-Based Auth & Immutable Audit Trail**: Tie clerk identity to council SSO and export tamper-evident audit logs for external auditors.

---

## Demo: https://drive.google.com/file/d/1ldd9LthS7kbnuYL96k_yFrsa9pJ_epKX/view?usp=sharing

