import type { ActionRunResponse } from '../types'

type Props = {
  running: boolean
  lastAction: ActionRunResponse | null
  onRunFixture: () => void
  onRefresh: () => void
}

export function ActionPanel({ running, lastAction, onRunFixture, onRefresh }: Props) {
  return (
    <section className="panel action-panel">
      <div className="overview-header">
        <div>
          <h2>Actions</h2>
          <p className="muted">
            Safe local actions only. The button below runs the committed replay fixture and writes a
            new report under <code>reports/</code>. It does not use live APIs, sign, trade, alert, or
            display secret values.
          </p>
        </div>
        <div className="action-buttons">
          <button onClick={onRefresh} disabled={running}>Refresh runs</button>
          <button className="primary-button" onClick={onRunFixture} disabled={running}>
            {running ? 'Running fixture…' : 'Generate demo report'}
          </button>
        </div>
      </div>

      {lastAction && <ActionResult result={lastAction} />}
    </section>
  )
}

function ActionResult({ result }: { result: ActionRunResponse }) {
  if (result.error) {
    return (
      <div className="action-result action-error">
        <strong>Action failed</strong>
        <p>{result.message}</p>
        {result.stderr && <pre className="markdown-raw">{result.stderr}</pre>}
      </div>
    )
  }

  return (
    <div className="action-result action-ok">
      <div className="overview-header">
        <strong>Demo report generated</strong>
        <span className="badge badge-ok">{result.run_id}</span>
      </div>
      <p>{result.message}</p>
      <div className="stat-grid compact-stats">
        <div className="stat"><div className="stat-value">{result.summary.events}</div><div className="stat-label">events</div></div>
        <div className="stat"><div className="stat-value">{result.summary.confirmed}</div><div className="stat-label">confirmed</div></div>
        <div className="stat"><div className="stat-value">{result.summary.ranked_wallets}</div><div className="stat-label">ranked wallets</div></div>
        <div className="stat"><div className="stat-value">{result.summary.excluded_wallets}</div><div className="stat-label">excluded</div></div>
      </div>
      <div className="muted mono">{result.out_dir}</div>
    </div>
  )
}
