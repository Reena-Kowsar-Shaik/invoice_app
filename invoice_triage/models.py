from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

TriageStatus = Literal["safe", "review", "hold"]
LedgerStatus = Literal["paid", "approved", "review", "rejected"]
Severity = Literal["critical", "warning", "info"]
ExtractionMode = Literal["gemini-live", "sample-replay"]


class LineItem(BaseModel):
    id: str = "li-1"
    description: str = ""
    quantity: float = 1.0
    unit_price: float = 0.0
    line_total: float = 0.0
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    note: str = ""


class ConfidenceMap(BaseModel):
    vendor_name: float = Field(default=0.85, ge=0.0, le=1.0)
    invoice_number: float = Field(default=0.85, ge=0.0, le=1.0)
    po_number: float = Field(default=0.85, ge=0.0, le=1.0)
    invoice_date: float = Field(default=0.85, ge=0.0, le=1.0)
    due_date: float = Field(default=0.85, ge=0.0, le=1.0)
    subtotal: float = Field(default=0.85, ge=0.0, le=1.0)
    tax_amount: float = Field(default=0.85, ge=0.0, le=1.0)
    total: float = Field(default=0.85, ge=0.0, le=1.0)
    currency: float = Field(default=0.95, ge=0.0, le=1.0)


class ExtractedInvoice(BaseModel):
    vendor_name: str = ""
    vendor_vat_id: str = ""
    vendor_address: str = ""
    invoice_number: str = ""
    po_number: str = ""
    invoice_date: str = ""  # ISO YYYY-MM-DD when parseable
    due_date: str = ""      # ISO YYYY-MM-DD when parseable
    raw_invoice_date: str = ""
    raw_due_date: str = ""
    currency: str = "GBP"
    subtotal: float = 0.0
    tax_amount: float = 0.0
    total: float = 0.0
    line_items: list[LineItem] = Field(default_factory=list)
    notes: str = ""
    confidence: ConfidenceMap = Field(default_factory=ConfidenceMap)
    evidence: list[str] = Field(default_factory=list)


class LedgerRecord(BaseModel):
    id: str
    file_hash: str = ""
    file_name: str
    vendor_name: str
    vendor_normalized: str = ""
    invoice_number: str
    invoice_number_normalized: str = ""
    po_number: str = ""
    invoice_date: str = ""
    due_date: str = ""
    currency: str = "GBP"
    total: float
    status: LedgerStatus
    paid_at: str = ""
    reviewed_at: str
    reviewed_by: str
    notes: str = ""
    triage_status: TriageStatus = "safe"


class DuplicateMatch(BaseModel):
    match_type: Literal[
        "exact_file",
        "exact_invoice",
        "normalized_invoice",
        "probable_amount_date",
    ]
    confidence: float
    reason: str
    matched_record: LedgerRecord


class ValidationCheck(BaseModel):
    id: str
    code: str
    title: str
    detail: str
    severity: Severity
    field: str = ""


class ExtractionResult(BaseModel):
    extraction_mode: ExtractionMode
    model: str
    file_hash: str
    file_name: str
    mime_type: str
    extracted: ExtractedInvoice
    checks: list[ValidationCheck]
    duplicates: list[DuplicateMatch]
    triage_status: TriageStatus
    summary_reason: str
