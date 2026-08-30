const BASE = '/api'

async function get(path, params = {}) {
  const url = new URL(BASE + path, window.location.origin)
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== '' && url.searchParams.set(k, v))
  const res = await fetch(url)
  if (!res.ok) throw new Error(`GET ${path} → ${res.status}`)
  return res.json()
}

async function post(path, body = {}) {
  const res = await fetch(BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.error || `POST ${path} → ${res.status}`)
  }
  return res.json()
}

export const api = {
  stats:   ()                    => get('/stats'),
  ledger:  (params)              => get('/ledger', params),
  queue:   (params)              => get('/queue', params),
  approve: (id, notes = '')      => post(`/queue/${encodeURIComponent(id)}/approve`, { notes }),
  reject:  (id, notes = '')      => post(`/queue/${encodeURIComponent(id)}/reject`,  { notes }),
}
