import React, { useEffect, useState } from 'react'

const SCALARS = [
  'invoice_number', 'invoice_date', 'due_date', 'vendor_name',
  'customer_name', 'currency', 'subtotal', 'tax', 'total',
]
const NUMERIC = new Set(['subtotal', 'tax', 'total'])

export default function Corrections({ api, notify, refresh, tick }) {
  const [requests, setRequests] = useState([])
  const [selected, setSelected] = useState(null)
  const [fields, setFields] = useState({})
  const [itemsJson, setItemsJson] = useState('[]')

  useEffect(() => { api.requests(0.9, 30).then((r) => setRequests(r.requests)) }, [tick])

  const open = (r) => {
    setSelected(r)
    const out = r.output || {}
    setFields(Object.fromEntries(SCALARS.map((f) => [f, out[f] ?? ''])))
    setItemsJson(JSON.stringify(out.line_items || [], null, 2))
  }

  const submit = async () => {
    let line_items
    try { line_items = JSON.parse(itemsJson) } catch { notify('Line items JSON is invalid.'); return }
    const corrected = { line_items }
    for (const f of SCALARS) {
      const v = fields[f]
      corrected[f] = v === '' || v == null ? null : (NUMERIC.has(f) ? parseFloat(v) : v)
    }
    try {
      const res = await api.correct(selected.id, corrected, 'fixed via dashboard')
      notify(`Correction saved — golden set now includes ${res.total_corrections} human-corrected examples. They are picked up by the next eval run.`)
      setSelected(null)
      refresh()
    } catch (e) {
      notify('Failed: ' + JSON.stringify(e.body?.detail || e.message))
    }
  }

  return (
    <div className="grid cols-2">
      <div className="panel">
        <h3>Low-quality extractions (judge score &lt; 0.9)</h3>
        {requests.length === 0 && <p className="muted">Nothing to fix. Send drifted traffic to see failures.</p>}
        <table>
          <thead><tr><th>#</th><th>doc</th><th>model</th><th>judge</th></tr></thead>
          <tbody>
            {requests.map((r) => (
              <tr key={r.id} className="clickable" onClick={() => open(r)}
                style={selected?.id === r.id ? { background: 'rgba(88,166,255,.12)' } : {}}>
                <td>{r.id}</td><td>{r.doc_id}</td>
                <td><span className={`badge ${r.model_role}`}>{r.model_id}</span></td>
                <td style={{ color: r.judge_score < 0.6 ? '#f85149' : '#d29922' }}>
                  {r.judge_score?.toFixed(3)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h3>Fix extraction → feeds golden set</h3>
        {!selected && <p className="muted">Select a request on the left.</p>}
        {selected && (
          <>
            <pre className="doc">{selected.input_text}</pre>
            {SCALARS.map((f) => (
              <div className="field-row" key={f}>
                <label>{f}</label>
                <input value={fields[f] ?? ''}
                  onChange={(e) => setFields({ ...fields, [f]: e.target.value })} />
              </div>
            ))}
            <div className="field-row" style={{ alignItems: 'flex-start' }}>
              <label>line_items</label>
              <textarea value={itemsJson} onChange={(e) => setItemsJson(e.target.value)} />
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="action" onClick={submit}>Save correction to golden set</button>
              <button className="action secondary" onClick={() => setSelected(null)}>Cancel</button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
