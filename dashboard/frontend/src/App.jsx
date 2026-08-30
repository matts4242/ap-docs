import { useState, useEffect, useCallback } from 'react'
import { api } from './api'
import { StatusTicker } from './components/StatusTicker'
import { Overview } from './components/Overview'
import { ApprovalQueue } from './components/ApprovalQueue'
import { LedgerView } from './components/LedgerView'
import './App.css'

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'queue',    label: 'Approval Queue' },
  { id: 'ledger',   label: 'Ledger' },
]

export default function App() {
  const [tab, setTab]       = useState('overview')
  const [stats, setStats]   = useState(null)
  const [queue, setQueue]   = useState([])
  const [error, setError]   = useState(null)
  const [lastSync, setLastSync] = useState(null)

  const loadStats = useCallback(async () => {
    try {
      const s = await api.stats()
      setStats(s)
      setLastSync(new Date())
      setError(null)
    } catch (e) {
      setError('Cannot reach API — is the Flask server running? (python dashboard/api/server.py)')
    }
  }, [])

  const loadQueue = useCallback(async () => {
    try {
      const q = await api.queue()
      setQueue(q.rows || [])
    } catch (e) {
      // queue errors are secondary — stats error is the visible one
    }
  }, [])

  const refresh = useCallback(async () => {
    await Promise.all([loadStats(), loadQueue()])
  }, [loadStats, loadQueue])

  // Initial load + auto-refresh every 30s
  useEffect(() => {
    refresh()
    const id = setInterval(refresh, 30_000)
    return () => clearInterval(id)
  }, [refresh])

  const pendingCount = queue.filter(r => r.status === 'pending').length

  return (
    <div className="app">

      {/* ── Header ─────────────────────────────────────────────────── */}
      <header className="app-header">
        <div className="app-wordmark">
          <span className="wordmark-ap">AP</span>
          <span className="wordmark-docs">Docs</span>
        </div>

        <StatusTicker stats={stats} />

        <div className="header-right">
          {lastSync && (
            <span className="sync-time mono">
              {lastSync.toLocaleTimeString()}
            </span>
          )}
          <button className="btn-ghost" onClick={refresh}>↻</button>
        </div>
      </header>

      {/* ── API error banner ─────────────────────────────────────── */}
      {error && (
        <div className="error-banner">
          <strong>API offline</strong> — {error}
        </div>
      )}

      {/* ── Nav ───────────────────────────────────────────────────── */}
      <nav className="app-nav">
        {TABS.map(t => (
          <button
            key={t.id}
            className={`nav-tab ${tab === t.id ? 'active' : ''}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
            {t.id === 'queue' && pendingCount > 0 && (
              <span className="nav-badge">{pendingCount}</span>
            )}
          </button>
        ))}
      </nav>

      {/* ── Content ───────────────────────────────────────────────── */}
      <main className="app-content">
        {tab === 'overview' && <Overview stats={stats} />}
        {tab === 'queue'    && <ApprovalQueue rows={queue} onRefresh={refresh} />}
        {tab === 'ledger'   && <LedgerView />}
      </main>
    </div>
  )
}
