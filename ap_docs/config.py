"""
Central configuration for AP-Docs.

All paths, thresholds, and external credentials live here.
Every other module imports from this file — nothing hardcodes a path,
credential, or threshold anywhere else.

Credentials (email password, QBO secrets) must come from environment
variables. The .env.example file documents every required variable.
"""

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Project root and data layout
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

INBOX_DIR        = DATA_DIR / "inbox"           # new invoices land here
PROCESSED_DIR    = DATA_DIR / "processed"        # clean, fully-parsed invoices
REVIEW_DIR       = DATA_DIR / "needs_review"     # flagged for human attention
DUPLICATE_DIR    = DATA_DIR / "duplicate_files"  # exact-same file re-submitted

# Create all working directories on first import.
for _dir in (INBOX_DIR, PROCESSED_DIR, REVIEW_DIR, DUPLICATE_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------

LEDGER_PATH          = DATA_DIR / "ledger.csv"
GL_RULES_PATH        = DATA_DIR / "gl_rules.csv"
APPROVAL_RULES_PATH  = DATA_DIR / "approval_rules.csv"
APPROVAL_QUEUE_PATH  = DATA_DIR / "approval_queue.csv"
EMAIL_STATE_PATH     = DATA_DIR / "email_state.json"

# ---------------------------------------------------------------------------
# PDF extraction settings
# ---------------------------------------------------------------------------

# If native text extraction returns fewer characters than this, the PDF
# is treated as a scan/fax and OCR is used instead.
MIN_NATIVE_TEXT_CHARS = 40

# DPI for OCR rasterization. Higher = better accuracy, slower processing.
OCR_DPI = 300

# ---------------------------------------------------------------------------
# Email ingestion (IMAP)
# ---------------------------------------------------------------------------
# Set EMAIL_PASSWORD as an environment variable — never paste it here.
# For Gmail: use an App Password (Google Account → Security → App Passwords).

EMAIL_CONFIG = {
    "imap_server":   os.environ.get("EMAIL_IMAP_SERVER", "imap.gmail.com"),
    "email_address": os.environ.get("EMAIL_ADDRESS", "ap@yourcompany.com"),
    "password":      os.environ.get("EMAIL_PASSWORD", ""),
    "folder_name":   os.environ.get("EMAIL_FOLDER", "Invoices"),
    "mark_as_read":  True,
}

# ---------------------------------------------------------------------------
# Approval routing
# ---------------------------------------------------------------------------
# Invoices with no matching rule in approval_rules.csv go to this person.

DEFAULT_APPROVER_NAME  = os.environ.get("DEFAULT_APPROVER_NAME", "Controller")
DEFAULT_APPROVER_EMAIL = os.environ.get("DEFAULT_APPROVER_EMAIL", "controller@yourcompany.com")

# ---------------------------------------------------------------------------
# Notification (Phase 4A — outbound email via SMTP)
# ---------------------------------------------------------------------------
# SMTP is separate from IMAP above. For Gmail the credentials are often the
# same, but they're configured independently so you can use a different
# sending address (e.g. a no-reply alias).

SMTP_CONFIG = {
    "host":     os.environ.get("SMTP_HOST", "smtp.gmail.com"),
    "port":     int(os.environ.get("SMTP_PORT", "587")),
    "username": os.environ.get("SMTP_USERNAME", "ap@yourcompany.com"),
    "password": os.environ.get("SMTP_PASSWORD", ""),
    "from_address": os.environ.get("SMTP_FROM", "ap@yourcompany.com"),
    "from_name":    os.environ.get("SMTP_FROM_NAME", "AP-Docs"),
}

# ---------------------------------------------------------------------------
# QuickBooks Online (QBO)
# ---------------------------------------------------------------------------
# Obtain credentials at developer.intuit.com.
# Set sandbox=True while testing; flip to False for live data.

QBO_CONFIG = {
    "client_id":     os.environ.get("QBO_CLIENT_ID", ""),
    "client_secret": os.environ.get("QBO_CLIENT_SECRET", ""),
    "refresh_token": os.environ.get("QBO_REFRESH_TOKEN", ""),
    "realm_id":      os.environ.get("QBO_REALM_ID", ""),
    "sandbox":       os.environ.get("QBO_SANDBOX", "true").lower() == "true",
}
