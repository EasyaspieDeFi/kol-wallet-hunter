# Wallet `ERJkpZHNNQKgaDoPgBLsBGLpafPHLHoi1BuXNX6L2p6L`

- Class: **alpha_candidate**
- Score: **0.5448** (rank 1)
- Base rate: 4 qualifying / 16 distinct tokens bought
- Shrunk precision: 0.1222 (raw 0.2500)
- Cluster: `ERJkpZHNNQKgaDoPgBLsBGLpafPHLHoi1BuXNX6L2p6L` (size 1)

## Why this classification

- median lead vs pump 1500s over 4 events
- base rate 4/16 tokens bought in window

## Events

| event | first buy | tx | lead vs pump | lead vs mention | bought | entry | realized | peak | capture |
|---|---|---|---|---|---|---|---|---|---|
| `evt_001` | 2026-07-14T17:47:00Z | `FwEzes…V1sHLe` | 1500s | 2700s | $1,200 | 0.00100000 | +1.76x | +1.93x | 0.91 |
| `evt_002` | 2026-07-15T17:47:00Z | `3oWFsg…RojCWz` | 1500s | 2700s | $1,200 | 0.00100000 | +1.76x | +1.93x | 0.91 |
| `evt_003` | 2026-07-16T17:47:00Z | `3ovDFn…WmE1Wp` | 1500s | 2700s | $1,200 | 0.00100000 | +1.76x | +1.93x | 0.91 |
| `evt_004` | 2026-07-17T17:47:00Z | `BHhDHW…A491uS` | 1500s | 2700s | $1,200 | 0.00100000 | +1.76x | +1.93x | 0.91 |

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
    "earliness_mention": 0.75,
    "earliness_pump": 0.416667,
    "precision": 0.122222,
    "recency": 0.52798,
    "roi": 1.76,
    "size": 0.769877,
    "support": 0.4
  },
  "weighted_sum": 0.179497,
  "z": {
    "capture": 0.0,
    "consistency": 0.0,
    "earliness_mention": 1.0,
    "earliness_pump": 1.0,
    "precision": 0.0,
    "recency": -0.999991,
    "roi": 0.0,
    "size": -1.012574,
    "support": 0.0
  }
}
```
