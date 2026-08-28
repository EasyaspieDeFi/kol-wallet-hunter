# Real event seed schema

Use seed files to curate the first 20–100 real KOL-pump events before spending provider calls.

Validate offline:

```bash
uv run khunt events validate templates/events.seed.yaml
uv run khunt events validate templates/events.seed.csv
```

Import after validation:

```bash
uv run khunt --cache-mode live events import my-events.yaml
```

Validation contacts no providers. Importing can contact providers if a row needs token resolution.

## Supported formats

- YAML: root object with `version`, optional `defaults`, and `events` list.
- CSV: columns listed below.

## Columns / fields

- `id` — required, unique stable event id, e.g. `evt_real_0001`.
- `mint` — preferred Solana token mint.
- `symbol` — optional ticker when mint is unknown; ambiguous.
- `resolvable_from` — optional URL/text source to help resolve a ticker.
- `mention_ts` — UTC timestamp of the KOL mention.
- `pump_ts` — optional UTC timestamp if the pump start is manually known.
- `kol` — KOL handle/source label.
- `notes` — analyst notes.

Each row needs at least one token identifier: `mint`, `symbol`, or `resolvable_from`.

Each row needs at least one anchor timestamp: `mention_ts` or `pump_ts`.

## Timestamp rule

Timestamps must include `Z` or an explicit offset like `-04:00`.

Accepted:

```yaml
mention_ts: '2026-07-14T18:32:00Z'
mention_ts: '2026-07-16T22:11:30-04:00'
```

Rejected:

```yaml
mention_ts: '2026-07-14T18:32:00'
```

Reason: human-curated tweet times are often read in local time. Treating a bare local timestamp as UTC silently shifts every lead-time measurement.

## Duplicate rule

Duplicates are errors:

- duplicate `id`, or
- same `mint` plus same anchor timestamp.

Duplicate pumps inflate wallet repeatability and precision scores.

## Corpus size rule

Files below 20 valid events can validate, but produce a warning. Scores below roughly 20–30 confirmed events are mostly noise.
