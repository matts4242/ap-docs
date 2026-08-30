"""
AP-Docs Dashboard API — Flask REST backend.

Serves ledger data, approval queue, and summary stats to the React frontend.
Also handles queue status updates (approve / reject) so approvers can act
directly from the browser instead of editing CSV files manually.

Endpoints:
    GET  /api/stats              — summary counts and spend totals
    GET  /api/ledger             — all ledger rows (paginated, filterable)
    GET  /api/queue              — approval queue rows
    POST /api/queue/<id>/approve — approve a pending invoice
    POST /api/queue/<id>/reject  — reject a pending invoice
    GET  /api/health             — liveness check

Run:
    python dashboard/api/server.py
    # or
    flask --app dashboard/api/server run --port 5001

CORS is open for localhost:3000 (Vite dev server) only.
"""

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request
from flask_cors import CORS

# ---------------------------------------------------------------------------
# Path setup — allow running from project root or dashboard/api/
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ap_docs.config import LEDGER_PATH, APPROVAL_QUEUE_PATH
from ap_docs.approval import QUEUE_FIELDNAMES
from ap_docs.ledger import FIELDNAMES

app = Flask(__name__)
CORS(app, origins=["http://localhost:3000", "http://127.0.0.1:3000"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _parse_amount(raw: str) -> float:
    try:
        return float(raw.replace(",", "").replace("$", "").strip())
    except (ValueError, AttributeError):
        return 0.0


# ---------------------------------------------------------------------------
# GET /api/health
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()})


# ---------------------------------------------------------------------------
# GET /api/stats
# ---------------------------------------------------------------------------

@app.get("/api/stats")
def stats():
    ledger = _read_csv(LEDGER_PATH)
    queue  = _read_csv(APPROVAL_QUEUE_PATH)

    total       = len(ledger)
    processed   = sum(1 for r in ledger if r.get("status") == "ok")
    needs_review = sum(1 for r in ledger if r.get("status") == "needs_review")
    duplicates  = sum(1 for r in ledger if r.get("status") in ("duplicate_file", "possible_duplicate"))
    qbo_synced  = sum(1 for r in ledger if r.get("qbo_synced", "").lower() == "true")

    pending_approval  = sum(1 for r in queue if r.get("status") == "pending")
    approved_count    = sum(1 for r in queue if r.get("status") == "approved")
    rejected_count    = sum(1 for r in queue if r.get("status") == "rejected")

    total_spend = sum(_parse_amount(r.get("total_amount", "")) for r in ledger
                      if r.get("status") not in ("duplicate_file", "possible_duplicate"))

    # Spend by GL code
    by_gl: dict[str, float] = {}
    for r in ledger:
        if r.get("status") in ("duplicate_file", "possible_duplicate"):
            continue
        gl = r.get("gl_code") or "Untagged"
        by_gl[gl] = by_gl.get(gl, 0.0) + _parse_amount(r.get("total_amount", ""))

    # Spend by vendor (top 10)
    by_vendor: dict[str, float] = {}
    for r in ledger:
        if r.get("status") in ("duplicate_file", "possible_duplicate"):
            continue
        vendor = r.get("vendor") or "Unknown"
        by_vendor[vendor] = by_vendor.get(vendor, 0.0) + _parse_amount(r.get("total_amount", ""))
    top_vendors = sorted(by_vendor.items(), key=lambda x: x[1], reverse=True)[:10]

    # Recent activity (last 10)
    recent = sorted(ledger, key=lambda r: r.get("processed_at", ""), reverse=True)[:10]

    return jsonify({
        "invoices": {
            "total":          total,
            "processed":      processed,
            "needs_review":   needs_review,
            "duplicates":     duplicates,
            "qbo_synced":     qbo_synced,
        },
        "approval": {
            "pending":        pending_approval,
            "approved":       approved_count,
            "rejected":       rejected_count,
        },
        "spend": {
            "total":          round(total_spend, 2),
            "by_gl":          [{"gl_code": k, "amount": round(v, 2)} for k, v in sorted(by_gl.items(), key=lambda x: x[1], reverse=True)],
            "top_vendors":    [{"vendor": k, "amount": round(v, 2)} for k, v in top_vendors],
        },
        "recent_activity":    recent,
    })


# ---------------------------------------------------------------------------
# GET /api/ledger
# ---------------------------------------------------------------------------

@app.get("/api/ledger")
def ledger_list():
    rows = _read_csv(LEDGER_PATH)

    # Filtering
    status = request.args.get("status")
    vendor = request.args.get("vendor", "").lower()
    gl     = request.args.get("gl_code", "").lower()

    if status:
        rows = [r for r in rows if r.get("status") == status]
    if vendor:
        rows = [r for r in rows if vendor in (r.get("vendor") or "").lower()]
    if gl:
        rows = [r for r in rows if gl in (r.get("gl_code") or "").lower()]

    # Sort newest first
    rows = sorted(rows, key=lambda r: r.get("processed_at", ""), reverse=True)

    # Pagination
    page      = max(1, int(request.args.get("page", 1)))
    page_size = min(100, max(10, int(request.args.get("page_size", 25))))
    total     = len(rows)
    start     = (page - 1) * page_size
    end       = start + page_size

    return jsonify({
        "rows":       rows[start:end],
        "total":      total,
        "page":       page,
        "page_size":  page_size,
        "pages":      (total + page_size - 1) // page_size,
    })


# ---------------------------------------------------------------------------
# GET /api/queue
# ---------------------------------------------------------------------------

@app.get("/api/queue")
def queue_list():
    rows = _read_csv(APPROVAL_QUEUE_PATH)

    status = request.args.get("status")
    if status:
        rows = [r for r in rows if r.get("status") == status]

    rows = sorted(rows, key=lambda r: r.get("submitted_at", ""), reverse=True)
    return jsonify({"rows": rows, "total": len(rows)})


# ---------------------------------------------------------------------------
# POST /api/queue/<invoice_id>/approve
# POST /api/queue/<invoice_id>/reject
# ---------------------------------------------------------------------------

def _update_queue_status(invoice_id: str, new_status: str, notes: str = "") -> tuple[dict, int]:
    rows = _read_csv(APPROVAL_QUEUE_PATH)
    now  = datetime.now(timezone.utc).isoformat(timespec="seconds")

    updated = False
    for row in rows:
        if row.get("invoice_id") == invoice_id:
            if row.get("status") != "pending":
                return {"error": f"Invoice is already {row['status']}"}, 400
            row["status"]     = new_status
            row["decided_at"] = now
            if notes:
                row["notes"]  = notes
            updated = True
            break

    if not updated:
        return {"error": "Invoice not found in queue"}, 404

    _write_csv(APPROVAL_QUEUE_PATH, rows, QUEUE_FIELDNAMES)
    return {"invoice_id": invoice_id, "status": new_status, "decided_at": now}, 200


@app.post("/api/queue/<invoice_id>/approve")
def approve_invoice(invoice_id: str):
    body  = request.get_json(silent=True) or {}
    notes = body.get("notes", "")
    result, code = _update_queue_status(invoice_id, "approved", notes)
    return jsonify(result), code


@app.post("/api/queue/<invoice_id>/reject")
def reject_invoice(invoice_id: str):
    body  = request.get_json(silent=True) or {}
    notes = body.get("notes", "")
    result, code = _update_queue_status(invoice_id, "rejected", notes)
    return jsonify(result), code


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(f"AP-Docs API starting — ledger: {LEDGER_PATH}")
    app.run(host="127.0.0.1", port=5001, debug=True)
