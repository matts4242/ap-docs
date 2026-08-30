"""
Unit tests for parse_fields.py.

Tests cover: successful extraction of all fields, partial extraction with
correct missing_fields population, and the needs_review property.
"""

import pytest
from ap_docs.parse_fields import parse_invoice_text, ParsedInvoice


CLEAN_INVOICE = """
Northwind Office Supply
123 Commerce Drive
Portland, OR 97201

INVOICE

Invoice Number: INV-2026-0587
Invoice Date: 01/15/2026
Due Date: 02/15/2026

Bill To: Acme Client Co.

Description         Qty    Amount
Widgets (10-pack)    1   $1,000.00
Shipping             1      $45.67

Subtotal: $1,045.67
Total Due: $1,245.67
"""

SCANNED_INVOICE = """
Ferro Steel Fabrication
Invoice Number: 8842
Invoice Date: 01/20/2026
Due Date: 02/19/2026
Total Due: $3,410.00
"""

MISSING_FIELDS_INVOICE = """
Summit Consulting Group
Invoice Date: 01/25/2026
Thank you for your business.
"""


class TestParseCleanInvoice:
    def setup_method(self):
        self.result = parse_invoice_text(CLEAN_INVOICE)

    def test_vendor_extracted(self):
        assert self.result.vendor == "Northwind Office Supply"

    def test_invoice_number_extracted(self):
        assert self.result.invoice_number == "INV-2026-0587"

    def test_invoice_date_extracted(self):
        assert self.result.invoice_date == "01/15/2026"

    def test_due_date_extracted(self):
        assert self.result.due_date == "02/15/2026"

    def test_total_amount_extracted(self):
        assert self.result.total_amount == "1,245.67"

    def test_no_missing_fields(self):
        assert self.result.missing_fields == []

    def test_does_not_need_review(self):
        assert not self.result.needs_review

    def test_total_not_subtotal(self):
        # Confirms we captured Total Due (1,245.67) not Subtotal (1,045.67)
        assert self.result.total_amount == "1,245.67"


class TestParseScannedInvoice:
    def setup_method(self):
        self.result = parse_invoice_text(SCANNED_INVOICE)

    def test_vendor_extracted(self):
        assert self.result.vendor == "Ferro Steel Fabrication"

    def test_invoice_number_extracted(self):
        assert self.result.invoice_number == "8842"

    def test_total_extracted(self):
        assert self.result.total_amount == "3,410.00"

    def test_no_missing_fields(self):
        assert self.result.missing_fields == []


class TestParseMissingFields:
    def setup_method(self):
        self.result = parse_invoice_text(MISSING_FIELDS_INVOICE)

    def test_needs_review(self):
        assert self.result.needs_review

    def test_missing_invoice_number(self):
        assert "invoice_number" in self.result.missing_fields

    def test_missing_total(self):
        assert "total_amount" in self.result.missing_fields

    def test_vendor_present(self):
        assert self.result.vendor == "Summit Consulting Group"

    def test_date_present(self):
        assert self.result.invoice_date == "01/25/2026"


class TestParseEmptyText:
    def test_all_fields_missing_on_empty_input(self):
        result = parse_invoice_text("")
        assert result.needs_review
        assert set(result.missing_fields) == {"vendor", "invoice_number", "invoice_date", "total_amount"}
