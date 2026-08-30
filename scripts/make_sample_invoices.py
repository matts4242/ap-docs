"""
Test-data generator — not part of the production pipeline.

Generates five PDFs in data/inbox/ that exercise every code path:

  1. email_attachment_clean.pdf     — digital invoice, all fields present, GL match
  2. email_attachment_resend.pdf    — exact duplicate of #1 → trips hash-dup detection
  3. fax_scanned.pdf                — image-only, no text layer → trips OCR fallback
  4. email_untagged_vendor.pdf      — all fields present, no GL rule → no_gl_match flag
  5. email_missing_fields.pdf       — missing invoice number + total → needs_review flag

Run from the project root:
    python scripts/make_sample_invoices.py
Then run the pipeline:
    python main.py --no-email --no-qbo
"""

import sys
from pathlib import Path

# Allow running from any working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pdf2image import convert_from_path
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from ap_docs.config import INBOX_DIR


# ---------------------------------------------------------------------------
# PDF drawing helpers
# ---------------------------------------------------------------------------

def _draw_full_invoice(
    c: canvas.Canvas,
    vendor: str,
    invoice_num: str,
    invoice_date: str,
    due_date: str,
    total: str,
) -> None:
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, 740, vendor)
    c.setFont("Helvetica", 11)
    c.drawString(72, 705, "INVOICE")
    c.drawString(72, 670, f"Invoice Number: {invoice_num}")
    c.drawString(72, 650, f"Invoice Date: {invoice_date}")
    c.drawString(72, 630, f"Due Date: {due_date}")
    c.drawString(72, 590, "Bill To: Acme Client Co.")
    c.drawString(72, 555, "Description                Qty      Amount")
    c.drawString(72, 535, "Widgets (10-pack)           1     $1,000.00")
    c.drawString(72, 515, "Shipping & Handling         1        $45.67")
    c.drawString(72, 475, "Subtotal: $1,045.67")
    c.drawString(72, 455, f"Total Due: ${total}")
    c.showPage()
    c.save()


def _draw_minimal_invoice(c: canvas.Canvas, vendor: str) -> None:
    """No invoice number or total — exercises missing_fields flag."""
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, 740, vendor)
    c.setFont("Helvetica", 11)
    c.drawString(72, 705, "INVOICE")
    c.drawString(72, 670, "Invoice Date: 01/25/2026")
    c.drawString(72, 650, "Due Date: 02/24/2026")
    c.drawString(72, 610, "Bill To: Acme Client Co.")
    c.drawString(72, 570, "Thank you for your business.")
    # Intentionally no invoice number or Total Due line
    c.showPage()
    c.save()


# ---------------------------------------------------------------------------
# Individual invoice generators
# ---------------------------------------------------------------------------

def make_clean_digital(path: Path) -> None:
    """Clean invoice — all fields present, matches gl_rules.csv → goes to processed/."""
    c = canvas.Canvas(str(path), pagesize=letter)
    _draw_full_invoice(
        c,
        vendor="Northwind Office Supply",
        invoice_num="INV-2026-0587",
        invoice_date="01/15/2026",
        due_date="02/15/2026",
        total="1,245.67",
    )


def make_duplicate(path: Path) -> None:
    """Exact copy of clean invoice — should trip hash-based dup detection."""
    c = canvas.Canvas(str(path), pagesize=letter)
    _draw_full_invoice(
        c,
        vendor="Northwind Office Supply",
        invoice_num="INV-2026-0587",
        invoice_date="01/15/2026",
        due_date="02/15/2026",
        total="1,245.67",
    )


def make_scanned(path: Path, tmp_dir: Path) -> None:
    """
    Image-only PDF (no text layer) — simulates a faxed invoice.
    Build as text PDF, rasterize to image, save image-only back as PDF.
    """
    tmp_pdf = tmp_dir / "_tmp_source.pdf"
    c = canvas.Canvas(str(tmp_pdf), pagesize=letter)
    _draw_full_invoice(
        c,
        vendor="Ferro Steel & Fabrication",
        invoice_num="8842",
        invoice_date="01/20/2026",
        due_date="02/19/2026",
        total="3,410.00",
    )
    image = convert_from_path(str(tmp_pdf), dpi=200)[0].convert("RGB")
    image.save(str(path), "PDF")
    tmp_pdf.unlink(missing_ok=True)


def make_untagged_vendor(path: Path) -> None:
    """Vendor not in gl_rules.csv — all fields parse fine, but no_gl_match flag raised."""
    c = canvas.Canvas(str(path), pagesize=letter)
    _draw_full_invoice(
        c,
        vendor="Cascade Print & Signage",
        invoice_num="CPS-3390",
        invoice_date="01/22/2026",
        due_date="02/21/2026",
        total="612.50",
    )


def make_missing_fields(path: Path) -> None:
    """Missing invoice number + total — exercises missing_fields review flag."""
    c = canvas.Canvas(str(path), pagesize=letter)
    _draw_minimal_invoice(c, vendor="Summit Consulting Group")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    INBOX_DIR.mkdir(parents=True, exist_ok=True)

    invoices = [
        ("email_attachment_clean.pdf",    make_clean_digital),
        ("email_attachment_resend.pdf",   make_duplicate),
        ("fax_scanned.pdf",               lambda p: make_scanned(p, INBOX_DIR)),
        ("email_untagged_vendor.pdf",     make_untagged_vendor),
        ("email_missing_fields.pdf",      make_missing_fields),
    ]

    for filename, generator in invoices:
        path = INBOX_DIR / filename
        generator(path)
        print(f"  ✓  {filename}")

    print(f"\nSample invoices written to {INBOX_DIR}")
    print("\nCode paths covered:")
    print("  email_attachment_clean.pdf   → processed/   (all fields + GL match)")
    print("  email_attachment_resend.pdf  → duplicate_files/  (exact hash match)")
    print("  fax_scanned.pdf              → processed or needs_review  (OCR path)")
    print("  email_untagged_vendor.pdf    → needs_review  (no GL rule)")
    print("  email_missing_fields.pdf     → needs_review  (missing fields)")
    print("\nNow run: python main.py --no-email --no-qbo")


if __name__ == "__main__":
    main()
