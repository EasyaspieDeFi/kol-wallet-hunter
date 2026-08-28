import type { RunSummary } from '../types'

export function RunSelector({
  runs,
  selected,
  onSelect,
}: {
  runs: RunSummary[]
  selected: string | null
  onSelect: (runId: string) => void
}) {
  return (
    <div className="run-selector">
      <label htmlFor="run-select">Run</label>
      <select
        id="run-select"
        value={selected ?? ''}
        onChange={(e) => onSelect(e.target.value)}
      >
        {runs.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {r.run_id} ({r.source})
          </option>
        ))}
      </select>
    </div>
  )
}
