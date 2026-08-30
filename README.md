# AP-Docs

> Accounts payable invoice automation — from email inbox to QuickBooks Online Bill, with a human approval step in between.

**Pipeline:** Email ingest → OCR extraction → field parsing → GL tagging → duplicate detection → ledger → approval routing → email notifications → QuickBooks Online sync

---

## What it does

| Stage | Module | What happens |
|-------|--------|-------------|
| 1 | `email_ingestion.py` | Connects to your AP inbox via IMAP, downloads PDF attachments into `data/inbox/` |
| 2 | `extract.py` | Extracts text — native layer for digital PDFs, OCR fallback for scanned/faxed invoices |
| 2 | `parse_fields.py` | Pulls vendor, invoice #, dates, and total via ordered regex patterns; flags missing fields |
| 2 | `tagging.py` | Assigns GL code + cost center from `data/gl_rules.csv`; flags unmapped vendors |
| 2 | `ledger.py` | SHA-256 deduplication (exact file) + logical deduplication (same invoice, different file) |
| 3 | `approval.py` | Routes each invoice to the right approver by dollar amount; writes `data/approval_queue.csv` |
| 4 | `notifier.py` | Sends plain-text email to each approver listing their pending invoices |
| 5 | `qbo_sync.py` | Pushes approved invoices to QuickBooks Online as Bills via OAuth 2.0 REST API |

**Design principles:**
- **Flag rather than guess** — ambiguous fields surface for human review, never assumed
- **Human judgment preserved** — nothing reaches QBO without an explicit approval
- **Non-engineer editable** — GL rules and approval thresholds live in CSV files, editable in Excel
- **Credentials from env vars** — no secrets ever hardcoded

---

## Quick start

### 1. Install system dependencies

```bash
# Debian / Ubuntu
sudo apt-get install tesseract-ocr poppler-utils

# macOS
brew install tesseract poppler
```

### 2. Install Python dependencies

```bash
pip install -r requirements.txt
```

Requires Python 3.11+.

### 3. Configure

```bash
cp .env.example .env
# Edit .env with your email credentials, SMTP settings, and QBO keys
```

Or set environment variables directly — see `.env.example` for the full list.

### 4. Try it with sample data

```bash
python scripts/make_sample_invoices.py   # writes 5 test PDFs to data/inbox/
python main.py --no-email --no-qbo       # run without live email or QBO
```

This exercises every code path: native extraction, OCR, exact duplicate, logical duplicate, missing fields, and no-GL-match.

### 5. Run the full pipeline

```bash
python main.py
```

Optional flags:

| Flag | Effect |
|------|--------|
| `--no-email` | Skip IMAP fetch (use PDFs already in `data/inbox/`) |
| `--no-notify` | Skip approver notification emails |
| `--no-qbo` | Skip QuickBooks Online sync |
| `--verbose` | Enable debug-level logging |

---

## Configuration

### Email ingestion (IMAP)

Set these environment variables:

```bash
export EMAIL_IMAP_SERVER=imap.gmail.com
export EMAIL_ADDRESS=ap@yourcompany.com
export EMAIL_PASSWORD=your-app-password
export EMAIL_FOLDER=Invoices
```

> **Gmail tip:** Create a filter to route vendor emails to an "Invoices" label, then use an [App Password](https://support.google.com/accounts/answer/185833) — not your regular login password.

### GL code rules

Edit `data/gl_rules.csv` in Excel. Add a row for each new vendor:

```
vendor_match,gl_code,gl_description,cost_center
Northwind Office Supply,6100,Office Supplies,ADMIN
Ferro Steel,5400,Raw Materials - Steel,PROD
```

- Matching is **case-insensitive substring** in either direction
- `"Ferro Steel"` matches `"Ferro Steel & Fabrication"` and vice versa
- Rules are tried in order; first match wins — put specific rules above broad ones

### Approval routing

Edit `data/approval_rules.csv` in Excel:

```
min_amount,max_amount,approver_name,approver_email
0,4999.99,AP Supervisor,aps@yourcompany.com
5000,24999.99,Finance Director,fd@yourcompany.com
25000,9999999.99,CFO,cfo@yourcompany.com
```

Invoices with no matching rule go to `DEFAULT_APPROVER_EMAIL` (set via env var).

### SMTP notifications

```bash
export SMTP_HOST=smtp.gmail.com
export SMTP_PORT=587
export SMTP_USERNAME=ap@yourcompany.com
export SMTP_PASSWORD=your-app-password
```

### QuickBooks Online

```bash
export QBO_CLIENT_ID=your-client-id
export QBO_CLIENT_SECRET=your-client-secret
export QBO_REFRESH_TOKEN=your-refresh-token
export QBO_REALM_ID=your-company-id
export QBO_SANDBOX=true   # flip to false for live data
```

To get credentials: create an app at [developer.intuit.com](https://developer.intuit.com), add scope `com.intuit.quickbooks.accounting`, and complete the OAuth 2.0 flow once. The refresh token is long-lived; the pipeline exchanges it for a fresh access token on every run.

---

## The approval workflow

After each pipeline run, open `data/approval_queue.csv` in Excel:

| Column | Meaning |
|--------|---------|
| `invoice_id` | Filename — links back to the ledger |
| `vendor`, `amount`, `gl_code` | What you're approving |
| `approver_name` / `approver_email` | Who should decide |
| `status` | **Change this to `approved` or `rejected`** |
| `review_reason` | Blank if clean; explains any flags |
| `submitted_at` | When the pipeline routed it |
| `notes` | Free text for the approver |

Change `status` to `approved`, save, and re-run `python main.py`. The next run picks up the approval and pushes the bill to QuickBooks.

---

## Folder layout

```
data/
├── inbox/              ← drop PDFs here (or let email ingestion fill it)
├── processed/          ← clean invoices: all fields found, GL code matched
├── needs_review/       ← missing fields, no GL rule, or flagged duplicate
├── duplicate_files/    ← exact same file submitted twice (by content hash)
├── ledger.csv          ← every invoice ever processed; full audit trail
├── gl_rules.csv        ← vendor → GL code mapping (edit in Excel)
├── approval_rules.csv  ← amount thresholds → approver (edit in Excel)
└── approval_queue.csv  ← pending/approved invoices (edit status in Excel)
```

---

## Module map

```
ap_docs/
├── __init__.py          version
├── __main__.py          python -m ap_docs CLI
├── config.py            all paths, settings, credentials
├── pipeline.py          orchestrator — wires all stages together
├── extract.py           PDF → text (native + OCR fallback)
├── parse_fields.py      text → vendor / invoice# / dates / total
├── tagging.py           vendor → GL code via gl_rules.csv
├── ledger.py            CSV audit log + duplicate checks
├── approval.py          amount thresholds → approval_queue.csv
├── notifier.py          SMTP email notifications to approvers
├── email_ingestion.py   IMAP → PDF attachments → data/inbox/
└── qbo_sync.py          approved invoices → QuickBooks Online Bills

scripts/
└── make_sample_invoices.py   test data generator

tests/
├── test_parse_fields.py
└── test_core.py
```

---

## Running tests

```bash
pytest                          # run all tests
pytest --cov=ap_docs            # with coverage
pytest tests/test_core.py -v    # single file
```

---

## Known limitations (by design)

- **Vendor extraction is a heuristic** — takes the first non-boilerplate line of text. Works well for standard letterheads; a known-vendor allow-list keyed on sender email will beat this once you have a corpus of real invoices.
- **GL matching is substring-based, not fuzzy** — a typo'd vendor name won't match. Unmapped vendors are flagged as `no_gl_match` rather than guessed at; add a row to `gl_rules.csv` and reprocess.
- **Regex parsing, not ML** — solid for consistently-labeled invoices (most are), weaker on unusual layouts. Everything uncertain is flagged for human review.
- **Batch processing, not real-time** — run manually or on a cron schedule. Swapping in `watchdog` for live folder monitoring only touches how `pipeline.py` gathers PDF files; nothing downstream changes.
- **SMTP notifications have no retry queue** — a failed send is logged and the invoice stays pending; the next run will re-notify.

---

## Roadmap

- **Phase 4B** — React web dashboard (approval queue UI, ledger view, spend analytics)
- **Phase 4C** — Vendor portal (vendors check their own payment status)
- **Phase 5** — Reporting module (aging, spend by GL code, early-payment discount tracker)
- **Phase 6** — NetSuite / Sage Intacct integration for mid-market expansion

---

## Development setup

```bash
git clone https://github.com/yourname/ap-docs.git
cd ap-docs
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # fill in credentials
pytest                             # verify tests pass
python scripts/make_sample_invoices.py
python main.py --no-email --no-qbo
```
