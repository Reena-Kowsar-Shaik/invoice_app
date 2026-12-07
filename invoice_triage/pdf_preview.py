from __future__ import annotations

import io
from PIL import Image
import pypdfium2 as pdfium


def render_document_pages(
    file_bytes: bytes, mime_type: str, rotate_deg: int = 0
) -> list[Image.Image]:
    """Render a PDF or image upload into PIL images for clean side-by-side preview."""
    pages: list[Image.Image] = []

    if mime_type == "application/pdf":
        pdf = pdfium.PdfDocument(file_bytes)
        try:
            for page_index in range(len(pdf)):
                page = pdf[page_index]
                bitmap = page.render(scale=2.0)
                img = bitmap.to_pil()
                pages.append(img)
        finally:
            pdf.close()
    else:
        img = Image.open(io.BytesIO(file_bytes)).convert("RGB")
        pages.append(img)

    if rotate_deg % 360 != 0:
        pages = [
            p.rotate(-rotate_deg, expand=True, fillcolor=(248, 250, 252))
            for p in pages
        ]

    return pages
