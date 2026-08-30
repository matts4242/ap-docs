"""
Approver email notifications for AP-Docs (Phase 4A).

Sends plain-text notification emails to approvers when new invoices land in
their queue. Uses stdlib smtplib only — no third-party email library needed.

Scope constraints (deliberate):
  - Plain text only, no HTML templates
  - No retry queue — failures are logged and the invoice stays pending
  - Notification state is not persisted; re-runs may re-notify
    (safe because approvers see the same pending rows in the CSV)
  - One email per approver per run (batched by approver_email)

To prevent re-notification, callers should pass only freshly-submitted
queue rows (the ones returned by route_pending_invoices, not the full queue).
"""

import logging
import smtplib
from collections import defaultdict
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate
from typing import Optional

from ap_docs.config import SMTP_CONFIG

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Email composition
# ---------------------------------------------------------------------------

def _build_invoice_summary(invoices: list[dict]) -> str:
    """Render a plain-text table of invoice rows for the email body."""
    lines = []
    for inv in invoices:
        vendor  = inv.get("vendor", "Unknown") or "Unknown"
        amount  = inv.get("amount", "—") or "—"
        gl      = inv.get("gl_code", "—") or "—"
        reason  = inv.get("review_reason", "") or ""
        flag    = "  ⚑ FLAGGED" if reason else ""

        lines.append(f"  • {vendor:<30}  ${amount:<12}  GL: {gl}{flag}")
        if reason:
            lines.append(f"    Reason: {reason}")

    return "\n".join(lines)


def _compose_email(
    to_name:    str,
    to_email:   str,
    invoices:   list[dict],
    from_address: str,
    from_name:  str,
) -> MIMEText:
    """Build a plain-text MIME message for one approver's batch."""
    count = len(invoices)
    subject = (
        f"Action required: {count} invoice{'s' if count != 1 else ''} pending your approval"
    )

    body_lines = [
        f"Hi {to_name},",
        "",
        f"You have {count} invoice{'s' if count != 1 else ''} pending approval in AP-Docs:",
        "",
        _build_invoice_summary(invoices),
        "",
        "To approve or reject:",
        "  1. Open  data/approval_queue.csv  in Excel.",
        "  2. Change the 'status' column to 'approved' or 'rejected'.",
        "  3. Save the file.",
        "  4. Reply to this email or notify AP when done.",
        "",
        "Invoices marked with ⚑ have been flagged for review — please examine",
        "the attached invoice before approving.",
        "",
        "— AP-Docs",
    ]

    msg = MIMEText("\n".join(body_lines), "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"]    = formataddr((from_name, from_address))
    msg["To"]      = formataddr((to_name, to_email))
    msg["Date"]    = formatdate(localtime=False)
    return msg


# ---------------------------------------------------------------------------
# SMTP send
# ---------------------------------------------------------------------------

def _send_message(
    msg:      MIMEText,
    to_email: str,
    config:   dict,
) -> bool:
    """
    Connect to SMTP, send a single message, disconnect.

    Returns True on success, False on any error. Errors are logged but not
    re-raised so one bad address doesn't abort the rest of the batch.
    """
    host     = config.get("host", "smtp.gmail.com")
    port     = int(config.get("port", 587))
    username = config.get("username", "")
    password = config.get("password", "")
    from_addr = config.get("from_address", username)

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if username and password:
                server.login(username, password)
            server.sendmail(from_addr, [to_email], msg.as_string())
        logger.info("Notification sent to %s", to_email)
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "SMTP authentication failed for %s. "
            "Check SMTP_USERNAME / SMTP_PASSWORD env vars.",
            username,
        )
    except smtplib.SMTPException as e:
        logger.error("SMTP error sending to %s: %s", to_email, e)
    except OSError as e:
        logger.error("Network error connecting to %s:%d — %s", host, port, e)

    return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def notify_approvers(
    new_queue_entries: list[dict],
    config: Optional[dict] = None,
) -> tuple[int, int]:
    """
    Send notification emails for freshly-submitted approval queue entries.

    Args:
        new_queue_entries: list of queue rows just added this pipeline run.
            Pass only new entries (not the full historical queue) to avoid
            spamming approvers with re-notifications.
        config: SMTP config dict; defaults to SMTP_CONFIG from config.py.

    Returns:
        (sent, failed) counts (one email per unique approver).
    """
    if not new_queue_entries:
        logger.debug("No new queue entries — skipping notifications.")
        return 0, 0

    smtp_cfg = config or SMTP_CONFIG

    if not smtp_cfg.get("password"):
        logger.warning(
            "SMTP_PASSWORD not set. Skipping email notifications. "
            "Set the SMTP_PASSWORD environment variable to enable."
        )
        return 0, 0

    # Group entries by approver so each approver gets one email
    by_approver: dict[str, list[dict]] = defaultdict(list)
    for entry in new_queue_entries:
        email = entry.get("approver_email", "").strip()
        if email:
            by_approver[email].append(entry)

    sent = 0
    failed = 0

    for approver_email, invoices in by_approver.items():
        approver_name = invoices[0].get("approver_name", approver_email)
        msg = _compose_email(
            to_name      = approver_name,
            to_email     = approver_email,
            invoices     = invoices,
            from_address = smtp_cfg.get("from_address", ""),
            from_name    = smtp_cfg.get("from_name", "AP-Docs"),
        )
        if _send_message(msg, approver_email, smtp_cfg):
            sent += 1
        else:
            failed += 1

    return sent, failed
