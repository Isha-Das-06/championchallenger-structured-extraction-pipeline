import React, { useEffect, useState } from 'react'

function ModelCard({ role, model, latestEval }) {
  return (
    <div className="panel">
      <h3>
        {role} <span className={`badge ${role}`}>{role === 'champion' ? 'serving' : 'canary'}</span>
      </h3>
      <div className="metric">{model.display_name}</div>
      <p className="muted" style={{ fontSize: 12 }}>
        id: {model.id} · engine: {model.engine}
        {model.engine === 'llm' && ` (${model.params?.model})`}
        {model.params?.prompt_style && ` · ${model.params.prompt_style}`}
        {model.promoted_at && ` · promoted ${model.promoted_at}`}
      </p>
      {latestEval && (
        <table>
          <tbody>
            <tr><td>overall</td><td><b>{latestEval.overall?.toFixed(4)}</b></td></tr>
            <tr><td>field F1</td><td>{latestEval.field_f1?.toFixed(4)}</td></tr>
            <tr><td>exact-match acc</td><td>{latestEval.exact_acc?.toFixed(4)}</td></tr>
            <tr><td>line-item F1</td><td>{latestEval.line_item_f1?.toFixed(4)}</td></tr>
            <tr><td>fuzzy (judge)</td><td>{latestEval.fuzzy_score?.toFixed(4)}</td></tr>
          </tbody>
        </table>
      )}
    </div>
  )
}

export default function Overview({ api, notify, refresh, tick }) {
  const [reg, setReg] = useState(null)
  const [evals, setEvals] = useState([])
  const [events, setEvents] = useState([])
  const [canary, setCanary] = useState(null)

  useEffect(() => {
    api.registry().then((r) => { setReg(r); setCanary((c) => c ?? r.canary_fraction) })
    api.evals().then((r) => setEvals(r.runs))
    api.events().then((r) => setEvents(r.events.slice(-12).reverse()))
  }, [tick])

  if (!reg) return <p className="muted">loading…</p>

  const latest = (role) =>
    [...evals].reverse().find((e) => e.model_id === reg[role].id)

  const promote = async (force) => {
    try {
      const res = await api.promote(force)
      notify(`Promoted ${res.registry.champion.id} to champion.` +
        (res.resolved_triggers ? ` Resolved ${res.resolved_triggers} retrain trigger(s).` : ''))
      refresh()
    } catch (e) {
      const checks = e.body?.detail?.checks
      notify('Promotion blocked by gate:\n' +
        (checks ? Object.entries(checks).map(([k, v]) => `${v ? '✓' : '✗'} ${k}`).join('\n')
          : JSON.stringify(e.body)))
    }
  }

  return (
    <div className="grid">
      <div className="grid cols-2">
        <ModelCard role="champion" model={reg.champion} latestEval={latest('champion')} />
        <ModelCard role="challenger" model={reg.challenger} latestEval={latest('challenger')} />
      </div>
      <div className="panel">
        <h3>Canary rollout</h3>
        <div className="row">
          <input type="range" min="0" max="1" step="0.05" value={canary ?? 0}
            onChange={(e) => setCanary(parseFloat(e.target.value))} />
          <span><b>{Math.round((canary ?? 0) * 100)}%</b> of traffic → challenger</span>
          <button className="action secondary"
            onClick={() => api.setCanary(canary).then(() => { notify('Canary fraction updated.'); refresh() })}>
            Apply
          </button>
          <div className="spacer" />
          <button className="action" onClick={() => promote(false)}>Promote challenger</button>
          <button className="action danger" onClick={() => promote(true)}>Force promote</button>
        </div>
        <p className="muted" style={{ fontSize: 12 }}>
          Promotion requires: latest eval gate passed, ≥20 canary requests, and live judge
          score within 0.05 of the champion.
        </p>
      </div>
      <div className="panel">
        <h3>Pipeline events</h3>
        {events.length === 0 && <p className="muted">No events yet — run the seed script.</p>}
        {events.map((e) => (
          <div className="event" key={e.id}>
            <span className={`badge ${e.type === 'drift_alert' || e.type === 'retrain_trigger' ? 'fired' : 'ok'}`}>
              {e.type}
            </span>{' '}
            {e.type === 'eval' && `${e.payload.role} ${e.payload.model_id} overall=${e.payload.overall}`}
            {e.type === 'gate' && `delta=${e.payload.delta} → ${e.payload.passed ? 'PASS' : 'FAIL'}`}
            {e.type === 'promotion' && `new champion: ${e.payload.new_champion || e.payload.challenger?.id || ''}`}
            {e.type === 'drift_alert' && `drift ${e.payload.value} > ${e.payload.threshold}`}
            {e.type === 'retrain_trigger' && `${e.payload.id} opened`}
            {e.type === 'correction' && `request #${e.payload.request_id} corrected → golden set`}
            <div className="ts">{e.ts}</div>
          </div>
        ))}
      </div>
      {reg.history.length > 0 && (
        <div className="panel">
          <h3>Promotion history</h3>
          <table>
            <thead><tr><th>when</th><th>promoted</th><th>demoted</th><th>reason</th></tr></thead>
            <tbody>
              {[...reg.history].reverse().map((h, i) => (
                <tr key={i}><td>{h.at}</td><td>{h.promoted}</td><td>{h.demoted}</td><td>{h.reason}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
