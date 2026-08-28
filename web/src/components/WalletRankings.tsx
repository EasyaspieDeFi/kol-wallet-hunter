import type { WalletRow } from '../types'

function shorten(addr: string): string {
  if (addr.length <= 12) return addr
  return `${addr.slice(0, 6)}…${addr.slice(-6)}`
}

export function WalletRankings({
  wallets,
  selected,
  onSelect,
}: {
  wallets: WalletRow[]
  selected: string | null
  onSelect: (wallet: string) => void
}) {
  if (wallets.length === 0) {
    return (
      <div className="panel">
        <h2>Wallet rankings</h2>
        <div className="muted">No wallets.csv found for this run.</div>
      </div>
    )
  }

  return (
    <div className="panel">
      <h2>Wallet rankings ({wallets.length})</h2>
      <table>
        <thead>
          <tr>
            <th>rank</th>
            <th>wallet</th>
            <th>score</th>
            <th>class</th>
            <th>base rate</th>
            <th>lag survival</th>
            <th>not copyable</th>
            <th>median ROI</th>
            <th>copy PnL</th>
            <th>copy win rate</th>
          </tr>
        </thead>
        <tbody>
          {wallets.map((w) => (
            <tr
              key={w.wallet}
              className={w.wallet === selected ? 'row-selected' : ''}
              onClick={() => onSelect(w.wallet)}
              title="click for wallet evidence"
            >
              <td>{w.rank}</td>
              <td className="mono">{shorten(w.wallet)}</td>
              <td>{Number(w.score).toFixed(4)}</td>
              <td>
                <span className="badge badge-muted">{w.wallet_class}</span>
              </td>
              <td>
                {w.n_events}/{w.base_rate_denom}
              </td>
              <td>{Number(w.lag_survival).toFixed(2)}</td>
              <td>
                {w.not_copyable === 'True' ? (
                  <span className="badge badge-danger">not copyable</span>
                ) : (
                  '—'
                )}
              </td>
              <td>{Number(w.median_roi).toFixed(2)}x</td>
              <td>${Number(w.copy_pnl_usd).toFixed(2)}</td>
              <td>{(Number(w.copy_win_rate) * 100).toFixed(0)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
