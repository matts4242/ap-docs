"""
Field extraction from raw invoice text.

Pulls vendor, invoice number, dates, and total from OCR/native text using
ordered regex patterns. Design principles:

1. Patterns are tried most-specific to least-specific. A label like
   "Total Due" always wins over a bare "Total:", regardless of position
   in the document.

2. When a field can't be confidently extracted, it is left as None and
   added to missing_fields — never guessed. Callers route ambiguous
   invoices to needs_review rather than trusting a bad parse.

3. Vendor extraction is deliberately weak (first non-boilerplate line)
   because invoice layouts vary enormously. A known-vendor allow-list
   (keyed on sender email or a manual CSV) should be layered on top
   once you have a corpus of real invoices to build from.

Add vendor-specific pattern lists rather than loosening the generic
patterns when new formats come in.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Raw regex building blocks
# ---------------------------------------------------------------------------

_DATE    = r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}|\d{4}-\d{2}-\d{2})"
_AMOUNT  = r"\$?\s*([\d,]+\.\d{2})"

# ---------------------------------------------------------------------------
# Ordered pattern lists — first match wins
# ---------------------------------------------------------------------------

INVOICE_NUMBER_PATTERNS: list[str] = [
    r"invoice\s*(?:number|no\.?|#)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-\/]{2,19})",
    r"inv\s*(?:no\.?|#)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-\/]{2,19})",
]

INVOICE_DATE_PATTERNS: list[str] = [
    r"(?:invoice\s*date|date\s*of\s*invoice)\s*[:\-]?\s*" + _DATE,
    r"inv(?:oice)?\s*date\s*[:\-]?\s*" + _DATE,
]

DUE_DATE_PATTERNS: list[str] = [
    r"(?:payment\s*due|due\s*date|pay\s*by)\s*[:\-]?\s*" + _DATE,
    r"due\s*[:\-]?\s*" + _DATE,
]

TOTAL_AMOUNT_PATTERNS: list[str] = [
    # Unambiguous, high-confidence labels first
    r"(?:total\s*due|amount\s*due|balance\s*due|grand\s*total)\s*[:\-]?\s*" + _AMOUNT,
    r"(?:total\s*amount|amount\s*payable|net\s*amount)\s*[:\-]?\s*" + _AMOUNT,
    # Bare "Total:" only when "sub" is not immediately before it
    r"(?<!sub)(?<!sub\s)\btotal\b\s*[:\-]?\s*" + _AMOUNT,
]

# Lines that look like a vendor name but are actually boilerplate
_VENDOR_SKIP = {
    "invoice", "invoice.", "bill to", "bill to:", "ship to", "ship to:",
    "remit to", "remit to:", "sold to", "sold to:", "purchase order",
    "po number", "attention:", "date:", "ref:", "page 1",
}


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class ParsedInvoice:
    vendor:         Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date:   Optional[str] = None
    due_date:       Optional[str] = None
    total_amount:   Optional[str] = None
    missing_fields: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        """True when any required field could not be extracted."""
        return len(self.missing_fields) > 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _first_match(patterns: list[str], text: str) -> Optional[str]:
    """Try each pattern against the full document; return the first capture."""
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(1).strip()
    return None


def _guess_vendor(text: str) -> Optional[str]:
    """
    Heuristic: the first non-empty, non-boilerplate line of text is usually
    the vendor letterhead on a well-formatted invoice.

    This is the weakest part of the parser. Replace or supplement it with a
    vendor allow-list (keyed on sender email or a canonical-name CSV) once
    you have real invoices to build from.
    """
    for line in text.splitlines():
        cleaned = line.strip()
        if cleaned and cleaned.lower() not in _VENDOR_SKIP and len(cleaned) > 2:
            return cleaned[:80]
    return None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def parse_invoice_text(text: str) -> ParsedInvoice:
    """
    Extract invoice fields from raw text.

    Returns a ParsedInvoice with None for any field that couldn't be found.
    missing_fields lists every field that needs human attention.
    """
    result = ParsedInvoice(
        vendor         = _guess_vendor(text),
        invoice_number = _first_match(INVOICE_NUMBER_PATTERNS, text),
        invoice_date   = _first_match(INVOICE_DATE_PATTERNS, text),
        due_date       = _first_match(DUE_DATE_PATTERNS, text),
        total_amount   = _first_match(TOTAL_AMOUNT_PATTERNS, text),
    )

    # due_date is optional — don't flag it as missing
    for field_name in ("vendor", "invoice_number", "invoice_date", "total_amount"):
        if not getattr(result, field_name):
            result.missing_fields.append(field_name)

    return result
