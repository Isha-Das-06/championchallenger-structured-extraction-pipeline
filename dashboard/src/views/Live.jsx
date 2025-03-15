import React, { useEffect, useState } from 'react'
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

export default function Live({ api, notify, refresh, tick }) {
  const [live, setLive] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => { api.live().then(setLive) }, [tick])

  const send = async (drifted) => {
    setBusy(true)
    try {
      const res = await api.simulate(30, drifted)
      notify(`Sent ${res.sent} ${drifted ? 'DRIFTED (EU-style)' : 'normal'} docs — avg judge score ${res.avg_judge_score}`)
      refresh()
    } finally { setBusy(false) }
  }

  const timeline = (live?.timeline || []).map((r) => ({
    id: r.id,
    champion: r.model_role === 'champion' ? r.judge_score : null,
    challenger: r.model_role === 'challenger' ? r.judge_score : null,
  }))
  const summary = live?.summary || {}

  return (
    <div className="grid">
      <div className="row">
        <button className="action" disabled={busy} onClick={() => send(false)}>
          Send 30 normal docs
        </button>
        <button className="action danger" disabled={busy} onClick={() => send(true)}>
          Send 30 drifted docs (EU invoices)
        </button>
        <span className="muted">Traffic is split champion/challenger by the canary fraction.</span>
      </div>
      <div className="grid cols-2">
        {['champion', 'challenger'].map((role) => (
          <div className="panel" key={role}>
            <h3>{role} — live (last 300 reqs)</h3>
            {summary[role] ? (
              <table>
                <tbody>
                  <tr><td>requests</td><td>{summary[role].n}</td></tr>
                  <tr><td>avg judge score</td><td><b>{summary[role].judge}</b></td></tr>
                  <tr><td>parse success</td><td>{(summary[role].parse_rate * 100).toFixed(1)}%</td></tr>
                  <tr><td>avg latency</td><td>{summary[role].latency_ms} ms</td></tr>
                </tbody>
              </table>
            ) : <p className="muted">no traffic yet</p>}
          </div>
        ))}
      </div>
      <div className="panel">
        <h3>Per-request judge score (production quality signal)</h3>
        <ResponsiveContainer width="100%" height={280}>
          <LineChart data={timeline}>
            <CartesianGrid stroke="#30363d" strokeDasharray="3 3" />
            <XAxis dataKey="id" stroke="#8b949e" />
            <YAxis domain={[0, 1]} stroke="#8b949e" />
            <Tooltip contentStyle={{ background: '#161b22', border: '1px solid #30363d' }} />
            <Legend />
            <Line dataKey="champion" stroke="#3fb950" dot={{ r: 2 }} connectNulls={false} />
            <Line dataKey="challenger" stroke="#bc8cff" dot={{ r: 2 }} connectNulls={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
