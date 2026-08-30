import { useState, useEffect, useCallback } from 'react'
import { api } from '../api'

const STATUS_CONFIG = {
  ok:                { label: 'Processed',    cls: 'badge-ok'     },
  needs_review:      { label: 'Needs Review', cls: 'badge-warn'   },
  duplicate_file:    { label: 'Duplicate',    cls: 'badge-danger'  },
  possible_duplicate:{ label: 'Poss. Dup',    cls: 'badge-danger'  },
}

export function LedgerView() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [filters, setFilters] = useState({ status: '', vendor: '', gl_code: '', page: 1 })

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const result = await api.ledger(filters)
      setData(result)
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }, [filters])

  useEffect(() => { load() }, [load])

  const setFilter = (key, value) => setFilters(f => ({ ...f, [key]: value, page: 1 }))
  const setPage   = (page)        => setFilters(f => ({ ...f, page }))

  return (
    <div className="ledger-view">

      {/* ── Filter bar ───────────────────────────────────────────── */}
      <div className="filter-bar">
        <select
          className="filter-select"
          value={filters.status}
          onChange={e => setFilter('status', e.target.value)}
        >
          <option value="">All statuses</option>
          <option value="ok">Processed</option>
          <option value="needs_review">Needs Review</option>
          <option value="duplicate_file">Duplicate</option>
          <option value="possible_duplicate">Possible Duplicate</option>
        </select>

        <input
          className="filter-input"
          placeholder="Filter by vendor…"
          value={filters.vendor}
          onChange={e => setFilter('vendor', e.target.value)}
        />

        <input
          className="filter-input"
          placeholder="Filter by GL code…"
          value={filters.gl_code}
          onChange={e => setFilter('gl_code', e.target.value)}
        />

        <button className="btn-ghost" onClick={load}>↻ Refresh</button>

        {data && (
          <span className="text-secondary" style={{ marginLeft: 'auto', fontSize: 12 }}>
            {data.total.toLocaleString()} invoice{data.total !== 1 ? 's' : ''}
          </span>
        )}
      </div>

      {/* ── Table ────────────────────────────────────────────────── */}
      {loading && <div className="loading-bar" />}

      {!loading && data?.rows.length === 0 && (
        <div className="empty-state">
          No invoices match the current filters.
        </div>
      )}

      {data?.rows.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Processed</th>
              <th>Vendor</th>
              <th>Invoice #</th>
              <th>Date</th>
              <th>Due</th>
              <th>Amount</th>
              <th>GL Code</th>
              <th>Cost Center</th>
              <th>Extract</th>
              <th>QBO</th>
              <th>Status</th>
              <th>Flags</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row, i) => {
              const cfg = STATUS_CONFIG[row.status] || { label: row.status, cls: 'badge-muted' }
              return (
                <tr key={i}>
                  <td className="mono text-secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>
                    {row.processed_at ? new Date(row.processed_at).toLocaleString() : '—'}
                  </td>
                  <td style={{ maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {row.vendor || <span className="text-muted">Unknown</span>}
                  </td>
                  <td className="mono">{row.invoice_number || '—'}</td>
                  <td className="mono text-secondary">{row.invoice_date || '—'}</td>
                  <td className="mono text-secondary">{row.due_date || '—'}</td>
                  <td className="mono">{row.total_amount ? `$${row.total_amount}` : '—'}</td>
                  <td className="mono text-secondary">{row.gl_code || '—'}</td>
                  <td className="text-secondary">{row.cost_center || '—'}</td>
                  <td>
                    <span className={`badge ${row.extraction_method === 'ocr' ? 'badge-warn' : 'badge-muted'}`}>
                      {row.extraction_method || '—'}
                    </span>
                  </td>
                  <td>
                    {row.qbo_synced === 'True'
                      ? <span className="badge badge-ok">Synced</span>
                      : <span className="text-muted" style={{ fontSize: 11 }}>—</span>
                    }
                  </td>
                  <td><span className={`badge ${cfg.cls}`}>{cfg.label}</span></td>
                  <td>
                    {row.review_reason
                      ? <span className="flag-chip" title={row.review_reason}>⚑</span>
                      : '—'
                    }
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}

      {/* ── Pagination ───────────────────────────────────────────── */}
      {data && data.pages > 1 && (
        <div className="pagination">
          <button
            className="btn-ghost"
            disabled={filters.page <= 1}
            onClick={() => setPage(filters.page - 1)}
          >
            ← Prev
          </button>
          <span className="text-secondary mono" style={{ fontSize: 12 }}>
            Page {filters.page} of {data.pages}
          </span>
          <button
            className="btn-ghost"
            disabled={filters.page >= data.pages}
            onClick={() => setPage(filters.page + 1)}
          >
            Next →
          </button>
        </div>
      )}
    </div>
  )
}
