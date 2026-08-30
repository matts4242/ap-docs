"""
CSV-backed audit ledger for every invoice processed.

Two duplicate-detection strategies run independently:

  1. File hash (SHA-256) — catches the exact same file re-submitted,
     even under a different filename (re-sent email, re-scanned fax).

  2. Logical duplicate — catches the same INVOICE arriving as a different
     file (e.g. the vendor sent it twice, or it came via both email and
     portal). Matched on vendor + invoice_number + total_amount.

The ledger is append-only by design: nothing is ever deleted or updated
in place. QBO sync status (qbo_synced, qbo_bill_id) is the one exception —
those columns are updated in-place when an invoice is pushed to QuickBooks.

Schema note: adding columns is safe for brand-new ledgers. If a ledger.csv
from an older schema exists, its header won't auto-update — either start a
fresh file or add the missing columns to the existing header manually.
"""

import csv
import hashlib
import logging
from pathlib import Path
from typing import Optional

from ap_docs.config import LEDGER_PATH

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Column definitions — single source of truth for the ledger schema
# ---------------------------------------------------------------------------

FIELDNAMES: list[str] = [
    "processed_at",
    "filename",
    "vendor",
    "invoice_number",
    "invoice_date",
    "due_date",
    "total_amount",
    "gl_code",
    "cost_center",
    "extraction_method",
    "status",
    "review_reason",
    "file_hash",
    "qbo_synced",
    "qbo_bill_id",
]


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def file_hash(path: Path) -> str:
    """
    Return the SHA-256 hex digest of the file's raw bytes.
    Used to detect exact-duplicate file re-submissions.
    """
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


# ---------------------------------------------------------------------------
# Read / write
# ---------------------------------------------------------------------------

def load_ledger(path: Path = LEDGER_PATH) -> list[dict]:
    """Load all ledger rows. Returns an empty list if the file doesn't exist yet."""
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append_entry(entry: dict, path: Path = LEDGER_PATH) -> None:
    """
    Append a single row to the ledger CSV.

    Writes the header on first call (when the file doesn't exist yet).
    Columns not present in FIELDNAMES are silently dropped; missing columns
    are written as empty strings.
    """
    write_header = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)

    # Normalise entry to match FIELDNAMES exactly
    row = {col: entry.get(col, "") for col in FIELDNAMES}

    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def update_qbo_status(
    filename: str,
    bill_id: str,
    path: Path = LEDGER_PATH,
) -> bool:
    """
    Update qbo_synced and qbo_bill_id for a ledger row identified by filename.

    Rewrites the entire file (necessary for CSV in-place editing). Returns
    True on success, False if the filename wasn't found.
    """
    if not path.exists():
        return False

    rows = load_ledger(path)
    updated = False
    for row in rows:
        if row.get("filename") == filename:
            row["qbo_synced"] = "True"
            row["qbo_bill_id"] = bill_id
            updated = True
            break

    if not updated:
        logger.warning("update_qbo_status: filename '%s' not found in ledger", filename)
        return False

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    return True


# ---------------------------------------------------------------------------
# Duplicate checks
# ---------------------------------------------------------------------------

def is_already_processed(hash_value: str, ledger: list[dict]) -> bool:
    """Return True if this exact file (by content hash) is already in the ledger."""
    return any(row.get("file_hash") == hash_value for row in ledger)


def find_logical_duplicate(
    vendor:         Optional[str],
    invoice_number: Optional[str],
    total_amount:   Optional[str],
    ledger:         list[dict],
) -> Optional[dict]:
    """
    Return the first ledger row that matches vendor + invoice_number + amount.

    Returns None if any of the three fields is empty (can't be confident
    without all three), or if no match is found.
    """
    if not (vendor and invoice_number and total_amount):
        return None

    v = vendor.strip().lower()
    n = invoice_number.strip().lower()
    a = total_amount.strip()

    for row in ledger:
        if (
            row.get("vendor", "").strip().lower() == v
            and row.get("invoice_number", "").strip().lower() == n
            and row.get("total_amount", "").strip() == a
        ):
            return row
    return None
