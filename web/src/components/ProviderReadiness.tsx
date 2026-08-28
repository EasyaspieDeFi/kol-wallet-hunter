import { useState } from 'react'
import { api } from '../api'
import type { DoctorResponse } from '../types'

export function ProviderReadiness() {
  const [state, setState] = useState<
    { status: 'idle' } | { status: 'loading' } | { status: 'error'; message: string } | { status: 'ok'; data: DoctorResponse }
  >({ status: 'idle' })

  const load = async () => {
    setState({ status: 'loading' })
    try {
      const data = await api.getDoctor()
      setState({ status: 'ok', data })
    } catch (e) {
      setState({ status: 'error', message: e instanceof Error ? e.message : String(e) })
    }
  }

  return (
    <div className="panel">
      <div className="overview-header">
        <h2>Live readiness</h2>
        <button onClick={load} disabled={state.status === 'loading'}>
          {state.status === 'loading' ? 'Checking…' : 'Run khunt doctor'}
        </button>
      </div>
      <p className="muted">
        Invokes <code>uv run khunt --json doctor</code> locally. Shows env var PRESENCE and
        capability readiness only — values are never read or displayed.
      </p>

      {state.status === 'error' && <div className="error-box">{state.message}</div>}

      {state.status === 'ok' && state.data.error && (
        <div className="error-box">
          {state.data.message}
          {state.data.stderr && <pre className="markdown-raw">{state.data.stderr}</pre>}
        </div>
      )}

      {state.status === 'ok' && !state.data.error && (
        <DoctorView payload={state.data.doctor} />
      )}

      {state.status === 'idle' && <div className="muted">Click "Run khunt doctor" to check.</div>}
    </div>
  )
}

function DoctorView({ payload }: { payload: import('../types').DoctorPayload }) {
  return (
    <div>
      <div className="overview-header">
        <span className={`badge ${payload.live_go ? 'badge-ok' : 'badge-danger'}`}>
          {payload.live_go ? 'LIVE GO' : 'LIVE NO-GO'}
        </span>
        <span className="muted">cache mode: {payload.cache_mode}</span>
      </div>

      {payload.live_blocked_by.length > 0 && (
        <div className="muted">
          Blocked by missing env vars: {payload.live_blocked_by.join(', ')} (names only, never values)
        </div>
      )}

      <h3>Key presence</h3>
      <div className="key-presence">
        {Object.entries(payload.key_presence).map(([env, present]) => (
          <span key={env} className={`badge ${present ? 'badge-ok' : 'badge-muted'}`}>
            {env}: {present ? 'present' : 'absent'}
          </span>
        ))}
      </div>

      <h3>Capability readiness</h3>
      <table>
        <thead>
          <tr>
            <th>capability</th>
            <th>ready</th>
            <th>ready with</th>
            <th>chain</th>
            <th>blocked</th>
          </tr>
        </thead>
        <tbody>
          {payload.live_readiness.map((r) => (
            <tr key={r.capability}>
              <td>{r.capability}</td>
              <td>
                <span className={`badge ${r.ready ? 'badge-ok' : 'badge-warn'}`}>
                  {r.ready ? 'GO' : 'NO-GO'}
                </span>
              </td>
              <td>{r.ready_with ?? '—'}</td>
              <td className="muted">{r.chain.join(' → ')}</td>
              <td className="muted">{r.blocked.join('; ') || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>Providers</h3>
      <table>
        <thead>
          <tr>
            <th>provider</th>
            <th>env var</th>
            <th>key present</th>
            <th>available</th>
            <th>capabilities</th>
          </tr>
        </thead>
        <tbody>
          {payload.providers.map((p) => (
            <tr key={p.provider}>
              <td>{p.provider}</td>
              <td>{p.env}</td>
              <td>{p.key_present ? 'yes' : 'no'}</td>
              <td>{p.available ? 'yes' : 'no'}</td>
              <td className="muted">{p.capabilities.join(', ') || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
