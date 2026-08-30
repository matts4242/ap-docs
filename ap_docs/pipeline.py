"""
AP-Docs pipeline orchestrator.

Wires all stages together in order:

  Stage 1  Email ingestion (IMAP → data/inbox/)        [skippable]
  Stage 2  PDF processing (extract → parse → tag → dedup → ledger → file)
  Stage 3  Approval routing (ledger rows → approval_queue.csv)
  Stage 4  Approver notifications (SMTP emails)         [skippable]
  Stage 5  QBO sync (approved invoices → QuickBooks Online Bills) [skippable]

Each stage is isolated in its own module and can be run or tested
independently. A failure in any optional stage is logged and the pipeline
continues — a broken mailbox or missing QBO credentials should never prevent
the core PDF processing from completing.

Run via:
    python -m ap_docs          (uses CLI flags from __main__.py)
    python main.py             (thin entry point at project root)
"""

import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ap_docs.config import (
    DUPLICATE_DIR,
    EMAIL_CONFIG,
    INBOX_DIR,
    LEDGER_PATH,
    PROCESSED_DIR,
    REVIEW_DIR,
    SMTP_CONFIG,
)
from ap_docs.extract import extract_text
from ap_docs.ledger import (
    append_entry,
    file_hash,
    find_logical_duplicate,
    is_already_processed,
    load_ledger,
)
from ap_docs.parse_fields import ParsedInvoice, parse_invoice_text
from ap_docs.tagging import GLRule, TagResult, load_rules, suggest_tag
from ap_docs.approval import route_pending_invoices

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Filename utilities
# ---------------------------------------------------------------------------

def _safe_part(value: Optional[str], fallback: str) -> str:
    if not value:
        return fallback
    cleaned = re.sub(r"[^A-Za-z0-9\-]+", "_", value).strip("_")
    return cleaned[:40] or fallback


def _build_filename(parsed: ParsedInvoice, original: Path) -> str:
    vendor  = _safe_part(parsed.vendor, "UnknownVendor")
    inv_num = _safe_part(parsed.invoice_number, "NoInvoiceNum")
    date    = _safe_part(parsed.invoice_date, "NoDate")
    return f"{vendor}_{inv_num}_{date}{original.suffix.lower()}"


def _unique_dest(dest_dir: Path, filename: str) -> Path:
    dest = dest_dir / filename
    stem, suffix = dest.stem, dest.suffix
    counter = 1
    while dest.exists():
        dest = dest_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    return dest


# ---------------------------------------------------------------------------
# Status determination
# ---------------------------------------------------------------------------

def determine_status(
    parsed: ParsedInvoice,
    tag:    TagResult,
    dup:    Optional[dict],
) -> tuple[str, str]:
    """
    Determine (status, review_reason) for a processed invoice.

    Priority:
      duplicate_of → possible_duplicate (dup wins regardless of other flags)
      missing_fields / no_gl_match → needs_review
      nothing wrong → ok

    All reasons are always recorded in review_reason so nothing is silently lost,
    even when a duplicate is the primary routing decision.
    """
    reasons: list[str] = []

    if parsed.needs_review:
        reasons.append("missing_fields:" + ",".join(parsed.missing_fields))
    if not tag.matched:
        reasons.append("no_gl_match")

    if dup:
        reasons.insert(0, "duplicate_of:" + dup.get("filename", ""))
        return "possible_duplicate", "; ".join(reasons)

    if reasons:
        return "needs_review", "; ".join(reasons)

    return "ok", ""


# ---------------------------------------------------------------------------
# Single-file processor
# ---------------------------------------------------------------------------

_EMPTY_ENTRY_BASE = {
    "vendor": "", "invoice_number": "", "invoice_date": "",
    "due_date": "", "total_amount": "", "gl_code": "", "cost_center": "",
    "extraction_method": "", "review_reason": "",
    "qbo_synced": "False", "qbo_bill_id": "",
}


def process_file(
    pdf_path:  Path,
    ledger:    list[dict],
    gl_rules:  list[GLRule],
) -> dict:
    """
    Process a single PDF through the full extraction → ledger pipeline.

    Returns the ledger entry dict that was written.
    """
    hash_value = file_hash(pdf_path)

    # ── Exact-duplicate file (identical bytes already processed) ──────────
    if is_already_processed(hash_value, ledger):
        dest = _unique_dest(DUPLICATE_DIR, pdf_path.name)
        shutil.move(str(pdf_path), str(dest))
        entry = {
            **_EMPTY_ENTRY_BASE,
            "processed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "filename":     dest.name,
            "status":       "duplicate_file",
            "review_reason": "exact_file_already_processed",
            "file_hash":    hash_value,
        }
        append_entry(entry)
        ledger.append(entry)
        return entry

    # ── Normal processing path ────────────────────────────────────────────
    text, method = extract_text(pdf_path)
    parsed  = parse_invoice_text(text)
    tag     = suggest_tag(parsed.vendor, gl_rules)
    dup     = find_logical_duplicate(
        parsed.vendor, parsed.invoice_number, parsed.total_amount, ledger
    )
    status, review_reason = determine_status(parsed, tag, dup)

    dest_dir = PROCESSED_DIR if status == "ok" else REVIEW_DIR
    dest     = _unique_dest(dest_dir, _build_filename(parsed, pdf_path))
    shutil.move(str(pdf_path), str(dest))

    entry = {
        "processed_at":     datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "filename":         dest.name,
        "vendor":           parsed.vendor or "",
        "invoice_number":   parsed.invoice_number or "",
        "invoice_date":     parsed.invoice_date or "",
        "due_date":         parsed.due_date or "",
        "total_amount":     parsed.total_amount or "",
        "gl_code":          tag.gl_code or "",
        "cost_center":      tag.cost_center or "",
        "extraction_method": method,
        "status":           status,
        "review_reason":    review_reason,
        "file_hash":        hash_value,
        "qbo_synced":       "False",
        "qbo_bill_id":      "",
    }
    append_entry(entry)
    ledger.append(entry)
    return entry


# ---------------------------------------------------------------------------
# Pipeline runner
# ---------------------------------------------------------------------------

def run(
    skip_email:  bool = False,
    skip_notify: bool = False,
    skip_qbo:    bool = False,
) -> None:
    """
    Execute the full AP-Docs pipeline.

    Args:
        skip_email:  Skip IMAP email ingestion (use PDFs already in inbox/).
        skip_notify: Skip approver notification emails.
        skip_qbo:    Skip QuickBooks Online sync.
    """

    # ── Stage 1: Email ingestion ──────────────────────────────────────────
    if skip_email:
        logger.info("Stage 1: email ingestion skipped (--no-email).")
    else:
        logger.info("Stage 1: fetching invoice emails…")
        try:
            from ap_docs.email_ingestion import run_email_fetch
            count, _ = run_email_fetch(EMAIL_CONFIG)
            logger.info("  %d PDF(s) downloaded from email.", count)
        except Exception as e:
            logger.error("Email ingestion failed: %s", e)
            logger.info("  Continuing with any PDFs already in inbox/.")

    # ── Stage 2: Process inbox PDFs ───────────────────────────────────────
    ledger   = load_ledger()
    gl_rules = load_rules()
    pdfs     = sorted(INBOX_DIR.glob("*.pdf"))

    if not pdfs:
        logger.info("Stage 2: no PDFs found in %s.", INBOX_DIR)
    else:
        logger.info("Stage 2: processing %d PDF(s)…", len(pdfs))
        for pdf_path in pdfs:
            result = process_file(pdf_path, ledger, gl_rules)
            flag   = " ⚑" if result["status"] not in ("ok", "duplicate_file") else ""
            logger.info("  %-50s → %s%s", result["filename"], result["status"], flag)

    # ── Stage 3: Route invoices for approval ──────────────────────────────
    logger.info("Stage 3: routing invoices for approval…")
    # Reload ledger to include anything just written in Stage 2
    ledger = load_ledger()
    new_entries_before = _queue_row_count()
    submitted = route_pending_invoices(ledger)
    new_entries = _new_queue_rows(new_entries_before)
    logger.info("  %d new invoice(s) added to approval queue.", submitted)

    # ── Stage 4: Approver notifications ───────────────────────────────────
    if skip_notify:
        logger.info("Stage 4: notifications skipped (--no-notify).")
    elif submitted > 0:
        logger.info("Stage 4: sending approver notifications…")
        try:
            from ap_docs.notifier import notify_approvers
            sent, failed = notify_approvers(new_entries, SMTP_CONFIG)
            logger.info("  Sent: %d  Failed: %d", sent, failed)
        except Exception as e:
            logger.error("Notification stage failed: %s", e)
    else:
        logger.info("Stage 4: no new queue entries — notifications skipped.")

    # ── Stage 5: QBO sync ─────────────────────────────────────────────────
    if skip_qbo:
        logger.info("Stage 5: QBO sync skipped (--no-qbo).")
    else:
        logger.info("Stage 5: syncing approved invoices to QuickBooks Online…")
        try:
            from ap_docs.qbo_sync import sync_approved_to_qbo
            synced, failed = sync_approved_to_qbo()
            logger.info("  Synced: %d  Failed: %d", synced, failed)
        except Exception as e:
            logger.error("QBO sync failed: %s", e)

    # ── Summary ───────────────────────────────────────────────────────────
    _print_summary()


# ---------------------------------------------------------------------------
# Helpers for new-queue-entry tracking
# ---------------------------------------------------------------------------

def _queue_row_count() -> int:
    from ap_docs.config import APPROVAL_QUEUE_PATH
    import csv
    if not APPROVAL_QUEUE_PATH.exists():
        return 0
    with open(APPROVAL_QUEUE_PATH, newline="", encoding="utf-8") as f:
        return sum(1 for _ in csv.DictReader(f))


def _new_queue_rows(count_before: int) -> list[dict]:
    """Return queue rows added after count_before."""
    from ap_docs.config import APPROVAL_QUEUE_PATH
    import csv
    if not APPROVAL_QUEUE_PATH.exists():
        return []
    with open(APPROVAL_QUEUE_PATH, newline="", encoding="utf-8") as f:
        all_rows = list(csv.DictReader(f))
    return all_rows[count_before:]


def _print_summary() -> None:
    from ap_docs.config import APPROVAL_QUEUE_PATH
    sep = "─" * 58
    print(f"\n{sep}")
    print(f"  Ledger:          {LEDGER_PATH}")
    print(f"  Processed:       {PROCESSED_DIR}")
    print(f"  Needs review:    {REVIEW_DIR}")
    print(f"  Approval queue:  {APPROVAL_QUEUE_PATH}")
    print(sep)
