import type { EventRow } from '../types'

function statusBadge(status: string) {
  const cls = status === 'confirmed' ? 'badge-ok' : status === 'rejected' ? 'badge-danger' : 'badge-warn'
  return <span className={`badge ${cls}`}>{status}</span>
}

export function EventsTable({ events }: { events: EventRow[] }) {
  if (events.length === 0) {
    return (
      <div className="panel">
        <h2>Events</h2>
        <div className="muted">No events.csv found for this run.</div>
      </div>
    )
  }

  return (
    <div className="panel">
      <h2>Events ({events.length})</h2>
      <table>
        <thead>
          <tr>
            <th>event</th>
            <th>mint</th>
            <th>status</th>
            <th>KOL</th>
            <th>mention ts</th>
            <th>pump start</th>
            <th>peak mult</th>
            <th>buyers</th>
            <th>resolve confidence</th>
            <th>resolve method</th>
            <th>reject reason</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.event_id}>
              <td>{e.event_id}</td>
              <td className="mono" title={e.mint}>
                {shorten(e.mint)}
              </td>
              <td>{statusBadge(e.status)}</td>
              <td>{e.kol}</td>
              <td className="muted">{e.mention_ts}</td>
              <td className="muted">{e.pump_start_ts}</td>
              <td>{e.peak_mult}</td>
              <td>{e.buyer_count}</td>
              <td>{e.resolve_confidence}</td>
              <td className="muted">{e.resolve_method}</td>
              <td className="muted">{e.reject_reason || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function shorten(addr: string): string {
  if (addr.length <= 12) return addr
  return `${addr.slice(0, 6)}…${addr.slice(-6)}`
}
