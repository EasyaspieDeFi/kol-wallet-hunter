import { useEffect, useState } from 'react'
import { api } from '../api'

export function WalletDetail({ runId, wallet }: { runId: string; wallet: string | null }) {
  const [state, setState] = useState<
    { status: 'empty' } | { status: 'loading' } | { status: 'error'; message: string } | { status: 'ok'; markdown: string }
  >({ status: 'empty' })

  useEffect(() => {
    if (!wallet) {
      setState({ status: 'empty' })
      return
    }
    let cancelled = false
    setState({ status: 'loading' })
    api
      .getEvidence(runId, wallet)
      .then((res) => {
        if (!cancelled) setState({ status: 'ok', markdown: res.markdown })
      })
      .catch((e) => {
        if (!cancelled) setState({ status: 'error', message: e instanceof Error ? e.message : String(e) })
      })
    return () => {
      cancelled = true
    }
  }, [runId, wallet])

  return (
    <div className="panel">
      <h2>Wallet evidence</h2>
      {state.status === 'empty' && (
        <div className="muted">Select a wallet from the rankings table to view its evidence.</div>
      )}
      {state.status === 'loading' && <div className="muted">Loading…</div>}
      {state.status === 'error' && <div className="error-box">{state.message}</div>}
      {state.status === 'ok' && (
        <>
          <div className="muted">
            evidence/{wallet}.md (raw markdown, rendered as-is — no execution, no links followed)
          </div>
          <pre className="markdown-raw">{state.markdown}</pre>
        </>
      )}
    </div>
  )
}
