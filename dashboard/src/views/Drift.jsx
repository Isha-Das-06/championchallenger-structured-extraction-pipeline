import React, { useEffect, useState } from 'react'
import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

export default function Drift({ api, notify, refresh, tick }) {
  const [drift, setDrift] = useState(null)
  const [live, setLive] = useState(null)
  const [events, setEvents] = useState([])

  useEffect(() => {
    api.drift().then(setDrift)
    api.live().then(setLive)
    api.events().then((r) =>
      setEvents(r.events.filter((e) => ['drift_alert', 'retrain_trigger'].includes(e.type)).reverse()))
  }, [tick])

  const runCheck = async () => {
    const res = await api.driftCheck()
    if (res.status === 'insufficient_data') {
      notify(`Not enough production traffic yet (${res.window_size}/${res.min_window}). Send traffic from the Live tab.`)
    } else {
      notify(`Drift = ${res.value} (threshold ${res.threshold}) → ${res.fired ? 'ALERT + retrain trigger' : 'ok'}`)
    }
    refresh()
  }

  const data = (drift?.checks || []).map((c) => ({
    label: `#${c.id}`, value: c.value, fired: c.fired,
  }))
  const decay = live?.judge_decay

  return (
    <div className="grid">
      <div className="grid cols-3">
        <div className="panel">
          <h3>Latest drift</h3>
          <div className="metric">
            {data.length ? data[data.length - 1].value.toFixed(4) : '—'}
            <small> / threshold {drift?.threshold}</small>
          </div>
          {data.length > 0 && (
            <span className={`badge ${data[data.length - 1].fired ? 'fired' : 'ok'}`}>
              {data[data.length - 1].fired ? 'DRIFT ALERT' : 'within bounds'}
            </span>
          )}
        </div>
        <div className="panel">
          <h3>Judge score decay</h3>
          <div className="metric">
            {decay?.recent_judge != null ? decay.recent_judge.toFixed(3) : '—'}
            <small> recent vs {decay?.baseline_judge != null ? decay.baseline_judge.toFixed(3) : '—'} baseline</small>
          </div>
        </div>
        <div className="panel">
          <h3>Check</h3>
          <button className="action" onClick={runCheck}>Run drift check now</button>
          <p className="muted" style={{ fontSize: 12 }}>
            Also runs on a schedule via <code>flows/monitor_flow.py</code>.
          </p>
        </div>
      </div>
      <div className="panel">
        <h3>Embedding drift — cosine distance of production window vs golden reference</h3>
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data}>
            <CartesianGrid stroke="#30363d" strokeDasharray="3 3" />
            <XAxis dataKey="label" stroke="#8b949e" />
            <YAxis domain={[0, 'auto']} stroke="#8b949e" />
            <Tooltip contentStyle={{ background: '#161b22', border: '1px solid #30363d' }} />
            <ReferenceLine y={drift?.threshold} stroke="#f85149" strokeDasharray="4 4"
              label={{ value: 'threshold', fill: '#f85149', fontSize: 12 }} />
            <Line dataKey="value" stroke="#58a6ff" dot={{ r: 3 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="panel">
        <h3>Alerts & retrain triggers</h3>
        {events.length === 0 && <p className="muted">None yet. Send drifted traffic from the Live tab, then run a check.</p>}
        {events.map((e) => (
          <div className="event" key={e.id}>
            <span className="badge fired">{e.type}</span>{' '}
            {e.type === 'drift_alert'
              ? `value ${e.payload.value} exceeded ${e.payload.threshold} (window ${e.payload.window_size})`
              : `${e.payload.id} — ${e.payload.suggested_action}`}
            <div className="ts">{e.ts}</div>
          </div>
        ))}
      </div>
    </div>
  )
}
