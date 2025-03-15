async function req(path, options) {
  const res = await fetch(path, options)
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw Object.assign(new Error('request failed'), { status: res.status, body })
  return body
}

export const api = {
  registry: () => req('/api/registry'),
  setCanary: (fraction) => req('/api/registry/canary', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ fraction }),
  }),
  promote: (force = false) => req('/api/registry/promote', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ force }),
  }),
  evals: () => req('/api/evals'),
  drift: () => req('/api/drift'),
  driftCheck: () => req('/api/drift/check', { method: 'POST' }),
  live: () => req('/api/metrics/live'),
  events: () => req('/api/events'),
  requests: (belowJudge = 1.01, limit = 30) =>
    req(`/api/requests?below_judge=${belowJudge}&limit=${limit}`),
  simulate: (n, drifted) => req('/api/simulate', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ n, drifted }),
  }),
  correct: (request_id, corrected, note = '') => req('/api/corrections', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ request_id, corrected, note }),
  }),
}
