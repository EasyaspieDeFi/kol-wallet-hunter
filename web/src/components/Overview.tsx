import type { RunDetail } from '../types'

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="stat">
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  )
}

export function Overview({ detail }: { detail: RunDetail }) {
  const run = detail.run

  if (!run) {
    return (
      <div className="panel">
        <p>This run has no <code>run.json</code> — showing whatever files were found.</p>
      </div>
    )
  }

  return (
    <div className="panel">
      <div className="overview-header">
        <div>
          <h2>{run.run_id}</h2>
          <div className="muted">
            started {run.started_at} · source: {detail.source} · cache mode: {run.cache_mode} ·
            config hash {run.config_hash}
          </div>
        </div>
        <span className={`badge ${run.wallets.ranked > 0 ? 'badge-ok' : 'badge-warn'}`}>
          {run.wallets.ranked} wallet{run.wallets.ranked === 1 ? '' : 's'} ranked
        </span>
      </div>

      <div className="stat-grid">
        <Stat label="events supplied" value={run.events.supplied} />
        <Stat label="events confirmed" value={run.events.confirmed} />
        <Stat label="wallets ranked" value={run.wallets.ranked} />
        <Stat label="wallets excluded" value={run.wallets.excluded} />
        <Stat label="network calls" value={run.network_calls} />
        <Stat label="cost (USD)" value={`$${run.cost_usd.toFixed(2)}`} />
      </div>

      <div className="cache-stats muted">
        cache: {run.cache.hits} hit{run.cache.hits === 1 ? '' : 's'} / {run.cache.misses} miss
        {run.cache.misses === 1 ? '' : 'es'} / {run.cache.writes} write{run.cache.writes === 1 ? '' : 's'}
      </div>

      {run.warnings.length > 0 ? (
        <div className="warnings">
          <strong>Warnings</strong>
          <ul>
            {run.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      ) : (
        <div className="muted">No warnings recorded for this run.</div>
      )}

      <details className="report-details">
        <summary>Raw report.md</summary>
        <pre className="markdown-raw">{detail.report_md ?? '(report.md not found for this run)'}</pre>
      </details>
    </div>
  )
}
