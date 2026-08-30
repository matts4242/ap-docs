import { useState } from 'react'
import { api } from '../api'

const STATUS_CONFIG = {
  pending:  { label: 'Pending',  cls: 'badge-warn'   },
  approved: { label: 'Approved', cls: 'badge-ok'     },
  rejected: { label: 'Rejected', cls: 'badge-danger'  },
}

function ActionModal({ invoice, action, onConfirm, onClose }) {
  const [notes, setNotes] = useState('')
  const isApprove = action === 'approve'

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h3 className="modal-title">
          {isApprove ? '✓ Approve invoice' : '✕ Reject invoice'}
        </h3>
        <div className="modal-meta">
          <span>{invoice.vendor || 'Unknown vendor'}</span>
          <span className="mono">{invoice.amount ? `$${invoice.amount}` : '—'}</span>
          <span className="mono text-secondary">{invoice.invoice_id}</span>
        </div>
        {invoice.review_reason && (
          <div className="modal-flag">
            ⚑ {invoice.review_reason}
          </div>
        )}
        <textarea
          className="modal-notes"
          placeholder="Add a note (optional)…"
          value={notes}
          onChange={e => setNotes(e.target.value)}
          rows={3}
        />
        <div className="modal-actions">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button
            className={isApprove ? 'btn-success' : 'btn-danger'}
            onClick={() => onConfirm(notes)}
          >
            {isApprove ? 'Approve' : 'Reject'}
          </button>
        </div>
      </div>
    </div>
  )
}

export function ApprovalQueue({ rows, onRefresh }) {
  const [filter, setFilter] = useState('pending')
  const [modal, setModal] = useState(null)  // { invoice, action }
  const [busy, setBusy] = useState(null)
  const [toast, setToast] = useState(null)

  const showToast = (msg, type = 'ok') => {
    setToast({ msg, type })
    setTimeout(() => setToast(null), 3000)
  }

  const handleConfirm = async (notes) => {
    const { invoice, action } = modal
    setModal(null)
    setBusy(invoice.invoice_id)
    try {
      await (action === 'approve'
        ? api.approve(invoice.invoice_id, notes)
        : api.reject(invoice.invoice_id, notes))
      showToast(
        `${invoice.vendor || 'Invoice'} ${action === 'approve' ? 'approved' : 'rejected'}.`,
        action === 'approve' ? 'ok' : 'danger'
      )
      onRefresh()
    } catch (err) {
      showToast(err.message, 'danger')
    } finally {
      setBusy(null)
    }
  }

  const filtered = rows.filter(r => filter === 'all' || r.status === filter)

  return (
    <div className="approval-queue">
      {toast && (
        <div className={`toast toast-${toast.type}`}>{toast.msg}</div>
      )}

      {modal && (
        <ActionModal
          invoice={modal.invoice}
          action={modal.action}
          onConfirm={handleConfirm}
          onClose={() => setModal(null)}
        />
      )}

      {/* ── Filter bar ───────────────────────────────────────────── */}
      <div className="filter-bar">
        <div className="filter-tabs">
          {['pending', 'approved', 'rejected', 'all'].map(f => (
            <button
              key={f}
              className={`filter-tab ${filter === f ? 'active' : ''}`}
              onClick={() => setFilter(f)}
            >
              {f.charAt(0).toUpperCase() + f.slice(1)}
              <span className="filter-count">
                {f === 'all' ? rows.length : rows.filter(r => r.status === f).length}
              </span>
            </button>
          ))}
        </div>
      </div>

      {/* ── Table ────────────────────────────────────────────────── */}
      {filtered.length === 0 ? (
        <div className="empty-state">
          {filter === 'pending'
            ? 'No invoices pending approval.'
            : `No ${filter} invoices.`}
        </div>
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              <th>Vendor</th>
              <th>Amount</th>
              <th>GL Code</th>
              <th>Approver</th>
              <th>Submitted</th>
              <th>Status</th>
              <th>Flags</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((row, i) => {
              const cfg = STATUS_CONFIG[row.status] || { label: row.status, cls: 'badge-muted' }
              const isPending = row.status === 'pending'
              const isBusy = busy === row.invoice_id
              return (
                <tr key={i} className={isBusy ? 'row-busy' : ''}>
                  <td>
                    <div>{row.vendor || <span className="text-muted">Unknown</span>}</div>
                    <div className="mono text-muted" style={{ fontSize: 11 }}>{row.invoice_id}</div>
                  </td>
                  <td className="mono">{row.amount ? `$${row.amount}` : '—'}</td>
                  <td className="mono text-secondary">{row.gl_code || '—'}</td>
                  <td>
                    <div style={{ fontSize: 13 }}>{row.approver_name}</div>
                    <div className="text-muted" style={{ fontSize: 11 }}>{row.approver_email}</div>
                  </td>
                  <td className="mono text-secondary" style={{ fontSize: 11 }}>
                    {row.submitted_at ? new Date(row.submitted_at).toLocaleString() : '—'}
                  </td>
                  <td><span className={`badge ${cfg.cls}`}>{cfg.label}</span></td>
                  <td>
                    {row.review_reason
                      ? <span className="flag-chip" title={row.review_reason}>⚑ Flagged</span>
                      : <span className="text-muted" style={{ fontSize: 11 }}>—</span>
                    }
                  </td>
                  <td>
                    {isPending && (
                      <div className="action-btns">
                        <button
                          className="btn-success"
                          disabled={isBusy}
                          onClick={() => setModal({ invoice: row, action: 'approve' })}
                        >
                          Approve
                        </button>
                        <button
                          className="btn-danger"
                          disabled={isBusy}
                          onClick={() => setModal({ invoice: row, action: 'reject' })}
                        >
                          Reject
                        </button>
                      </div>
                    )}
                    {!isPending && row.notes && (
                      <span className="text-secondary" style={{ fontSize: 11 }} title={row.notes}>
                        📝 Note
                      </span>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
