import React, { useEffect, useState } from 'react'
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

export default function Evals({ api, tick }) {
  const [runs, setRuns] = useState([])
  useEffect(() => { api.evals().then((r) => setRuns(r.runs)) }, [tick])

  const chartData = runs.map((r) => ({
    id: r.id,
    label: `#${r.id}`,
    champion: r.role === 'champion' ? r.overall : null,
    challenger: r.role === 'challenger' ? r.overall : null,
  }))

  return (
    <div className="grid">
      <div className="panel">
        <h3>Eval history — overall score (golden set)</h3>
        <ResponsiveContainer width="100%" height={280}>
          <LineChart data={chartData}>
            <CartesianGrid stroke="#30363d" strokeDasharray="3 3" />
            <XAxis dataKey="label" stroke="#8b949e" />
            <YAxis domain={[0.5, 1]} stroke="#8b949e" />
            <Tooltip contentStyle={{ background: '#161b22', border: '1px solid #30363d' }} />
            <Legend />
            <Line dataKey="champion" stroke="#3fb950" connectNulls dot={{ r: 4 }} />
            <Line dataKey="challenger" stroke="#bc8cff" connectNulls dot={{ r: 4 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="panel">
        <h3>Runs (also tracked in MLflow — `mlflow ui`)</h3>
        <table>
          <thead>
            <tr>
              <th>id</th><th>when</th><th>role</th><th>model</th><th>dataset</th><th>n</th>
              <th>exact</th><th>field F1</th><th>items F1</th><th>fuzzy</th><th>overall</th>
            </tr>
          </thead>
          <tbody>
            {[...runs].reverse().map((r) => (
              <tr key={r.id}>
                <td>{r.id}</td><td>{r.ts}</td>
                <td><span className={`badge ${r.role}`}>{r.role}</span></td>
                <td>{r.model_id}</td><td>{r.dataset}</td><td>{r.n_docs}</td>
                <td>{r.exact_acc?.toFixed(3)}</td><td>{r.field_f1?.toFixed(3)}</td>
                <td>{r.line_item_f1?.toFixed(3)}</td><td>{r.fuzzy_score?.toFixed(3)}</td>
                <td><b>{r.overall?.toFixed(4)}</b></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
