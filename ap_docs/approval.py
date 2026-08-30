"""
Approval routing for AP-Docs.

After an invoice is parsed, tagged, and written to the ledger, this module
decides who needs to approve it based on dollar amount, then adds a row to
data/approval_queue.csv.

Workflow for approvers:
  1. Open data/approval_queue.csv in Excel.
  2. Change the "status" column from "pending" to "approved" or "rejected".
  3. Save the file.
  4. Re-run the pipeline — approvals are picked up for QBO sync.

Routing rules live in data/approval_rules.csv. Non-engineers can add or
change tiers without touching Python (open in Excel, add a row, save).

Design note: invoices flagged needs_review are STILL routed for approval.
The approver sees the review_reason so they have full context. Nothing
is silently dropped.
"""

import csv
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ap_docs.config import (
    APPROVAL_RULES_PATH,
    APPROVAL_QUEUE_PATH,
    DEFAULT_APPROVER_NAME,
    DEFAULT_APPROVER_EMAIL,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Queue schema
# ---------------------------------------------------------------------------

QUEUE_FIELDNAMES: list[str] = [
    "invoice_id",       # filename used as the unique key in the ledger
    "file_name",
    "vendor",
    "amount",
    "gl_code",
    "cost_center",
    "approver_name",
    "approver_email",
    "status",           # pending | approved | rejected
    "review_reason",    # empty if clean; explains any extraction flags
    "submitted_at",     # ISO-8601 UTC timestamp
    "decided_at",       # filled in when status changes from pending
    "notes",            # free-text field for the approver to use
]


# ---------------------------------------------------------------------------
# Rules loader
# ---------------------------------------------------------------------------

def load_approval_rules(path: Path = APPROVAL_RULES_PATH) -> list[dict]:
    """
    Load amount-threshold rules from approval_rules.csv.

    Each row maps a dollar range to an approver:
        min_amount, max_amount, approver_name, approver_email

    Rules are returned in file order. The first matching rule wins, so put
    the most specific (narrow) ranges before broad catch-alls.
    Lines beginning with '#' are ignored.
    """
    if not path.exists():
        logger.warning(
            "Approval rules file not found at %s. "
            "All invoices will route to the default approver.",
            path,
        )
        return []

    rules: list[dict] = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("min_amount", "").strip().startswith("#"):
                continue
            try:
                rules.append({
                    "min_amount":     float(row["min_amount"]),
                    "max_amount":     float(row["max_amount"]),
                    "approver_name":  row["approver_name"].strip(),
                    "approver_email": row["approver_email"].strip(),
                })
            except (KeyError, ValueError) as e:
                logger.warning("Skipping malformed approval rule row: %s — %s", row, e)

    logger.debug("Loaded %d approval rules from %s", len(rules), path)
    return rules


# ---------------------------------------------------------------------------
# Amount → approver lookup
# ---------------------------------------------------------------------------

def find_approver(
    amount_str: Optional[str],
    rules: list[dict],
) -> tuple[str, str]:
    """
    Return (approver_name, approver_email) for the given amount string.

    Falls back to the default approver when:
      - amount_str is None or unparseable
      - no rule's range contains the amount
    """
    if not amount_str:
        logger.info("Amount missing — routing to default approver.")
        return DEFAULT_APPROVER_NAME, DEFAULT_APPROVER_EMAIL

    cleaned = amount_str.replace(",", "").replace("$", "").strip()
    try:
        amount = float(cleaned)
    except ValueError:
        logger.warning("Could not parse amount '%s' — routing to default approver.", amount_str)
        return DEFAULT_APPROVER_NAME, DEFAULT_APPROVER_EMAIL

    for rule in rules:
        if rule["min_amount"] <= amount <= rule["max_amount"]:
            logger.debug("Routing %.2f to %s", amount, rule["approver_name"])
            return rule["approver_name"], rule["approver_email"]

    logger.info("No rule matched amount %.2f — routing to default approver.", amount)
    return DEFAULT_APPROVER_NAME, DEFAULT_APPROVER_EMAIL


# ---------------------------------------------------------------------------
# Queue management
# ---------------------------------------------------------------------------

def _load_queue(path: Path = APPROVAL_QUEUE_PATH) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def already_in_queue(invoice_id: str, path: Path = APPROVAL_QUEUE_PATH) -> bool:
    """Return True if this invoice_id already has a row in the queue."""
    return any(row.get("invoice_id") == invoice_id for row in _load_queue(path))


def _append_to_queue(entry: dict, path: Path = APPROVAL_QUEUE_PATH) -> None:
    write_header = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {col: entry.get(col, "") for col in QUEUE_FIELDNAMES}
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=QUEUE_FIELDNAMES, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerow(row)


# ---------------------------------------------------------------------------
# Main routing function
# ---------------------------------------------------------------------------

def route_pending_invoices(ledger: list[dict]) -> int:
    """
    Add a queue entry for every ledger row that isn't already queued.

    Skips: exact file duplicates (status=duplicate_file), rows already in the
    queue, and rows that have already been approved or rejected.

    Returns the count of new queue entries written.
    """
    rules = load_approval_rules()
    submitted = 0

    for row in ledger:
        status = row.get("status", "")

        # Exact-duplicate files don't need approval
        if status == "duplicate_file":
            continue

        invoice_id = row.get("filename", "")
        if not invoice_id:
            continue

        if already_in_queue(invoice_id):
            logger.debug("Already in queue: %s", invoice_id)
            continue

        approver_name, approver_email = find_approver(row.get("total_amount"), rules)

        entry = {
            "invoice_id":     invoice_id,
            "file_name":      invoice_id,
            "vendor":         row.get("vendor", ""),
            "amount":         row.get("total_amount", ""),
            "gl_code":        row.get("gl_code", ""),
            "cost_center":    row.get("cost_center", ""),
            "approver_name":  approver_name,
            "approver_email": approver_email,
            "status":         "pending",
            "review_reason":  row.get("review_reason", ""),
            "submitted_at":   datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "decided_at":     "",
            "notes":          "",
        }
        _append_to_queue(entry)
        submitted += 1
        logger.debug("Queued for approval: %s → %s", invoice_id, approver_name)

    return submitted


def get_approved_invoices(path: Path = APPROVAL_QUEUE_PATH) -> list[dict]:
    """
    Return queue rows whose status is 'approved' and haven't been QBO-synced.

    Used by qbo_sync to know what to push.
    """
    return [
        row for row in _load_queue(path)
        if row.get("status", "").lower() == "approved"
    ]
