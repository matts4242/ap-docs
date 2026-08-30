"""
Unit tests for tagging, ledger duplicate detection, and approval routing.
"""

import csv
import tempfile
from pathlib import Path

import pytest

from ap_docs.tagging import GLRule, TagResult, suggest_tag, load_rules
from ap_docs.ledger import file_hash, find_logical_duplicate, is_already_processed
from ap_docs.approval import find_approver, load_approval_rules


# ---------------------------------------------------------------------------
# Tagging tests
# ---------------------------------------------------------------------------

RULES = [
    GLRule("Northwind Office Supply", "6100", "Office Supplies", "ADMIN"),
    GLRule("Ferro Steel", "5400", "Raw Materials - Steel", "PROD"),
    GLRule("Acme", "6200", "Professional Services", "ADMIN"),
]


class TestSuggestTag:
    def test_exact_match(self):
        result = suggest_tag("Northwind Office Supply", RULES)
        assert result.matched
        assert result.gl_code == "6100"
        assert result.cost_center == "ADMIN"

    def test_partial_match_rule_in_vendor(self):
        # Rule "Ferro Steel" is a substring of "Ferro Steel & Fabrication"
        result = suggest_tag("Ferro Steel & Fabrication", RULES)
        assert result.matched
        assert result.gl_code == "5400"

    def test_partial_match_vendor_in_rule(self):
        # Rule "Northwind Office Supply" contains "Northwind"
        result = suggest_tag("Northwind", RULES)
        assert result.matched
        assert result.gl_code == "6100"

    def test_no_match(self):
        result = suggest_tag("Cascade Print & Signage", RULES)
        assert not result.matched
        assert result.gl_code is None

    def test_none_vendor(self):
        result = suggest_tag(None, RULES)
        assert not result.matched

    def test_empty_vendor(self):
        result = suggest_tag("", RULES)
        assert not result.matched

    def test_case_insensitive(self):
        result = suggest_tag("NORTHWIND OFFICE SUPPLY", RULES)
        assert result.matched
        assert result.gl_code == "6100"

    def test_first_rule_wins(self):
        # "Acme" matches the third rule, not earlier ones
        result = suggest_tag("Acme Widgets", RULES)
        assert result.matched
        assert result.gl_code == "6200"


class TestLoadRules:
    def test_loads_from_csv(self, tmp_path):
        csv_file = tmp_path / "gl_rules.csv"
        csv_file.write_text(
            "vendor_match,gl_code,gl_description,cost_center\n"
            "Northwind,6100,Office Supplies,ADMIN\n"
        )
        rules = load_rules(csv_file)
        assert len(rules) == 1
        assert rules[0].gl_code == "6100"

    def test_missing_file_returns_empty(self, tmp_path):
        rules = load_rules(tmp_path / "nonexistent.csv")
        assert rules == []

    def test_comment_rows_skipped(self, tmp_path):
        csv_file = tmp_path / "gl_rules.csv"
        csv_file.write_text(
            "vendor_match,gl_code,gl_description,cost_center\n"
            "# This is a comment\n"
            "Northwind,6100,Office Supplies,ADMIN\n"
        )
        rules = load_rules(csv_file)
        assert len(rules) == 1


# ---------------------------------------------------------------------------
# Ledger duplicate detection tests
# ---------------------------------------------------------------------------

LEDGER = [
    {
        "filename": "Northwind_INV-2026-0587_01-15-2026.pdf",
        "vendor": "Northwind Office Supply",
        "invoice_number": "INV-2026-0587",
        "total_amount": "1,245.67",
        "file_hash": "abc123",
        "status": "ok",
    }
]


class TestDuplicateDetection:
    def test_detects_hash_duplicate(self):
        assert is_already_processed("abc123", LEDGER)

    def test_no_hash_duplicate(self):
        assert not is_already_processed("different_hash", LEDGER)

    def test_detects_logical_duplicate(self):
        dup = find_logical_duplicate(
            "Northwind Office Supply", "INV-2026-0587", "1,245.67", LEDGER
        )
        assert dup is not None
        assert dup["filename"] == "Northwind_INV-2026-0587_01-15-2026.pdf"

    def test_no_logical_duplicate_different_amount(self):
        dup = find_logical_duplicate(
            "Northwind Office Supply", "INV-2026-0587", "999.99", LEDGER
        )
        assert dup is None

    def test_no_logical_duplicate_different_number(self):
        dup = find_logical_duplicate(
            "Northwind Office Supply", "INV-2026-0001", "1,245.67", LEDGER
        )
        assert dup is None

    def test_none_fields_return_none(self):
        assert find_logical_duplicate(None, "INV-001", "100.00", LEDGER) is None
        assert find_logical_duplicate("Acme", None, "100.00", LEDGER) is None
        assert find_logical_duplicate("Acme", "INV-001", None, LEDGER) is None

    def test_case_insensitive_vendor_match(self):
        dup = find_logical_duplicate(
            "NORTHWIND OFFICE SUPPLY", "INV-2026-0587", "1,245.67", LEDGER
        )
        assert dup is not None


# ---------------------------------------------------------------------------
# Approval routing tests
# ---------------------------------------------------------------------------

APPROVAL_RULES = [
    {"min_amount": 0.0,     "max_amount": 4999.99,    "approver_name": "AP Supervisor",   "approver_email": "aps@co.com"},
    {"min_amount": 5000.0,  "max_amount": 24999.99,   "approver_name": "Finance Director", "approver_email": "fd@co.com"},
    {"min_amount": 25000.0, "max_amount": 9999999.99, "approver_name": "CFO",              "approver_email": "cfo@co.com"},
]


class TestFindApprover:
    def test_small_invoice_to_supervisor(self):
        name, email = find_approver("1,245.67", APPROVAL_RULES)
        assert name == "AP Supervisor"

    def test_mid_invoice_to_director(self):
        name, email = find_approver("8,500.00", APPROVAL_RULES)
        assert name == "Finance Director"

    def test_large_invoice_to_cfo(self):
        name, email = find_approver("50,000.00", APPROVAL_RULES)
        assert name == "CFO"

    def test_boundary_exactly_5000(self):
        name, email = find_approver("5,000.00", APPROVAL_RULES)
        assert name == "Finance Director"

    def test_none_amount_goes_to_default(self):
        name, email = find_approver(None, APPROVAL_RULES)
        # Falls back to default — just check it doesn't crash
        assert isinstance(name, str)
        assert isinstance(email, str)

    def test_unparseable_amount_goes_to_default(self):
        name, email = find_approver("not-a-number", APPROVAL_RULES)
        assert isinstance(name, str)

    def test_no_rules_goes_to_default(self):
        name, email = find_approver("1,000.00", [])
        assert isinstance(name, str)
