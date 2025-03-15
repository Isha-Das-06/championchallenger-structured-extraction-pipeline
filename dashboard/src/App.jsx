import React, { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import Overview from './views/Overview.jsx'
import Evals from './views/Evals.jsx'
import Drift from './views/Drift.jsx'
import Live from './views/Live.jsx'
import Corrections from './views/Corrections.jsx'

const TABS = ['Overview', 'Evals', 'Drift', 'Live traffic', 'Corrections']

export default function App() {
  const [tab, setTab] = useState('Overview')
  const [toast, setToast] = useState(null)
  const [tick, setTick] = useState(0)

  const notify = useCallback((msg) => {
    setToast(msg)
    setTimeout(() => setToast(null), 6000)
  }, [])
  const refresh = useCallback(() => setTick((t) => t + 1), [])

  useEffect(() => {
    const id = setInterval(refresh, 10000)
    return () => clearInterval(id)
  }, [refresh])

  const props = { notify, refresh, tick, api }
  return (
    <div className="app">
      <header>
        <h1>Invoice extraction — champion / challenger</h1>
        <span className="sub">eval-gated deploys · canary rollout · drift monitoring</span>
      </header>
      <nav>
        {TABS.map((t) => (
          <button key={t} className={t === tab ? 'active' : ''} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </nav>
      {tab === 'Overview' && <Overview {...props} />}
      {tab === 'Evals' && <Evals {...props} />}
      {tab === 'Drift' && <Drift {...props} />}
      {tab === 'Live traffic' && <Live {...props} />}
      {tab === 'Corrections' && <Corrections {...props} />}
      {toast && <div className="toast">{toast}</div>}
    </div>
  )
}
