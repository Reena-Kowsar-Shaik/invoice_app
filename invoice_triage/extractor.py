from __future__ import annotations

import hashlib
import os

from google import genai
from google.genai import types

from .models import ExtractedInvoice, ExtractionMode
from .samples import get_sample_extractions

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

EXTRACTION_PROMPT = """You are an experienced UK city council accounts payable extraction engine.
Read the attached invoice (PDF or scanned image) carefully and extract structured fields.

Rules:
1. Never invent or "fix" numbers to make math add up. Report the exact numbers printed on the document so our deterministic verification engine can catch supplier arithmetic errors!
2. Preserve discounts as negative unit_price and negative line_total.
3. Convert dates to ISO YYYY-MM-DD when unambiguous, and ALWAYS copy the verbatim printed date string into raw_invoice_date and raw_due_date.
4. Set per-field confidence (0.0 to 1.0) honestly: lower confidence (<0.75) when text is smudged, skewed, blurry, handwritten, or date order (DD/MM vs MM/DD) is ambiguous.
5. For po_number, return "" if no formal Purchase Order number is present (for example if it says "verbal" or "none").
6. Include 2-4 concise evidence bullets citing exact strings or regions from the document.
"""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_with_gemini(
    file_bytes: bytes,
    mime_type: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
) -> ExtractedInvoice:
    """Call Google Gemini multimodal API with Pydantic structured JSON output."""
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=[
            types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
            EXTRACTION_PROMPT,
        ],
        config=types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=ExtractedInvoice,
        ),
    )

    if response.parsed is not None and isinstance(response.parsed, ExtractedInvoice):
        return response.parsed

    if not response.text:
        raise RuntimeError("Gemini returned an empty response.")

    return ExtractedInvoice.model_validate_json(response.text)


def extract_invoice(
    *,
    file_bytes: bytes,
    file_name: str,
    mime_type: str,
    api_key: str = "",
    prefer_sample_replay: bool = False,
    model: str = DEFAULT_MODEL,
) -> tuple[ExtractedInvoice, ExtractionMode, str, str]:
    """Extract an invoice using live Gemini AI or built-in Sample Replay mode."""
    file_hash = sha256_bytes(file_bytes)
    effective_key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    sample_map = get_sample_extractions()

    if effective_key and not prefer_sample_replay:
        extracted = extract_with_gemini(
            file_bytes=file_bytes,
            mime_type=mime_type,
            api_key=effective_key,
            model=model,
        )
        return extracted, "gemini-live", model, file_hash

    if file_name in sample_map:
        return (
            sample_map[file_name].model_copy(deep=True),
            "sample-replay",
            "sample-replay (no API key)",
            file_hash,
        )

    raise ValueError(
        "No GEMINI_API_KEY configured for custom uploads. Add your free Google AI Studio key in the sidebar "
        "(or set GEMINI_API_KEY in .env) to extract arbitrary PDFs and scans, or choose one of the 6 built-in test invoices."
    )
