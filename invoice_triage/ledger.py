from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator
import uuid

from .models import LedgerRecord, LedgerStatus, TriageStatus
from .normalize import normalize_invoice_number, normalize_vendor

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "council_ledger.db"

SEED_RECORDS: list[dict] = [
    {
        "id": "led-001",
        "file_hash": "",
        "file_name": "greenleaf_nov_original.pdf",
        "vendor_name": "GreenLeaf Grounds Maintenance Ltd",
        "invoice_number": "INV-2026-0418",
        "po_number": "PO-CC-7904",
        "invoice_date": "2026-11-14",
        "due_date": "2026-12-14",
        "currency": "GBP",
        "total": 1450.0,
        "status": "paid",
        "paid_at": "2026-11-18T10:15:00Z",
        "reviewed_at": "2026-11-17T16:40:00Z",
        "reviewed_by": "A. Patel (AP Clerk)",
        "notes": "Paid via BACS batch #2026-46",
        "triage_status": "safe",
    },
    {
        "id": "led-002",
        "file_hash": "",
        "file_name": "apex_oct_retainer.pdf",
        "vendor_name": "Apex Civic IT Solutions Ltd",
        "invoice_number": "INV-2026-0988",
        "po_number": "PO-CC-8710",
        "invoice_date": "2026-10-31",
        "due_date": "2026-11-30",
        "currency": "GBP",
        "total": 1250.0,
        "status": "paid",
        "paid_at": "2026-11-22T09:00:00Z",
        "reviewed_at": "2026-11-12T11:20:00Z",
        "reviewed_by": "S. Jenkins (Senior AP)",
        "notes": "Monthly managed SOC retainer",
        "triage_status": "safe",
    },
    {
        "id": "led-003",
        "file_hash": "",
        "file_name": "thames_nov_clean.pdf",
        "vendor_name": "Thames Cleaning & Facilities Group",
        "invoice_number": "TCF-2026-5410",
        "po_number": "PO-CC-8755",
        "invoice_date": "2026-11-03",
        "due_date": "2026-12-03",
        "currency": "GBP",
        "total": 1320.0,
        "status": "paid",
        "paid_at": "2026-11-29T14:30:00Z",
        "reviewed_at": "2026-11-19T13:05:00Z",
        "reviewed_by": "A. Patel (AP Clerk)",
        "notes": "November scheduled clean",
        "triage_status": "safe",
    },
    {
        "id": "led-004",
        "file_hash": "",
        "file_name": "midlands_oct_paper.pdf",
        "vendor_name": "Midlands Office & Print Supplies",
        "invoice_number": "MOP-2026-3104",
        "po_number": "PO-CC-8699",
        "invoice_date": "2026-10-15",
        "due_date": "2026-11-14",
        "currency": "GBP",
        "total": 412.5,
        "status": "approved",
        "paid_at": "",
        "reviewed_at": "2026-11-02T09:45:00Z",
        "reviewed_by": "M. Okafor (AP Clerk)",
        "notes": "Queued for next BACS run",
        "triage_status": "safe",
    },
]


class LedgerStore:
    """SQLite-backed council payment ledger used for duplicate invoice detection."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ledger (
                    id TEXT PRIMARY KEY,
                    file_hash TEXT,
                    file_name TEXT NOT NULL,
                    vendor_name TEXT NOT NULL,
                    vendor_normalized TEXT NOT NULL,
                    invoice_number TEXT NOT NULL,
                    invoice_number_normalized TEXT NOT NULL,
                    po_number TEXT,
                    invoice_date TEXT,
                    due_date TEXT,
                    currency TEXT NOT NULL,
                    total REAL NOT NULL,
                    status TEXT NOT NULL,
                    paid_at TEXT,
                    reviewed_at TEXT NOT NULL,
                    reviewed_by TEXT NOT NULL,
                    notes TEXT,
                    triage_status TEXT NOT NULL
                )
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0]
            if count == 0:
                self._seed(conn)

    def _seed(self, conn: sqlite3.Connection) -> None:
        for row in SEED_RECORDS:
            conn.execute(
                """
                INSERT INTO ledger (
                    id, file_hash, file_name, vendor_name, vendor_normalized,
                    invoice_number, invoice_number_normalized, po_number,
                    invoice_date, due_date, currency, total, status, paid_at,
                    reviewed_at, reviewed_by, notes, triage_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["file_hash"],
                    row["file_name"],
                    row["vendor_name"],
                    normalize_vendor(row["vendor_name"]),
                    row["invoice_number"],
                    normalize_invoice_number(row["invoice_number"]),
                    row["po_number"],
                    row["invoice_date"],
                    row["due_date"],
                    row["currency"],
                    row["total"],
                    row["status"],
                    row["paid_at"],
                    row["reviewed_at"],
                    row["reviewed_by"],
                    row["notes"],
                    row["triage_status"],
                ),
            )

    def list_records(self) -> list[LedgerRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ledger ORDER BY reviewed_at DESC"
            ).fetchall()
        return [LedgerRecord(**dict(r)) for r in rows]

    def add_record(
        self,
        *,
        file_hash: str,
        file_name: str,
        vendor_name: str,
        invoice_number: str,
        po_number: str,
        invoice_date: str,
        due_date: str,
        currency: str,
        total: float,
        status: LedgerStatus,
        reviewed_by: str,
        notes: str,
        triage_status: TriageStatus,
    ) -> LedgerRecord:
        record = LedgerRecord(
            id=f"led-{uuid.uuid4().hex[:8]}",
            file_hash=file_hash,
            file_name=file_name,
            vendor_name=vendor_name.strip(),
            vendor_normalized=normalize_vendor(vendor_name),
            invoice_number=invoice_number.strip(),
            invoice_number_normalized=normalize_invoice_number(invoice_number),
            po_number=po_number.strip(),
            invoice_date=invoice_date.strip(),
            due_date=due_date.strip(),
            currency=(currency or "GBP").strip().upper(),
            total=float(total),
            status=status,
            paid_at="",
            reviewed_at=datetime.now(timezone.utc).isoformat(),
            reviewed_by=reviewed_by.strip() or "AP Clerk",
            notes=notes.strip(),
            triage_status=triage_status,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ledger (
                    id, file_hash, file_name, vendor_name, vendor_normalized,
                    invoice_number, invoice_number_normalized, po_number,
                    invoice_date, due_date, currency, total, status, paid_at,
                    reviewed_at, reviewed_by, notes, triage_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.file_hash,
                    record.file_name,
                    record.vendor_name,
                    record.vendor_normalized,
                    record.invoice_number,
                    record.invoice_number_normalized,
                    record.po_number,
                    record.invoice_date,
                    record.due_date,
                    record.currency,
                    record.total,
                    record.status,
                    record.paid_at,
                    record.reviewed_at,
                    record.reviewed_by,
                    record.notes,
                    record.triage_status,
                ),
            )
        return record

    def reset(self) -> list[LedgerRecord]:
        with self._connect() as conn:
            conn.execute("DELETE FROM ledger")
            self._seed(conn)
        return self.list_records()
