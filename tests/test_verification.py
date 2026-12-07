from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from invoice_triage.extractor import extract_invoice
from invoice_triage.ledger import LedgerStore
from invoice_triage.pdf_preview import render_document_pages
from invoice_triage.samples import SAMPLE_DEFINITIONS, SAMPLES_DIR
from invoice_triage.validator import validate_invoice


class TestInvoiceVerification(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_ledger.db"
        self.ledger = LedgerStore(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_all_six_sample_invoices_match_expected_triage(self) -> None:
        records = self.ledger.list_records()
        ref_date = "2026-12-07"

        for sample in SAMPLE_DEFINITIONS:
            file_bytes = (SAMPLES_DIR / sample.file_name).read_bytes()
            extracted, mode, _, file_hash = extract_invoice(
                file_bytes=file_bytes,
                file_name=sample.file_name,
                mime_type=sample.mime_type,
                prefer_sample_replay=True,
            )
            self.assertEqual(mode, "sample-replay")
            checks, duplicates, triage, _ = validate_invoice(
                extracted,
                records,
                file_hash=file_hash,
                reference_date_iso=ref_date,
            )
            with self.subTest(sample=sample.file_name):
                self.assertEqual(triage, sample.expected_triage)
                codes = {c.code for c in checks}
                if sample.id == "clean-it":
                    self.assertIn("ALL_CHECKS_PASSED", codes)
                elif sample.id == "duplicate-grounds":
                    self.assertIn("DUPLICATE_INVOICE", codes)
                    self.assertEqual(len(duplicates), 1)
                    self.assertEqual(duplicates[0].match_type, "normalized_invoice")
                elif sample.id == "messy-plumbing":
                    self.assertIn("MISSING_PO", codes)
                    self.assertIn("LOW_FIELD_CONFIDENCE", codes)
                    self.assertIn("LOW_CONFIDENCE_LINE", codes)
                elif sample.id == "math-error":
                    self.assertIn("TOTAL_MISMATCH", codes)
                elif sample.id == "ambiguous-date":
                    self.assertIn("AMBIGUOUS_DATE_FORMAT", codes)
                    self.assertIn("STALE_INVOICE", codes)
                    self.assertIn("ZERO_TAX_NO_VAT_ID", codes)
                elif sample.id == "discount-rounding":
                    self.assertIn("ALL_CHECKS_PASSED", codes)

    def test_reuploading_approved_invoice_triggers_exact_file_duplicate(self) -> None:
        sample = SAMPLE_DEFINITIONS[0]  # 01_clean_it_services.pdf
        file_bytes = (SAMPLES_DIR / sample.file_name).read_bytes()
        extracted, _, _, file_hash = extract_invoice(
            file_bytes=file_bytes,
            file_name=sample.file_name,
            mime_type=sample.mime_type,
            prefer_sample_replay=True,
        )

        # Approve first submission into SQLite ledger
        self.ledger.add_record(
            file_hash=file_hash,
            file_name=sample.file_name,
            vendor_name=extracted.vendor_name,
            invoice_number=extracted.invoice_number,
            po_number=extracted.po_number,
            invoice_date=extracted.invoice_date,
            due_date=extracted.due_date,
            currency=extracted.currency,
            total=extracted.total,
            status="approved",
            reviewed_by="Test Clerk",
            notes="Initial approval",
            triage_status="safe",
        )

        # Re-check same file
        checks, duplicates, triage, _ = validate_invoice(
            extracted,
            self.ledger.list_records(),
            file_hash=file_hash,
            reference_date_iso="2026-12-07",
        )
        self.assertEqual(triage, "hold")
        self.assertEqual(duplicates[0].match_type, "exact_file")
        self.assertIn("DUPLICATE_INVOICE", {c.code for c in checks})

    def test_probable_duplicate_catches_same_vendor_amount_and_close_date(self) -> None:
        sample = SAMPLE_DEFINITIONS[0]
        file_bytes = (SAMPLES_DIR / sample.file_name).read_bytes()
        extracted, _, _, _ = extract_invoice(
            file_bytes=file_bytes,
            file_name=sample.file_name,
            mime_type=sample.mime_type,
            prefer_sample_replay=True,
        )

        # First invoice from same vendor & total, slightly different invoice #
        self.ledger.add_record(
            file_hash="other-hash",
            file_name="apex_dec_copy.pdf",
            vendor_name="Apex Civic IT Solutions Ltd",
            invoice_number="INV-2026-1092-REV",
            po_number="PO-CC-8821",
            invoice_date="2026-12-03",
            due_date="2027-01-02",
            currency="GBP",
            total=1584.0,
            status="paid",
            reviewed_by="Test Clerk",
            notes="Paid earlier",
            triage_status="safe",
        )

        checks, duplicates, triage, _ = validate_invoice(
            extracted,
            self.ledger.list_records(),
            file_hash="new-hash",
            reference_date_iso="2026-12-07",
        )
        self.assertEqual(triage, "review")
        self.assertEqual(duplicates[0].match_type, "probable_amount_date")
        self.assertIn("PROBABLE_DUPLICATE", {c.code for c in checks})

    def test_due_date_before_invoice_date_and_high_value_checks(self) -> None:
        sample = SAMPLE_DEFINITIONS[0]
        file_bytes = (SAMPLES_DIR / sample.file_name).read_bytes()
        extracted, _, _, _ = extract_invoice(
            file_bytes=file_bytes,
            file_name=sample.file_name,
            mime_type=sample.mime_type,
            prefer_sample_replay=True,
        )
        bad_dates = extracted.model_copy(
            update={"invoice_date": "2026-12-05", "due_date": "2026-11-20"}
        )
        checks, _, triage, _ = validate_invoice(
            bad_dates,
            self.ledger.list_records(),
            reference_date_iso="2026-12-07",
        )
        self.assertEqual(triage, "hold")
        self.assertIn("DUE_BEFORE_INVOICE_DATE", {c.code for c in checks})

        high_val = extracted.model_copy(
            update={
                "subtotal": 5000.0,
                "tax_amount": 1000.0,
                "total": 6000.0,
                "line_items": [
                    extracted.line_items[0].model_copy(
                        update={"quantity": 1, "unit_price": 5000.0, "line_total": 5000.0}
                    )
                ],
            }
        )
        checks_hv, _, triage_hv, _ = validate_invoice(
            high_val,
            self.ledger.list_records(),
            reference_date_iso="2026-12-07",
        )
        self.assertEqual(triage_hv, "review")
        self.assertIn("HIGH_VALUE_APPROVAL", {c.code for c in checks_hv})

    def test_pdf_and_image_preview_rendering(self) -> None:
        pdf_bytes = (SAMPLES_DIR / "01_clean_it_services.pdf").read_bytes()
        pdf_pages = render_document_pages(pdf_bytes, "application/pdf")
        self.assertEqual(len(pdf_pages), 1)
        self.assertGreater(pdf_pages[0].width, 400)

        png_bytes = (SAMPLES_DIR / "03_messy_scan_plumbing.png").read_bytes()
        png_pages = render_document_pages(png_bytes, "image/png", rotate_deg=-2)
        self.assertEqual(len(png_pages), 1)
        self.assertGreater(png_pages[0].width, 400)


if __name__ == "__main__":
    unittest.main()
