import { useEffect, useRef, useState } from 'react'

/* Animates a number from 0 → target on mount */
function CountUp({ target, prefix = '', decimals = 0, duration = 900 }) {
  const [display, setDisplay] = useState(0)
  const raf = useRef(null)

  useEffect(() => {
    const start = performance.now()
    const from  = 0

    const tick = (now) => {
      const elapsed = now - start
      const progress = Math.min(elapsed / duration, 1)
      // ease-out cubic
      const eased = 1 - Math.pow(1 - progress, 3)
      const current = from + (target - from) * eased
      setDisplay(current)
      if (progress < 1) raf.current = requestAnimationFrame(tick)
    }
    raf.current = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf.current)
  }, [target, duration])

  const formatted = decimals > 0
    ? display.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
    : Math.round(display).toLocaleString('en-US')

  return <span className="mono">{prefix}{formatted}</span>
}

export function StatusTicker({ stats }) {
  if (!stats) return <div className="ticker ticker-loading" />

  const { invoices, approval, spend } = stats

  const items = [
    { label: 'Total invoices',  value: invoices.total,        color: 'var(--text-primary)',   prefix: '',  decimals: 0 },
    { label: 'Processed',       value: invoices.processed,     color: 'var(--ok)',             prefix: '',  decimals: 0 },
    { label: 'Needs review',    value: invoices.needs_review,  color: 'var(--warn)',           prefix: '',  decimals: 0 },
    { label: 'Pending approval',value: approval.pending,       color: 'var(--accent)',         prefix: '',  decimals: 0 },
    { label: 'QBO synced',      value: invoices.qbo_synced,    color: 'var(--text-secondary)', prefix: '',  decimals: 0 },
    { label: 'Total spend',     value: spend.total,            color: 'var(--text-primary)',   prefix: '$', decimals: 2 },
  ]

  return (
    <div className="ticker">
      {items.map((item, i) => (
        <div className="ticker-item" key={i}>
          <span className="ticker-label">{item.label}</span>
          <span className="ticker-value" style={{ color: item.color }}>
            <CountUp target={item.value} prefix={item.prefix} decimals={item.decimals} />
          </span>
          {i < items.length - 1 && <span className="ticker-sep" />}
        </div>
      ))}
    </div>
  )
}
