# Corpus review — confirm every mint before spending a provider call

Resolved keyless via DexScreener. Ticker search on Solana returns at most
30 pairs and is heavily polluted by copycats, so **an automated pick is a
starting point, not an answer.** Three known-bad picks are already
corrected below; assume others remain.

Ranking used: distinct DEX pair count, then 24h volume. Pair count beats
liquidity because liquidity is trivially faked — FARTCOIN's top search hit
advertised $2.3B liquidity against $4 of daily volume.

| ✓ | Tier | Ticker | Chosen mint | Pairs | Liquidity | Launch (pump_ts) | Source |
|---|------|--------|-------------|------:|----------:|------------------|--------|
| ☐ | T1 | `AI16Z` | `HeLp6NuQkmYB4pYWo2zYs22mESHXPQYzXbB8n4V98jwC` | 23 | $59,909 | 2024-10-25T17:05:44Z | search-top |
| ☐ | T1 | `BOME` | `ukHH6c7mMyiWCf1b9pnWe25TSpkDDt3H5pQZgZ74J82` | 19 | $16,853,217 | 2024-03-14T07:21:53Z | search-top |
| ☐ | T1 | `DADDY` | `4Cnk9EPnW5ixfLZatCPJjDB1PUtcRpVVgTQukm9epump` | 15 | $1,083,481 | 2024-06-09T20:18:19Z | search-top |
| ☐ | T1 | `ELIZAOS` | `DuMbhu7mvQvqQHGcnikDgb4XegXJRyhUBfdU22uELiZA` | 4 | $9,589 | 2025-11-11T23:25:04Z | search-top |
| ☐ | T1 | `JAILSTOOL` | `AxriehR6Xw3adzHopnvMn7GcpRFcD41ddpiTWMg6pump` | 3 | $494,857 | 2025-02-08T20:43:24Z | search-top |
| ☐ | T1 | `LIBRA` | `Bo9jh3wsmcC2AjakLWzNmKJ3SgtZmXEcSaW7L2FAvUsU` | 7 | $6,977 | 2025-02-14T22:02:29Z | search-top |
| ☐ | T1 | `MELANIA` | `FUAfBo2jgks6gB4Z4LfZkqSZgzNucisEHqnNebaRxM1P` | 19 | $14,060,225 | 2025-01-19T21:08:29Z | search-top |
| ☐ | T1 | `MEW` | `MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5` | 12 | $8,943,122 | 2024-03-26T05:22:14Z | search-top |
| ☐ | T1 | `MOTHER` | `3S8qX1MsMqRbiwKg2cQyx7nis1oHMgaCuc9c4VfvVdPN` | 9 | $408,622 | 2024-05-28T21:04:36Z | search-top |
| ☐ | T1 | `PENGU` | `2zMMhcVQEXDtdE6vsFS7S7D5oUodfJHE8vd1gnBouauv` | 13 | $4,514,079 | 2024-12-17T12:46:04Z | search-top |
| ☐ | T1 | `PUMP` | `pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn` | 19 | $23,185,030 | 2025-07-14T16:54:11Z | search-top |
| ☐ | T1 | `SLERF` | `7BgBvyjrZX1YKz4oh9mjb8ZScatkkwb8DzFx7LoiVkM3` | 13 | $18,006,171 | 2024-03-18T07:30:25Z | verified-override |
| ☐ | T1 | `TRUMP` | `6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN` | 11 | $25,389,107 | 2025-01-18T02:01:33Z | search-top |
| ☐ | T1 | `VINE` | `6AJcP7wuLwmRYLBNbi825wgguaPsWzPBEHcHndpRpump` | 20 | $1,525,053 | 2025-01-23T00:22:43Z | search-top |
| ☐ | T2 | `ALCH` | `HNg5PYJmtqcmzXrv6S9zP1CDKk5BgDuyFBxbvNApump` | 11 | $2,566,697 | 2024-11-27T17:56:51Z | search-top |
| ☐ | T2 | `GRIFFAIN` | `KENJSUYLASHUMfHyy5o4Hp2FdNqZg1AsUPhfH2kYvEP` | 6 | $1,684,235 | 2024-11-03T00:26:53Z | search-top |
| ☐ | T2 | `LAUNCHCOIN` | `Ey59PH7Z4BFU4HjyKnyMdWt5GGN76KazTAwQihoUXRnk` | 5 | $27,279 | 2025-01-24T03:39:52Z | search-top |
| ☐ | T2 | `MEMESAI` | `39qibQxVzemuZTEvjSB7NePhw9WyyHdQCqP8xmBMpump` | 3 | $115,088 | 2024-10-13T22:11:29Z | search-top |
| ☐ | T2 | `RETARDIO` | `6ogzHhzdrQr9Pgv6hZ2MNze7UrzBMAFyBBWUYp1Fhitx` | 18 | $434,935 | 2024-02-01T22:08:06Z | search-top |
| ☐ | T2 | `SNAI` | `Hjw6bEcHtbHGpQr8onG3izfJY5DJiWdt7uk2BfdSpump` | 3 | $134,571 | 2024-12-20T19:10:15Z | search-top |
| ☐ | T2 | `TROLL` | `5UUH9RTDiSpq6HKS6bp4NdU9PNJpXRXuiw6ShBTBhgH2` | 17 | $3,375,935 | 2025-04-20T18:30:26Z | search-top |
| ☐ | T2 | `USELESS` | `Dz9mQ9NzkBcCsuGPFJ3r1bS4wgqKMHBPiVuniW8Mbonk` | 21 | $2,426,518 | 2025-05-10T14:23:16Z | search-top |
| ☐ | T3 | `ACT` | `GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump` | 9 | $1,518,225 | 2024-10-19T11:36:39Z | search-top |
| ☐ | T3 | `BILLY` | `3B5wuUrMEi5yATD7on46hKfej3pfmd7t1RKgrsN3pump` | 7 | $394,218 | 2024-06-17T01:39:22Z | search-top |
| ☐ | T3 | `CHILLGUY` | `Df6yfrKC8kZE3KNkrHERKzAetSxbrWeniQfyJY4Jpump` | 21 | $1,511,548 | 2024-11-15T20:08:22Z | search-top |
| ☐ | T3 | `FARTCOIN` | `9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump` | 30 | $11,721,774 | 2024-10-18T06:09:47Z | verified-override |
| ☐ | T3 | `FWOG` | `A8C3xuqscfmyLrte3VmTqrAq8kgMASius9AFNANwpump` | 17 | $1,553,125 | 2024-07-30T01:34:17Z | search-top |
| ☐ | T3 | `GIGA` | `63LfDmNb3MQ8mw9MtZ2To9bEA2M71kZUUGq5tiJxcqj9` | 6 | $1,950,034 | 2024-01-04T21:19:46Z | search-top |
| ☐ | T3 | `GOAT` | `CzLSujWBLFsSjncfkh59rUFqvafWcY5tzedWJSuypump` | 11 | $1,523,566 | 2024-10-10T21:19:04Z | search-top |
| ☐ | T3 | `MICHI` | `5mbK36SZ7J19An8jFochhQS4of8g6BwUjbeCSxBSoWdp` | 10 | $422,362 | 2024-04-08T04:44:43Z | search-top |
| ☐ | T3 | `MOODENG` | `ED5nyyWEzpPPiWimP8vYm7sD7TD3LAt3Q3gRTWHzPJBY` | 16 | $2,739,779 | 2024-09-10T18:53:07Z | search-top |
| ☐ | T3 | `PNUT` | `2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump` | 30 | $3,435,220 | 2024-10-31T15:06:46Z | verified-override |
| ☐ | T3 | `POPCAT` | `7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr` | 20 | $3,977,894 | 2023-12-12T21:04:04Z | search-top |
| ☐ | T3 | `WIF` | `EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm` | 30 | $6,190,648 | 2023-11-20T19:54:30Z | verified-override |
| ☐ | T3 | `ZEREBRO` | `8x5VqbHA8D7NkD52uNuS5nnt3PwA8pLD34ymskeSo2Wn` | 20 | $3,474,100 | 2024-10-28T19:08:27Z | search-top |

## Alternates seen per ticker

If the chosen mint above looks wrong, the runners-up are here.

**AI16Z** (T1)  
- `HeLp6NuQkmYB4pYWo2zYs22mESHXPQYzXbB8n4V98jwC` — 23 pairs, $59,909 liq, $220,470 vol24, first 2024-10-25T17:05:44Z ← chosen
- `4uiMdqnGLm4L1A5BXrxELYJtf3mLPJWFGi5wdYNhpump` — 1 pairs, $3,710 liq, $40,878 vol24, first 2026-08-26T16:09:09Z
- `4CNULjwdJgggNhczHSioYBJQj791q3qgK2NbXND8Tr2R` — 1 pairs, $3,232 liq, $33,803 vol24, first 2026-08-26T14:43:09Z

**BOME** (T1)  
- `ukHH6c7mMyiWCf1b9pnWe25TSpkDDt3H5pQZgZ74J82` — 19 pairs, $16,853,217 liq, $1,258,615 vol24, first 2024-03-14T07:21:53Z ← chosen
- `9AXr9RLcaicvTUj87oTQgyVooNiKUX9J8YC6r3AkDH9z` — 1 pairs, $198,074,092 liq, $4 vol24, first 2025-05-14T09:23:14Z

**DADDY** (T1)  
- `4Cnk9EPnW5ixfLZatCPJjDB1PUtcRpVVgTQukm9epump` — 15 pairs, $1,083,481 liq, $247,273 vol24, first 2024-06-09T20:18:19Z ← chosen
- `Hjf1Uwu2GjoJSS2Y2atospKnASwg3DQMRBFcF421pump` — 1 pairs, $3,982 liq, $2 vol24, first 2025-02-27T09:31:32Z

**ELIZAOS** (T1)  
- `DuMbhu7mvQvqQHGcnikDgb4XegXJRyhUBfdU22uELiZA` — 4 pairs, $9,589 liq, $13,649 vol24, first 2025-11-11T23:25:04Z ← chosen
- `4VgqCkGgeXXAW2MNsfxhyKshGRWgeSrm7e8HvE8Epump` — 1 pairs, $5,198 liq, $557 vol24, first 2025-12-30T09:39:40Z

**LIBRA** (T1)  
- `Bo9jh3wsmcC2AjakLWzNmKJ3SgtZmXEcSaW7L2FAvUsU` — 7 pairs, $6,977 liq, $558 vol24, first 2025-02-14T22:02:29Z ← chosen
- `7Zt2KUh5mkpEpPGcNcFy51aGkh9Ycb5ELcqRH1n2GmAe` — 3 pairs, $31,731 liq, $748 vol24, first 2024-07-05T19:03:20Z
- `2VhRCibwGPrrqeuQHMxAdigcQTuYqJbzSxh47WcFpump` — 1 pairs, $0 liq, $2,437 vol24, first 2026-08-28T03:23:00Z

**MELANIA** (T1)  
- `FUAfBo2jgks6gB4Z4LfZkqSZgzNucisEHqnNebaRxM1P` — 19 pairs, $14,060,225 liq, $276,479 vol24, first 2025-01-19T21:08:29Z ← chosen
- `EPh9aByzM1fLABgmKZbsDRhmzX6TAx7Ur53ptEDRpump` — 1 pairs, $0 liq, $35,916 vol24, first 2026-08-27T14:56:13Z
- `EFmGNjLuu1TDaSBesxrbUY2LrqykMHY9i4fr5LWNpump` — 1 pairs, $0 liq, $4,912 vol24, first 2026-08-27T14:56:33Z

**MEW** (T1)  
- `MEW1gQWJ3nEXg2qgERiKu7FAFj79PHvQVREQUzScPP5` — 12 pairs, $8,943,122 liq, $334,577 vol24, first 2024-03-26T05:22:14Z ← chosen
- `BV81YGPDgNoQzFRiaF69aebNN2DA5D4SJN18tVQSpump` — 1 pairs, $0 liq, $2,237 vol24, first 2026-08-27T14:10:18Z
- `ARUbmGnhz353g1HWhDcU5wZwAnag2KvNrMje5nj3pump` — 1 pairs, $0 liq, $2,229 vol24, first 2026-08-27T18:25:43Z

**MOTHER** (T1)  
- `3S8qX1MsMqRbiwKg2cQyx7nis1oHMgaCuc9c4VfvVdPN` — 9 pairs, $408,622 liq, $14,992 vol24, first 2024-05-28T21:04:36Z ← chosen
- `BzRe8moEaWxatGZk2rAeu1s5g5uqfzA2G33XHBsipump` — 1 pairs, $0 liq, $11,518 vol24, first 2026-08-27T21:05:58Z
- `FTRPbiFzt4YKkseMeP6jdUmstRXzDp1znq6FAj3apump` — 1 pairs, $0 liq, $1,595 vol24, first 2026-08-28T00:29:48Z

**PENGU** (T1)  
- `2zMMhcVQEXDtdE6vsFS7S7D5oUodfJHE8vd1gnBouauv` — 13 pairs, $4,514,079 liq, $5,570,390 vol24, first 2024-12-17T12:46:04Z ← chosen
- `9Qq3cwZkScM2TUXLHaMWJHxaJYaPEeG1uP1UmuFCCh7R` — 1 pairs, $2,431,553,227 liq, $4 vol24, first 2025-08-10T03:04:20Z
- `CdQCGbC57drZyMbRcbdWd3MMkRjLWRbvBzWkarFchMT7` — 1 pairs, $1,984,923,495 liq, $4 vol24, first 2025-10-02T14:38:46Z

**PUMP** (T1)  
- `pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn` — 19 pairs, $23,185,030 liq, $38,229,973 vol24, first 2025-07-14T16:54:11Z ← chosen
- `9593dFjsLKKRAaz4LX1eK2DDEgrzfu3idb6yvMysD6A1` — 1 pairs, $2,050,376 liq, $120,031 vol24, first 2026-08-02T05:22:11Z
- `EeFtEwnbSMVFdMbrgsHEVgpVZBzvVwVCawofw3SDpump` — 1 pairs, $0 liq, $22,009 vol24, first 2026-08-27T16:41:27Z

**SLERF** (T1)  
- `9999FVbjHioTcoJpoBiSjpxHW6xEn3witVuXKqBh2RFQ` — 4 pairs, $173,120 liq, $4,854 vol24, first 2025-10-21T00:28:03Z
- `7BgBvyjrZX1YKz4oh9mjb8ZScatkkwb8DzFx7LoiVkM3` — 4 pairs, $18,005,664 liq, $985 vol24, first 2024-03-18T07:30:25Z ← chosen
- `Fgy66m7yjq776WTErRNkGgfrPF7fCMfDyMcC8vDMpump` — 1 pairs, $7,583 liq, $0 vol24, first 2026-06-30T16:15:55Z

**TRUMP** (T1)  
- `6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN` — 11 pairs, $25,389,107 liq, $49,847,918 vol24, first 2025-01-18T02:01:33Z ← chosen
- `HaP8r3ksG76PhQLTqR8FYBeNiQpejcFbQmiHbg787Ut1` — 1 pairs, $10,016 liq, $217 vol24, first 2024-01-20T15:38:29Z
- `TMPKzJfNTHAUYz7QsaB51pb6Dap5diwTxbUDksj7n8G` — 1 pairs, $1,764,740 liq, $94 vol24, first 2026-03-01T10:11:29Z

**VINE** (T1)  
- `6AJcP7wuLwmRYLBNbi825wgguaPsWzPBEHcHndpRpump` — 20 pairs, $1,525,053 liq, $145,544 vol24, first 2025-01-23T00:22:43Z ← chosen
- `HLJzUzWU7eFKDCvuoJ6cQCYxkinE1cXCZjxWJWwWpump` — 1 pairs, $8,323 liq, $6 vol24, first 2025-06-21T18:03:25Z
- `7Rw7b6eQBuE2PqFc5hTwyhwmZcMxop5kQgeFejhJpQ4X` — 1 pairs, $65,536,542 liq, $4 vol24, first 2025-08-20T12:48:31Z

**ALCH** (T2)  
- `HNg5PYJmtqcmzXrv6S9zP1CDKk5BgDuyFBxbvNApump` — 11 pairs, $2,566,697 liq, $351,719 vol24, first 2024-11-27T17:56:51Z ← chosen
- `ENtrNTCs7he7qGSVpGWBefz7Unna3Wq2MW7u526SPv4` — 1 pairs, $116,150,570 liq, $4 vol24, first 2025-01-11T17:59:40Z

**GRIFFAIN** (T2)  
- `KENJSUYLASHUMfHyy5o4Hp2FdNqZg1AsUPhfH2kYvEP` — 6 pairs, $1,684,235 liq, $197,649 vol24, first 2024-11-03T00:26:53Z ← chosen
- `A4XCxnzggEE5ZApNfHQ13bM752ckLyoktZRdxhLEHWHr` — 1 pairs, $519,043,755 liq, $4 vol24, first 2025-01-06T19:11:15Z

**LAUNCHCOIN** (T2)  
- `Ey59PH7Z4BFU4HjyKnyMdWt5GGN76KazTAwQihoUXRnk` — 5 pairs, $27,279 liq, $4,108 vol24, first 2025-01-24T03:39:52Z ← chosen
- `6sbddfSKuUAh7GWEWd6o76q7Q7AA3Kb9F39mGH2fwS5P` — 1 pairs, $214,623,407 liq, $4 vol24, first 2025-05-14T09:16:37Z

**MEMESAI** (T2)  
- `39qibQxVzemuZTEvjSB7NePhw9WyyHdQCqP8xmBMpump` — 3 pairs, $115,088 liq, $1,740 vol24, first 2024-10-13T22:11:29Z ← chosen
- `4i7AHzGkMRfuq7dsDtDYRJhNPWJox4Lgh5kN2Awhpump` — 1 pairs, $39,596 liq, $1,971 vol24, first 2026-07-11T06:56:43Z
- `8D9foi1nqfabp8D3uNJCrzt1xkvxq8xHYH8Lxb4fbonk` — 1 pairs, $30,483 liq, $0 vol24, first 2025-10-16T17:29:36Z

**RETARDIO** (T2)  
- `6ogzHhzdrQr9Pgv6hZ2MNze7UrzBMAFyBBWUYp1Fhitx` — 18 pairs, $434,935 liq, $52,591 vol24, first 2024-02-01T22:08:06Z ← chosen
- `ERZWhxVkybtpRsCtUchMygcTMUqaAuEDvpjDLgHtNkaX` — 1 pairs, $0 liq, $10 vol24, first ?

**SNAI** (T2)  
- `Hjw6bEcHtbHGpQr8onG3izfJY5DJiWdt7uk2BfdSpump` — 3 pairs, $134,571 liq, $506 vol24, first 2024-12-20T19:10:15Z ← chosen
- `APbVLtq66bKBpUUdncHtVSab9TM1UrcqZ9wodXzmpump` — 1 pairs, $61,798 liq, $1,456 vol24, first 2025-12-23T22:27:30Z
- `Fj732haAQoW2GfL73bwThJFNAvAcCoHZ6vmUnFA2rxyh` — 1 pairs, $54,487,556 liq, $4 vol24, first 2025-01-12T20:53:06Z

**TROLL** (T2)  
- `5UUH9RTDiSpq6HKS6bp4NdU9PNJpXRXuiw6ShBTBhgH2` — 17 pairs, $3,375,935 liq, $1,840,412 vol24, first 2025-04-20T18:30:26Z ← chosen
- `TDtNdhCcJcarSCiLzYVGiJFcQnHFJcGijVsK6nNiEN1` — 1 pairs, $106,719,598 liq, $94 vol24, first 2026-05-20T10:53:21Z

**USELESS** (T2)  
- `Dz9mQ9NzkBcCsuGPFJ3r1bS4wgqKMHBPiVuniW8Mbonk` — 21 pairs, $2,426,518 liq, $1,603,605 vol24, first 2025-05-10T14:23:16Z ← chosen
- `4eq97mpYiLSgFqPuKMbUEwE1J3QWZuFwP6BTSbRPbonk` — 1 pairs, $0 liq, $10,261 vol24, first 2026-08-27T16:10:52Z
- `4BEWPtqxqFHU5DYczzdc7HxTawWpjcd3C44LQqKDmoon` — 1 pairs, $84,720 liq, $5 vol24, first 2025-07-31T00:05:55Z

**ACT** (T3)  
- `GJAFwWjJ3vnTsrQVabjBVK2TYB1YtRCQXRDfDgUnpump` — 9 pairs, $1,518,225 liq, $202,752 vol24, first 2024-10-19T11:36:39Z ← chosen
- `BQ1Q7B4L5hRNZu8fvPhob1uS1bMTY9XwEb3Ny2sRBvS3` — 2 pairs, $7 liq, $1 vol24, first 2026-08-19T22:01:43Z
- `6ChkJxiCJPS3rFteknwSup73S6oceWqaG6QyDiFyd3HY` — 1 pairs, $195,940,497 liq, $4 vol24, first 2025-01-31T17:41:07Z

**BILLY** (T3)  
- `3B5wuUrMEi5yATD7on46hKfej3pfmd7t1RKgrsN3pump` — 7 pairs, $394,218 liq, $44,829 vol24, first 2024-06-17T01:39:22Z ← chosen
- `8EzagXspppz7uurbQGQ33R3dwqJL5y8e8Q3txxRNpump` — 4 pairs, $26,967 liq, $2,158 vol24, first 2026-06-17T09:40:30Z
- `2WDjdDj6W1PJpQ8ea4nXZ95VFKNko18DtGYzqUuipump` — 2 pairs, $38,990 liq, $13,814 vol24, first 2026-08-17T03:27:01Z

**CHILLGUY** (T3)  
- `Df6yfrKC8kZE3KNkrHERKzAetSxbrWeniQfyJY4Jpump` — 21 pairs, $1,511,548 liq, $821,908 vol24, first 2024-11-15T20:08:22Z ← chosen
- `7mPw7xauaC7QAiRN7WAUT6fPQuBLDLeZyHbc7bgCpump` — 1 pairs, $0 liq, $6,254 vol24, first 2026-08-27T16:36:35Z
- `HvpPbDim5n5C25osc2krBbAvXFe3c7a7uU2P8d1EbmdF` — 1 pairs, $23,989,504 liq, $5 vol24, first 2025-01-04T13:36:11Z

**FARTCOIN** (T3)  
- `9hiyfXKDmVh9EDshZqP5PEuz6rG1AbrLBD7rRhUd4GWd` — 1 pairs, $136,585,449 liq, $4 vol24, first 2025-01-02T15:49:48Z
- `BGqBuTQiTkaQJSc97g8vq4s7yzJ6afUemLTKtzVgcR6h` — 1 pairs, $2,339,284,849 liq, $4 vol24, first 2025-01-19T20:22:28Z
- `3mvGWvLF4UqRENwUrtddQ5mhmadfud25xsMN8Gv7eDka` — 1 pairs, $1,193,243,298 liq, $4 vol24, first 2025-05-09T05:41:25Z

**FWOG** (T3)  
- `A8C3xuqscfmyLrte3VmTqrAq8kgMASius9AFNANwpump` — 17 pairs, $1,553,125 liq, $111,225 vol24, first 2024-07-30T01:34:17Z ← chosen
- `B4z637sPuJgpeAF7VtxH1q5THSVqZ87ouKupGQj4HWhG` — 1 pairs, $179,241,091 liq, $4 vol24, first 2025-01-19T20:28:55Z

**GIGA** (T3)  
- `63LfDmNb3MQ8mw9MtZ2To9bEA2M71kZUUGq5tiJxcqj9` — 6 pairs, $1,950,034 liq, $415,266 vol24, first 2024-01-04T21:19:46Z ← chosen
- `9EphpMgvLKefRKZJWG582xoUZQfJR1c2e7XSn1mnanx3` — 1 pairs, $103,710 liq, $46 vol24, first 2026-08-25T17:16:50Z
- `4HH28JezeYFYGJNHz8PBivGbBPSDtvQVKqHyMPPyhT6v` — 1 pairs, $85,926,777 liq, $4 vol24, first 2025-10-13T15:59:28Z

**GOAT** (T3)  
- `CzLSujWBLFsSjncfkh59rUFqvafWcY5tzedWJSuypump` — 11 pairs, $1,523,566 liq, $158,483 vol24, first 2024-10-10T21:19:04Z ← chosen
- `7X84qLj14hs5j1YNGimWfhMEVMrnrCtkMUDnkWyk8jKA` — 2 pairs, $43,360 liq, $1,205 vol24, first 2024-05-15T15:40:52Z
- `3qcznJuCU2F7WHxRRxR9GoUfBPbMr5Ky1yTcZExrpump` — 1 pairs, $0 liq, $62,177 vol24, first 2026-08-27T20:01:42Z

**MICHI** (T3)  
- `5mbK36SZ7J19An8jFochhQS4of8g6BwUjbeCSxBSoWdp` — 10 pairs, $422,362 liq, $5,073 vol24, first 2024-04-08T04:44:43Z ← chosen
- `AywAYdNJnSLSXwKWYxDciPjqGRnwp4iZdQptuuQTpump` — 3 pairs, $191,913 liq, $21,355 vol24, first 2026-03-10T21:04:42Z
- `HcZLDZHDKHKxUJvGJ4C4hX5cDNfoCindFoCzuiwipump` — 1 pairs, $0 liq, $10,019 vol24, first 2026-08-28T04:24:49Z

**MOODENG** (T3)  
- `ED5nyyWEzpPPiWimP8vYm7sD7TD3LAt3Q3gRTWHzPJBY` — 16 pairs, $2,739,779 liq, $294,104 vol24, first 2024-09-10T18:53:07Z ← chosen
- `6asRuqr7yJtqDaqRcPBL5A3J8Q5LyuQt6tqy1N5cpump` — 1 pairs, $38,401 liq, $718 vol24, first 2024-09-10T21:09:41Z
- `G4Jpb7fe5ipRRyRGLz3umw8THqH5boXSFSpqNdurpxFT` — 1 pairs, $11,261,495 liq, $4 vol24, first 2025-01-12T20:37:43Z

**PNUT** (T3)  
- `2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump` — 2 pairs, $116 liq, $2 vol24, first 2024-12-17T19:08:44Z ← chosen
- `Ga48CTAFqfXnXGUVS2AkBE5giAKQSLogtrShDYEjpump` — 1 pairs, $0 liq, $36,292 vol24, first 2026-08-27T17:15:33Z
- `9Bp97Ad7yJfRzy21XiScjeSDYL9FCj3unbRYn9mwpump` — 1 pairs, $0 liq, $19,246 vol24, first 2026-08-27T03:02:22Z

**POPCAT** (T3)  
- `7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr` — 20 pairs, $3,977,894 liq, $531,496 vol24, first 2023-12-12T21:04:04Z ← chosen
- `DW8JDjZL5oXgFxqgCS3zk654dipdGb4oWvRL7h4Ywfqx` — 1 pairs, $0 liq, $152 vol24, first ?
- `AsmDo92sxu6MPPPNjUvm958duiYGpQYp3SpMPknFetkS` — 1 pairs, $549,698,703 liq, $4 vol24, first 2025-01-23T10:59:46Z

**WIF** (T3)  
- `CRDq6HBpATNRdrbKgnw9HFYgLb2DEZwyF5mpqndPpump` — 1 pairs, $0 liq, $81,433 vol24, first 2026-08-27T23:10:26Z
- `62msrxoaR2rXtbPttRU82e5Z7on7UxPuPBZWx9qtY59W` — 1 pairs, $0 liq, $70,987 vol24, first 2026-08-28T03:19:33Z
- `87gLyDd97qqY867nphaEDz1vd9vPEcdTH4yiJYcvpump` — 1 pairs, $0 liq, $1,310 vol24, first 2026-08-28T04:07:15Z

**ZEREBRO** (T3)  
- `8x5VqbHA8D7NkD52uNuS5nnt3PwA8pLD34ymskeSo2Wn` — 20 pairs, $3,474,100 liq, $416,627 vol24, first 2024-10-28T19:08:27Z ← chosen
- `NwnsAcusMUpDtY9zajccYr3JGy3YzzzKpYL43yoGHhb` — 1 pairs, $282,046,843 liq, $4 vol24, first 2025-01-12T20:50:44Z
- `GsSvHukUhitWZXsnN3D5jcuCpbQXrmRy18qCeoLFovur` — 1 pairs, $13,897,114 liq, $3 vol24, first 2025-06-22T13:27:17Z
