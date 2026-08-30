# AP-Docs Dashboard (Phase 4B)

React frontend + Flask REST API for the AP-Docs pipeline.

## What it provides

| Tab | What you can do |
|-----|----------------|
| **Overview** | Live stat cards, spend-by-GL bar chart, top-vendor chart, recent activity feed |
| **Approval Queue** | See all pending invoices; approve or reject inline with an optional note; filter by status |
| **Ledger** | Full paginated invoice history; filter by status, vendor, or GL code |

The header ticker auto-refreshes every 30 seconds and animates counts on load.

---

## Quick start

### 1. Start the Flask API

```bash
# From the project root
pip install flask flask-cors
python dashboard/api/server.py
# API is now at http://127.0.0.1:5001
```

### 2. Start the React dev server

```bash
cd dashboard/frontend
npm install
npm run dev
# Dashboard is now at http://localhost:3000
```

Open http://localhost:3000 — the frontend proxies `/api/*` to Flask automatically.

---

## Production build

```bash
cd dashboard/frontend
npm run build
# Output in dashboard/frontend/dist/
```

Serve `dist/` with any static host (nginx, Caddy, Vercel, S3+CloudFront).
Point `/api/*` to the Flask server via reverse proxy.

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/stats` | Summary counts, spend totals, recent activity |
| `GET` | `/api/ledger` | Paginated ledger rows (filter: status, vendor, gl_code) |
| `GET` | `/api/queue` | Approval queue rows (filter: status) |
| `POST` | `/api/queue/<id>/approve` | Approve a pending invoice |
| `POST` | `/api/queue/<id>/reject` | Reject a pending invoice |
| `GET` | `/api/health` | Liveness check |

---

## File layout

```
dashboard/
├── api/
│   ├── server.py          Flask REST API
│   └── requirements.txt   flask, flask-cors
└── frontend/
    ├── index.html
    ├── vite.config.js      Dev server + /api proxy
    ├── package.json
    └── src/
        ├── main.jsx
        ├── App.jsx          Root: nav, data fetching, tab routing
        ├── App.css          All layout + component styles
        ├── index.css        Design tokens, resets, utilities
        ├── api.js           Fetch wrapper for all endpoints
        └── components/
            ├── StatusTicker.jsx   Animated header stat strip
            ├── Overview.jsx       Stat cards + charts + recent activity
            ├── ApprovalQueue.jsx  Approve/reject with modal + toast
            └── LedgerView.jsx     Filterable, paginated ledger table
```
