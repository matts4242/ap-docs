"""
QuickBooks Online sync for AP-Docs.

Reads the approval queue for invoices with status="approved", then creates
a Bill in QBO for each one via the REST API. Only invoices not yet synced
(qbo_synced != "True" in the ledger) are processed.

On success: the ledger row is updated with qbo_synced=True and the QBO Bill ID.
On failure: the error is logged; the invoice remains pending for the next run.

OAuth 2.0 flow:
  QBO access tokens expire after 1 hour. This module exchanges the long-lived
  refresh_token for a fresh access_token at the start of every sync run.
  You only need to complete the initial OAuth dance once; after that, the
  refresh token handles everything automatically.

Credentials come from environment variables via config.py — never hardcoded.
"""

import logging
import re
from datetime import datetime, timezone
from typing import Optional

import requests

from ap_docs.config import APPROVAL_QUEUE_PATH, LEDGER_PATH, QBO_CONFIG
from ap_docs.ledger import load_ledger, update_qbo_status

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# QBO API endpoints
# ---------------------------------------------------------------------------

_TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"


def _base_url(sandbox: bool) -> str:
    env = "sandbox" if sandbox else "production"
    return f"https://{env}-quickbooks.api.intuit.com"


# ---------------------------------------------------------------------------
# OAuth 2.0: exchange refresh_token → access_token
# ---------------------------------------------------------------------------

def get_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    """
    Exchange a long-lived refresh_token for a short-lived access_token.
    Raises RuntimeError on failure (wrong credentials, expired/revoked token).
    """
    resp = requests.post(
        _TOKEN_URL,
        auth=(client_id, client_secret),
        data={"grant_type": "refresh_token", "refresh_token": refresh_token},
        timeout=15,
    )
    if not resp.ok:
        raise RuntimeError(
            f"QBO token refresh failed ({resp.status_code}): {resp.text}"
        )
    return resp.json()["access_token"]


# ---------------------------------------------------------------------------
# QBO entity lookups
# ---------------------------------------------------------------------------

def _query(base_url: str, realm_id: str, headers: dict, sql: str) -> list[dict]:
    """Run a QBO query and return the first result collection."""
    resp = requests.get(
        f"{base_url}/v3/company/{realm_id}/query",
        headers=headers,
        params={"query": sql},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json().get("QueryResponse", {})
    # QueryResponse contains exactly one key for the entity type
    for v in data.values():
        if isinstance(v, list):
            return v
    return []


def fetch_vendors(base_url: str, realm_id: str, headers: dict) -> dict[str, str]:
    """Return {vendor_name_lower: vendor_id} for all active vendors."""
    rows = _query(
        base_url, realm_id, headers,
        "SELECT Id, DisplayName FROM Vendor WHERE Active = true MAXRESULTS 1000",
    )
    return {r["DisplayName"].strip().lower(): r["Id"] for r in rows}


def fetch_expense_accounts(base_url: str, realm_id: str, headers: dict) -> dict[str, str]:
    """Return {account_name_lower: account_id} for all active expense accounts."""
    rows = _query(
        base_url, realm_id, headers,
        "SELECT Id, Name FROM Account WHERE Active = true "
        "AND AccountType = 'Expense' MAXRESULTS 1000",
    )
    return {r["Name"].strip().lower(): r["Id"] for r in rows}


# ---------------------------------------------------------------------------
# Date formatting
# ---------------------------------------------------------------------------

_DATE_PATTERNS = [
    (r"(\d{4})-(\d{2})-(\d{2})", "{0}-{1}-{2}"),           # already ISO
    (r"(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})", "{2}-{0:02d}-{1:02d}"),  # MM/DD/YYYY
    (r"(\d{1,2})[/\-](\d{1,2})[/\-](\d{2})", "{2}-{0:02d}-{1:02d}"),  # MM/DD/YY
]


def _to_qbo_date(raw: Optional[str]) -> Optional[str]:
    """Convert any date string to QBO's required YYYY-MM-DD format."""
    if not raw:
        return None
    for pattern, fmt in _DATE_PATTERNS:
        m = re.match(pattern, raw.strip())
        if m:
            parts = [int(g) for g in m.groups()]
            # Handle 2-digit years
            if len(str(parts[-1 if "YYYY" not in fmt else 0])) == 2:
                parts[-1 if "YYYY" not in fmt else 0] += 2000
            try:
                return fmt.format(*parts)
            except (IndexError, ValueError):
                pass
    logger.warning("Could not parse date '%s' for QBO; omitting.", raw)
    return None


def _parse_amount(raw: Optional[str]) -> float:
    if not raw:
        return 0.0
    try:
        return float(raw.replace(",", "").replace("$", "").strip())
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------
# Build QBO Bill payload
# ---------------------------------------------------------------------------

def build_bill_payload(
    invoice: dict,
    vendor_id: str,
    account_id: str,
) -> dict:
    """
    Map ledger fields to a QBO Bill object.

    QBO minimum required fields: VendorRef, Line (at least one).
    We also send TxnDate, DueDate, and DocNumber when available.
    """
    payload: dict = {
        "VendorRef": {"value": vendor_id},
        "Line": [
            {
                "Amount": _parse_amount(invoice.get("total_amount")),
                "DetailType": "AccountBasedExpenseLineDetail",
                "AccountBasedExpenseLineDetail": {
                    "AccountRef": {"value": account_id}
                },
            }
        ],
    }

    txn_date = _to_qbo_date(invoice.get("invoice_date"))
    due_date = _to_qbo_date(invoice.get("due_date"))
    doc_num  = invoice.get("invoice_number") or invoice.get("invoice_id")

    if txn_date:
        payload["TxnDate"] = txn_date
    if due_date:
        payload["DueDate"] = due_date
    if doc_num:
        payload["DocNumber"] = doc_num[:21]  # QBO max length

    return payload


# ---------------------------------------------------------------------------
# Create a single Bill
# ---------------------------------------------------------------------------

def create_bill(
    base_url: str,
    realm_id: str,
    headers:  dict,
    payload:  dict,
) -> str:
    """
    POST a Bill to QBO and return the new Bill's Id.
    Raises requests.HTTPError on failure.
    """
    resp = requests.post(
        f"{base_url}/v3/company/{realm_id}/bill",
        json=payload,
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["Bill"]["Id"]


# ---------------------------------------------------------------------------
# Main sync entry point
# ---------------------------------------------------------------------------

def sync_approved_to_qbo(config: Optional[dict] = None) -> tuple[int, int]:
    """
    Push all approved, not-yet-synced invoices to QBO as Bills.

    Returns:
        (synced_count, failed_count)
    """
    cfg = config or QBO_CONFIG

    required = ("client_id", "client_secret", "refresh_token", "realm_id")
    missing = [k for k in required if not cfg.get(k)]
    if missing:
        logger.warning(
            "QBO sync skipped — missing config: %s. "
            "Set the corresponding environment variables.",
            ", ".join(missing),
        )
        return 0, 0

    # ── Load approved queue rows ──────────────────────────────────────────
    from ap_docs.approval import get_approved_invoices
    approved = get_approved_invoices(APPROVAL_QUEUE_PATH)

    # ── Cross-reference against ledger to skip already-synced rows ────────
    ledger = load_ledger(LEDGER_PATH)
    synced_filenames = {
        r["filename"] for r in ledger
        if r.get("qbo_synced", "").lower() == "true"
    }

    to_sync = [
        inv for inv in approved
        if inv.get("invoice_id") not in synced_filenames
    ]

    if not to_sync:
        logger.info("QBO sync: nothing to sync.")
        return 0, 0

    # ── Authenticate ──────────────────────────────────────────────────────
    try:
        access_token = get_access_token(
            cfg["client_id"], cfg["client_secret"], cfg["refresh_token"]
        )
    except RuntimeError as e:
        logger.error("QBO auth failed: %s", e)
        return 0, len(to_sync)

    realm_id = cfg["realm_id"]
    sandbox  = cfg.get("sandbox", True)
    base_url = _base_url(sandbox)

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept":        "application/json",
        "Content-Type":  "application/json",
    }

    # ── Pre-fetch QBO entity maps ─────────────────────────────────────────
    try:
        vendors  = fetch_vendors(base_url, realm_id, headers)
        accounts = fetch_expense_accounts(base_url, realm_id, headers)
    except requests.HTTPError as e:
        logger.error("Could not fetch QBO reference data: %s", e)
        return 0, len(to_sync)

    synced_count = 0
    failed_count = 0

    for inv in to_sync:
        invoice_id = inv.get("invoice_id", "")
        vendor_name = (inv.get("vendor") or "").strip().lower()
        gl_code     = (inv.get("gl_code") or "").strip().lower()

        vendor_id  = vendors.get(vendor_name)
        account_id = accounts.get(gl_code)

        if not vendor_id:
            logger.warning("QBO vendor not found for '%s' — skipping %s", vendor_name, invoice_id)
            failed_count += 1
            continue

        if not account_id:
            logger.warning("QBO account not found for GL '%s' — skipping %s", gl_code, invoice_id)
            failed_count += 1
            continue

        # Build ledger row dict for payload construction
        ledger_row = next(
            (r for r in ledger if r.get("filename") == invoice_id), inv
        )

        payload = build_bill_payload(ledger_row, vendor_id, account_id)

        try:
            bill_id = create_bill(base_url, realm_id, headers, payload)
            update_qbo_status(invoice_id, bill_id, LEDGER_PATH)
            logger.info("QBO Bill created: %s → Bill ID %s", invoice_id, bill_id)
            synced_count += 1
        except requests.HTTPError as e:
            logger.error("QBO Bill creation failed for %s: %s", invoice_id, e)
            failed_count += 1

    logger.info(
        "QBO sync complete: %d synced, %d failed", synced_count, failed_count
    )
    return synced_count, failed_count
