# Heavy data / 300GB dataset plan

The 300GB comment describes the **own-the-dataset** route: keep a large Solana DEX trade corpus locally or in a warehouse, then query it directly instead of paying provider APIs per event.

This project intentionally does **not** download or ingest that dataset yet.

## Current verdict for this Mac

Use `khunt warehouse plan --dataset-gb 300 --path /home/example-user/dev` to measure the current disk.

The command is planning-only: it reads disk free space and prints recommendations. It downloads nothing, creates no warehouse, opens no network connection, and reads no credentials.

A 300GB raw archive usually needs more than 300GB during real work:

- raw archive: ~300GB
- converted/partitioned working set: ~450GB estimate (`300 x 1.5`)
- safety headroom: ~25GB minimum
- practical required space: ~475GB before indexes or duplicate formats

If local free space is below that, do **not** download it to the internal disk.

## When to use the 300GB path

Do it only after the provider-backed study proves the signal is worth scaling:

1. Validate 20–100 real KOL-pump events.
2. Confirm the early-buyer source returns owner wallet, signature, timestamp, side, USD amount, and slot.
3. Measure API cost per event and cache hit rate.
4. Only then decide whether owning a dataset is cheaper/faster than provider calls.

## Recommended storage options

### S3/R2 Parquet + DuckDB — recommended default

Best when the dataset can be converted to partitioned Parquet.

- Store as Parquet, partitioned by date and ideally mint/hash bucket.
- Query only the event windows needed for a study.
- A 100-event study should read a few GB, not 300GB.
- Lowest operational overhead if scan volume is modest.

### External NVMe SSD

Best for local/offline repeated analysis.

- Buy 1–2TB so raw, converted, and scratch data fit.
- Simpler than running a server.
- Full scans may be limited by USB/enclosure heat and sustained write speed.

### VPS with attached block storage

Best if the dump is easier to download near its source or if the Mac should only pull aggregate results.

- Snapshot before experiments.
- Keep ingestion scripts reproducible; assume the box can be wiped.

### Postgres

Best for point lookups like “mint M between t0 and t1”.

- Use partitioned tables and indexes on `(mint, block_time)`.
- Expect storage to grow significantly after indexes.
- Not ideal for repeated whole-corpus scans.

### ClickHouse

Best for large aggregate scans across the full corpus.

- Fastest warehouse option.
- More operational overhead.
- Overkill until the signal is proven.

## Future ingestion contract

A future warehouse backend should expose the same read-only trade-source contract as the API providers:

- input: `mint`, `start_ts`, `end_ts`, optional pagination/limit
- output: owner wallet, transaction signature, timestamp, slot, side, token amount, USD amount, price
- deterministic ordering by timestamp/signature
- no signing, no transaction submission, no outbound delivery

Until that backend exists, `khunt warehouse status` and `khunt warehouse plan` report `not_configured` by design.
