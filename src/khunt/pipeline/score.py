"""Wallet scoring with base-rate correction and cluster dedup.

Two exclusions do most of the work, and both are refusals to guess:

  * `base_rate_denom is None` -> not ranked. An unenriched wallet is unknown,
    not average. Ranking it optimistically is what turns this into a
    spray-and-pray detector.
  * `is_infrastructure` -> not ranked, at all.

`components` retains every raw value and every z-score. A score you cannot
decompose is a score you cannot debug.
"""

from __future__ import annotations

from datetime import datetime

from ..config import Settings
from ..lib.stats import ewma_weight, iqr, median, norm, norm_log, safe_div, shrink, sigmoid, winsor, zscore
from ..lib.timeutil import to_utc, utcnow
from ..models import EventRecord, EventStatus, WalletClass, WalletContext, WalletEvent, WalletScore

COMPONENT_KEYS = (
    "precision",
    "earliness_pump",
    "earliness_mention",
    "roi",
    "consistency",
    "capture",
    "size",
    "support",
    "recency",
)


def _components(
    wallet_events: list[WalletEvent],
    ctx: WalletContext,
    events: dict[str, EventRecord],
    cfg: dict,
    now: datetime,
) -> dict[str, float]:
    lead_cap = float(cfg.get("lead_cap_s", 3600))
    hits = sum(
        1 for we in wallet_events if we.event_id in events and events[we.event_id].status is EventStatus.CONFIRMED
    )
    precision = shrink(
        hits,
        float(ctx.distinct_tokens_bought or 0),
        float(cfg.get("alpha", 20.0)),
        float(cfg.get("prior", 0.02)),
    )

    leads_pump = [we.lead_vs_pump_s for we in wallet_events if we.lead_vs_pump_s is not None]
    leads_mention = [we.lead_vs_mention_s for we in wallet_events if we.lead_vs_mention_s is not None]
    rois = [we.realized_roi for we in wallet_events if we.realized_roi is not None]
    captures = [we.capture_ratio for we in wallet_events if we.capture_ratio is not None]

    return {
        "precision": precision,
        "earliness_pump": norm(median(leads_pump), lead_cap),
        "earliness_mention": norm(median(leads_mention), lead_cap),
        "roi": winsor(median(rois), -1.0, 10.0),
        "consistency": 1.0 - norm(iqr(rois), 5.0),
        "capture": median(captures),
        "size": norm_log(median([we.buy_usd for we in wallet_events]), float(cfg.get("size_cap_usd", 10000.0))),
        "support": min(1.0, safe_div(len(wallet_events), float(cfg.get("support_saturation", 10)))),
        "recency": ewma_weight(
            [to_utc(we.first_buy_ts) for we in wallet_events], now, float(cfg.get("halflife_days", 45))
        ),
    }


def score_wallets(
    run_id: str,
    wallet_events: list[WalletEvent],
    contexts: dict[str, WalletContext],
    events: dict[str, EventRecord],
    settings: Settings,
    *,
    classifications: dict[str, WalletClass] | None = None,
    now: datetime | None = None,
) -> tuple[list[WalletScore], dict[str, str]]:
    """Return (ranked scores, address -> exclusion reason)."""
    cfg = settings.score
    weights = cfg.get("weights", {})
    reference = to_utc(now) if now else utcnow()
    min_events = int(cfg.get("min_events", 3))

    by_wallet: dict[str, list[WalletEvent]] = {}
    for we in wallet_events:
        by_wallet.setdefault(we.wallet, []).append(we)

    excluded: dict[str, str] = {}
    eligible: dict[str, list[WalletEvent]] = {}
    for wallet, evs in sorted(by_wallet.items()):
        ctx = contexts.get(wallet) or WalletContext(address=wallet)
        confirmed = [we for we in evs if we.event_id in events and events[we.event_id].status is EventStatus.CONFIRMED]
        if ctx.is_infrastructure:
            excluded[wallet] = "infrastructure"
        elif len(confirmed) < min_events:
            excluded[wallet] = f"only {len(confirmed)} confirmed events (need {min_events})"
        elif not ctx.enriched:
            excluded[wallet] = "base rate not enriched (unranked, not assumed average)"
        else:
            eligible[wallet] = confirmed

    if not eligible:
        return [], excluded

    raw = {w: _components(evs, contexts[w], events, cfg, reference) for w, evs in eligible.items()}
    population = {k: [raw[w][k] for w in raw] for k in COMPONENT_KEYS}

    records: list[WalletScore] = []
    for wallet, evs in eligible.items():
        ctx = contexts[wallet]
        comps = raw[wallet]
        z = {k: zscore(comps[k], population[k]) for k in COMPONENT_KEYS}
        total = sum(float(weights.get(k, 0.0)) * z[k] for k in COMPONENT_KEYS)

        rois = [we.realized_roi for we in evs if we.realized_roi is not None]
        hits = len(evs)
        records.append(
            WalletScore(
                run_id=run_id,
                wallet=wallet,
                cluster_id=ctx.cluster_id or wallet,
                cluster_size=ctx.cluster_size,
                n_events=hits,
                base_rate_denom=ctx.distinct_tokens_bought,
                precision_raw=safe_div(hits, float(ctx.distinct_tokens_bought or 0)),
                precision_shrunk=comps["precision"],
                median_lead_pump_s=int(median([we.lead_vs_pump_s for we in evs if we.lead_vs_pump_s is not None])),
                median_lead_mention_s=(
                    int(median([we.lead_vs_mention_s for we in evs if we.lead_vs_mention_s is not None]))
                    if any(we.lead_vs_mention_s is not None for we in evs)
                    else None
                ),
                median_roi=median(rois) if rois else None,
                roi_iqr=iqr(rois) if rois else None,
                capture_ratio=comps["capture"],
                wallet_class=(classifications or {}).get(wallet, WalletClass.ALPHA_CANDIDATE),
                components={"raw": {k: round(comps[k], 6) for k in COMPONENT_KEYS},
                            "z": {k: round(z[k], 6) for k in COMPONENT_KEYS},
                            "weighted_sum": round(total, 6)},
                score=sigmoid(total),
                event_ids=sorted(we.event_id for we in evs),
            )
        )

    return apply_cluster_dedup(records), excluded


def apply_cluster_dedup(records: list[WalletScore]) -> list[WalletScore]:
    """Collapse each cluster to its best member, carrying cluster_size forward.

    Without this, one operator's 50 wallets fill the whole top-50 and the report
    looks like 50 independent confirmations of the same thing.
    """
    best: dict[str, WalletScore] = {}
    for record in sorted(records, key=lambda r: (-r.score, r.wallet)):
        key = record.cluster_id or record.wallet
        if key not in best:
            best[key] = record

    ranked = sorted(best.values(), key=lambda r: (-r.score, r.wallet))
    for position, record in enumerate(ranked, start=1):
        record.rank = position
    return ranked
