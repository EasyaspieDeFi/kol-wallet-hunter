# Wallet `AfaZy8bZ5iTdKAjJyWb4C6sfjSbxuugoidT2x6MaVHrF`

- Class: **alpha_candidate**
- Score: **0.5003** (rank 2)
- Base rate: 4 qualifying / 16 distinct tokens bought
- Shrunk precision: 0.1222 (raw 0.2500)
- Cluster: `AfaZy8bZ5iTdKAjJyWb4C6sfjSbxuugoidT2x6MaVHrF` (size 1)

## Why this classification

- median lead vs pump 1200s over 4 events
- base rate 4/16 tokens bought in window

## Events

| event | first buy | tx | lead vs pump | lead vs mention | bought | entry | realized | peak | capture |
|---|---|---|---|---|---|---|---|---|---|
| `evt_001` | 2026-07-14T17:52:00Z | `9b8PiR…r5Aoot` | 1200s | 2400s | $1,300 | 0.00100000 | +1.76x | +1.93x | 0.91 |
| `evt_002` | 2026-07-15T17:52:00Z | `8BQ9vf…WEQBUD` | 1200s | 2400s | $1,300 | 0.00100000 | +1.76x | +1.93x | 0.91 |
| `evt_003` | 2026-07-16T17:52:00Z | `i3JbZe…HGYRJ6` | 1200s | 2400s | $1,300 | 0.00100000 | +1.76x | +1.93x | 0.91 |
| `evt_004` | 2026-07-17T17:52:00Z | `7PnQTG…ry3FMB` | 1200s | 2400s | $1,300 | 0.00100000 | +1.76x | +1.93x | 0.91 |

## Copy simulation

- Lag modelled: **45s**, size $500
- PnL: **$+1,987.92** over 4 trades (0 skipped)
- Win rate: 100.00% · max drawdown $0.00
- **Lag survival: 1.00**

### Latency sensitivity

| lag | copy PnL | win rate | survival |
|---|---|---|---|
| 5s | $+1,987.92 | 100.00% | 1.00 |
| 15s | $+1,987.92 | 100.00% | 1.00 |
| 45s | $+1,987.92 | 100.00% | 1.00 |
| 120s | $+1,987.92 | 100.00% | 1.00 |

## Score components

```json
{
  "raw": {
    "capture": 0.910121,
    "consistency": 1.0,
    "earliness_mention": 0.666667,
    "earliness_pump": 0.333333,
    "precision": 0.122222,
    "recency": 0.528009,
    "roi": 1.76,
    "size": 0.778561,
    "support": 0.4
  },
  "weighted_sum": 0.001025,
  "z": {
    "capture": 0.0,
    "consistency": 0.0,
    "earliness_mention": 0.0,
    "earliness_pump": 0.0,
    "precision": 0.0,
    "recency": -1.8e-05,
    "roi": 0.0,
    "size": 0.02564,
    "support": 0.0
  }
}
```
