"""
Text extraction from invoice PDFs.

Strategy: native text layer first (fast, 100% accurate for digital PDFs),
OCR fallback for scanned/faxed invoices that have no text layer.

The threshold MIN_NATIVE_TEXT_CHARS is deliberately conservative — a PDF
that returns 39 characters of native text is almost certainly a scan whose
text layer is just metadata noise, not a real invoice that partially parsed.

Returns (text: str, method: Literal["native", "ocr"]) so callers know
which path was used and can include it in the ledger for diagnostics.
"""

import logging
from pathlib import Path
from typing import Literal

import pdfplumber
import pytesseract
from pdf2image import convert_from_path

from ap_docs.config import MIN_NATIVE_TEXT_CHARS, OCR_DPI

logger = logging.getLogger(__name__)

ExtractionMethod = Literal["native", "ocr"]


def extract_native_text(pdf_path: Path) -> str:
    """Pull text directly from a digital PDF's embedded text layer."""
    parts: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                parts.append(text)
    return "\n".join(parts).strip()


def extract_ocr_text(pdf_path: Path, dpi: int = OCR_DPI) -> str:
    """
    Rasterize each page to an image and run Tesseract OCR.

    Used for scanned invoices, faxes, or any PDF where the text layer
    is absent or contains only metadata. dpi=300 is the sweet spot between
    accuracy and speed for standard invoice documents.
    """
    images = convert_from_path(str(pdf_path), dpi=dpi)
    parts = [pytesseract.image_to_string(img) for img in images]
    return "\n".join(parts).strip()


def extract_text(pdf_path: Path) -> tuple[str, ExtractionMethod]:
    """
    Extract text from a PDF, choosing the best available method.

    Returns:
        (text, method) where method is 'native' or 'ocr'

    The native path is tried first. If fewer than MIN_NATIVE_TEXT_CHARS
    characters are returned, the document is treated as a scan and OCR
    is used instead. Both text and method are returned so the pipeline
    can record which path was taken.
    """
    logger.debug("Extracting text from %s", pdf_path.name)

    native_text = extract_native_text(pdf_path)
    if len(native_text) >= MIN_NATIVE_TEXT_CHARS:
        logger.debug("  → native extraction (%d chars)", len(native_text))
        return native_text, "native"

    logger.debug(
        "  → native text too short (%d chars), falling back to OCR",
        len(native_text),
    )
    ocr_text = extract_ocr_text(pdf_path)
    logger.debug("  → OCR extraction (%d chars)", len(ocr_text))
    return ocr_text, "ocr"
