"""
IMAP-based email ingestion for AP-Docs.

Connects to a designated email folder (e.g. "Invoices"), downloads PDF
attachments, saves them to data/inbox/, and tracks which email UIDs have
already been processed to prevent re-downloads on the next run.

State is persisted in data/email_state.json. Only PDF attachments are
downloaded; other attachment types are logged and skipped.

Configuration lives in config.py; the email password must be set via the
EMAIL_PASSWORD environment variable — never hardcoded here.

For Gmail: create a dedicated label (e.g. "Invoices") and configure a
filter to route incoming vendor emails there. Use an App Password, not
your regular Google account password.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from imap_tools import AND, MailBox

from ap_docs.config import INBOX_DIR, EMAIL_STATE_PATH

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# State persistence
# ---------------------------------------------------------------------------

def _load_state() -> dict:
    if not EMAIL_STATE_PATH.exists():
        return {"last_check": None, "processed_uids": []}
    with open(EMAIL_STATE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_state(state: dict) -> None:
    EMAIL_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(EMAIL_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


# ---------------------------------------------------------------------------
# Safe filename helper
# ---------------------------------------------------------------------------

def _safe_dest_path(inbox_dir: Path, filename: str) -> Path:
    """
    Return a unique path in inbox_dir for the given filename.
    Appends a counter suffix if a file with that name already exists.
    """
    dest = inbox_dir / filename
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    counter = 1
    while dest.exists():
        dest = inbox_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    return dest


# ---------------------------------------------------------------------------
# Core fetch function
# ---------------------------------------------------------------------------

def fetch_invoice_emails(
    imap_server:   str,
    email_address: str,
    password:      str,
    folder_name:   str = "Invoices",
    mark_as_read:  bool = True,
) -> tuple[int, list[str]]:
    """
    Connect to IMAP, download PDF attachments from folder_name into inbox/.

    Args:
        imap_server:   e.g. "imap.gmail.com"
        email_address: the mailbox to connect to
        password:      app password or account password
        folder_name:   IMAP folder/label to watch
        mark_as_read:  whether to mark processed emails as SEEN

    Returns:
        (files_downloaded, saved_filenames)
    """
    state = _load_state()
    processed_uids: set[str] = set(state.get("processed_uids", []))

    files_downloaded = 0
    saved_filenames: list[str] = []

    try:
        with MailBox(imap_server).login(email_address, password) as mailbox:
            try:
                mailbox.folder.set(folder_name)
            except Exception as e:
                logger.error("Folder '%s' not found or inaccessible: %s", folder_name, e)
                return 0, []

            for msg in mailbox.fetch(AND(seen=False)):
                uid = str(msg.uid)

                if uid in processed_uids:
                    logger.debug("Skipping already-processed UID %s", uid)
                    continue

                for att in msg.attachments:
                    fname = att.filename or ""
                    if not fname.lower().endswith(".pdf"):
                        if fname:
                            logger.debug("Skipping non-PDF attachment: %s", fname)
                        continue

                    dest = _safe_dest_path(INBOX_DIR, fname)
                    dest.write_bytes(att.payload)

                    logger.info("Downloaded: %s (from %s)", fname, msg.from_)
                    saved_filenames.append(dest.name)
                    files_downloaded += 1

                processed_uids.add(uid)

                if mark_as_read:
                    try:
                        mailbox.flag(msg.uid, "\\Seen", True)
                    except Exception as e:
                        logger.warning("Could not mark UID %s as read: %s", uid, e)

    except Exception as e:
        logger.error("Email fetch failed: %s", e)
        raise

    finally:
        state["processed_uids"] = list(processed_uids)
        state["last_check"] = datetime.now(timezone.utc).isoformat()
        _save_state(state)

    return files_downloaded, saved_filenames


# ---------------------------------------------------------------------------
# Convenience wrapper
# ---------------------------------------------------------------------------

def run_email_fetch(config: dict) -> tuple[int, list[str]]:
    """
    Pull EMAIL_CONFIG from config.py and run fetch_invoice_emails.

    Typical usage in main.py:
        from ap_docs.email_ingestion import run_email_fetch
        from ap_docs.config import EMAIL_CONFIG
        run_email_fetch(EMAIL_CONFIG)
    """
    count, files = fetch_invoice_emails(
        imap_server   = config.get("imap_server", ""),
        email_address = config.get("email_address", ""),
        password      = config.get("password", ""),
        folder_name   = config.get("folder_name", "Invoices"),
        mark_as_read  = config.get("mark_as_read", True),
    )
    logger.info("Email ingestion complete: %d PDF(s) downloaded", count)
    return count, files
