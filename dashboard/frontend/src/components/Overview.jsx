import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts'

const STATUS_CONFIG = {
  ok:               { label: 'Processed',   cls: 'badge-ok' },
  needs_review:     { label: 'Needs Review', cls: 'badge-warn' },
  duplicate_file:   { label: 'Duplicate',    cls: 'badge-danger' },
  possible_duplicate:{ label: 'Possible Dup',cls: 'badge-danger' },
}

function fmt(n) {
  return Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function StatCard({ label, value, sub, accent }) {
  return (
    <div className="stat-card">
      <span className="stat-label">{label}</span>
      <span className="stat-value mono" style={accent ? { color: accent } : {}}>
        {value}
      </span>
      {sub && <span className="stat-sub">{sub}</span>}
    </div>
  )
}

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div className="chart-tooltip">
      <div className="chart-tooltip-label">{label}</div>
      <div className="chart-tooltip-value mono">${fmt(payload[0].value)}</div>
    </div>
  )
}

export function Overview({ stats }) {
  if (!stats) return <div className="empty-state">Loading…</div>

  const { invoices, approval, spend, recent_activity } = stats

  const glData = spend.by_gl.slice(0, 8)
  const vendorData = spend.top_vendors.slice(0, 8)

  return (
    <div className="overview">

      {/* ── Stat cards ─────────────────────────────────────────────── */}
      <section className="stat-grid">
        <StatCard label="Total Invoices"   value={invoices.total.toLocaleString()}           />
        <StatCard label="Processed"        value={invoices.processed.toLocaleString()}        accent="var(--ok)"     />
        <StatCard label="Needs Review"     value={invoices.needs_review.toLocaleString()}     accent="var(--warn)"   />
        <StatCard label="Duplicates"       value={invoices.duplicates.toLocaleString()}       accent="var(--danger)" />
        <StatCard label="Pending Approval" value={approval.pending.toLocaleString()}          accent="var(--accent)" />
        <StatCard label="QBO Synced"       value={invoices.qbo_synced.toLocaleString()}                              />
        <StatCard
          label="Total Spend"
          value={`$${fmt(spend.total)}`}
          sub={`${approval.approved} approved`}
        />
        <StatCard
          label="Approved / Rejected"
          value={`${approval.approved} / ${approval.rejected}`}
          sub="decisions made"
        />
      </section>

      {/* ── Charts ─────────────────────────────────────────────────── */}
      <div className="chart-row">
        <div className="chart-card">
          <h3 className="chart-title">Spend by GL Code</h3>
          {glData.length === 0
            ? <div className="chart-empty">No data yet</div>
            : (
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={glData} margin={{ top: 4, right: 8, bottom: 24, left: 8 }}>
                  <XAxis dataKey="gl_code" tick={{ fill: 'var(--text-secondary)', fontSize: 11, fontFamily: 'JetBrains Mono' }} angle={-30} textAnchor="end" />
                  <YAxis tick={{ fill: 'var(--text-secondary)', fontSize: 11 }} tickFormatter={v => `$${(v/1000).toFixed(0)}k`} />
                  <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--bg-hover)' }} />
                  <Bar dataKey="amount" radius={[3, 3, 0, 0]}>
                    {glData.map((_, i) => (
                      <Cell key={i} fill={i === 0 ? 'var(--accent)' : 'var(--bg-elevated)'} stroke="none" />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )
          }
        </div>

        <div className="chart-card">
          <h3 className="chart-title">Top Vendors by Spend</h3>
          {vendorData.length === 0
            ? <div className="chart-empty">No data yet</div>
            : (
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={vendorData} layout="vertical" margin={{ top: 4, right: 40, bottom: 4, left: 8 }}>
                  <XAxis type="number" tick={{ fill: 'var(--text-secondary)', fontSize: 11 }} tickFormatter={v => `$${(v/1000).toFixed(1)}k`} />
                  <YAxis type="category" dataKey="vendor" width={140} tick={{ fill: 'var(--text-secondary)', fontSize: 11 }} />
                  <Tooltip content={<CustomTooltip />} cursor={{ fill: 'var(--bg-hover)' }} />
                  <Bar dataKey="amount" radius={[0, 3, 3, 0]}>
                    {vendorData.map((_, i) => (
                      <Cell key={i} fill={i === 0 ? 'var(--ok)' : 'var(--bg-elevated)'} stroke="none" />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            )
          }
        </div>
      </div>

      {/* ── Recent activity ─────────────────────────────────────────── */}
      <div className="section-card">
        <h3 className="section-title">Recent Activity</h3>
        {recent_activity.length === 0
          ? <div className="empty-state">No invoices processed yet.<br />Run <code>python main.py --no-email --no-qbo</code> to get started.</div>
          : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Processed</th>
                  <th>Vendor</th>
                  <th>Invoice #</th>
                  <th>Amount</th>
                  <th>GL Code</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {recent_activity.map((row, i) => {
                  const cfg = STATUS_CONFIG[row.status] || { label: row.status, cls: 'badge-muted' }
                  return (
                    <tr key={i}>
                      <td className="mono text-secondary" style={{ fontSize: 12 }}>
                        {row.processed_at ? new Date(row.processed_at).toLocaleString() : '—'}
                      </td>
                      <td>{row.vendor || <span className="text-muted">Unknown</span>}</td>
                      <td className="mono">{row.invoice_number || '—'}</td>
                      <td className="mono">{row.total_amount ? `$${row.total_amount}` : '—'}</td>
                      <td className="mono text-secondary">{row.gl_code || '—'}</td>
                      <td><span className={`badge ${cfg.cls}`}>{cfg.label}</span></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )
        }
      </div>
    </div>
  )
}
