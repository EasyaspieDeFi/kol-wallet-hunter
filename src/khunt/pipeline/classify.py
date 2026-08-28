"""Wallet classification.

Three non-alpha classes, deliberately kept distinct because they demand opposite
responses:

  sniper_bot      - fast, mechanical, reproducible only with equal infrastructure
  likely_insider  - highest scoring and the *worst* copy target: their edge is
                    access you cannot reproduce, and they exit into followers
  infrastructure  - not a trader at all; excluded outright

Merging insiders into "top wallets" is the single most dangerous thing this
system could do, which is why the class is computed before the score is shown.
"""

from __future__ import annotations

from ..config import Settings
from ..lib.stats import cv, median, safe_div
from ..lib.timeutil import to_utc
from ..models import Classification, EventRecord, WalletClass, WalletContext, WalletEvent


def classify_wallet(
    ctx: WalletContext,
    wallet_events: list[WalletEvent],
    events: dict[str, EventRecord],
    settings: Settings,
) -> Classification:
    cfg = settings.classify
    flags: dict[str, bool] = {}
    reasons: list[str] = []

    leads_pump = [we.lead_vs_pump_s for we in wallet_events if we.lead_vs_pump_s is not None]
    leads_mention = [we.lead_vs_mention_s for we in wallet_events if we.lead_vs_mention_s is not None]
    sizes = [we.buy_usd for we in wallet_events]

    # --- sniper / bot markers ------------------------------------------------
    slot_deltas = [
        we.first_buy_slot - (events[we.event_id].detect_meta or {}).get("pair_created_slot", 0)
        for we in wallet_events
        if we.first_buy_slot is not None
        and we.event_id in events
        and (events[we.event_id].detect_meta or {}).get("pair_created_slot")
    ]
    flags["block_sniper"] = any(0 <= d <= int(cfg.get("block_sniper_slots", 2)) for d in slot_deltas)

    seconds_after_pool = [
        (to_utc(we.first_buy_ts) - to_utc(events[we.event_id].detect_meta["pair_created_at"])).total_seconds()
        for we in wallet_events
        if we.event_id in events and (events[we.event_id].detect_meta or {}).get("pair_created_at")
    ]
    flags["subsecond"] = bool(seconds_after_pool) and median(seconds_after_pool) < float(cfg.get("subsecond_s", 1.0))

    flags["uniform_sizes"] = len(sizes) >= 3 and cv(sizes) < float(cfg.get("uniform_size_cv", 0.05))
    flags["high_frequency"] = ctx.tokens_per_day > float(cfg.get("high_freq_tokens_per_day", 50.0))

    age_ok = ctx.first_seen_ts is not None and wallet_events
    if age_ok:
        earliest_event = min(to_utc(we.first_buy_ts) for we in wallet_events)
        age_h = (earliest_event - to_utc(ctx.first_seen_ts)).total_seconds() / 3600.0
        flags["fresh_wallet"] = age_h < float(cfg.get("fresh_wallet_hours", 24))
    else:
        flags["fresh_wallet"] = False

    flags["bundle"] = any("jito_bundle" in (we.flags or []) for we in wallet_events)

    # --- insider markers -----------------------------------------------------
    deployers = {
        (events[we.event_id].detect_meta or {}).get("creator")
        for we in wallet_events
        if we.event_id in events
    } - {None}
    flags["deployer_funded"] = bool(ctx.first_funder and ctx.first_funder in deployers)

    flags["pre_public"] = bool(leads_mention) and all(
        lead > 0 for lead in leads_mention
    ) and all(
        float((events[we.event_id].detect_meta or {}).get("pre_volume_usd", 0.0))
        < float(cfg.get("pre_public_vol_usd", 5000.0))
        for we in wallet_events
        if we.event_id in events
    )

    hits = sum(1 for we in wallet_events if we.event_id in events and events[we.event_id].status.value == "confirmed")
    raw_precision = safe_div(hits, ctx.distinct_tokens_bought or 0)
    flags["narrow_perfect"] = (
        ctx.distinct_tokens_bought is not None
        and ctx.distinct_tokens_bought < int(cfg.get("narrow_token_count", 15))
        and raw_precision > float(cfg.get("narrow_precision", 0.80))
    )
    flags["cluster_sibling"] = ctx.cluster_size > int(cfg.get("cluster_min_size", 3))

    # --- decision ------------------------------------------------------------
    if ctx.is_infrastructure:
        reasons.append(f"known/heuristic infrastructure: {ctx.label or 'unlabelled'}")
        return Classification(wallet_class=WalletClass.INFRASTRUCTURE, flags=flags, reasons=tuple(reasons))

    if flags["block_sniper"] or flags["subsecond"] or (flags["uniform_sizes"] and flags["high_frequency"]):
        if flags["block_sniper"]:
            reasons.append("bought within the pool-creation block window")
        if flags["subsecond"]:
            reasons.append("median entry under 1s after pool creation")
        if flags["uniform_sizes"] and flags["high_frequency"]:
            reasons.append(f"identical sizes (cv={cv(sizes):.3f}) at {ctx.tokens_per_day:.1f} tokens/day")
        return Classification(wallet_class=WalletClass.SNIPER_BOT, flags=flags, reasons=tuple(reasons))

    if flags["deployer_funded"] or (flags["pre_public"] and flags["narrow_perfect"]):
        if flags["deployer_funded"]:
            reasons.append("first funded by a token deployer")
        if flags["pre_public"] and flags["narrow_perfect"]:
            reasons.append(
                f"always bought pre-mention into thin volume; {ctx.distinct_tokens_bought} tokens, "
                f"precision {raw_precision:.2f}"
            )
        reasons.append("NOT a copy target: edge is access, and they exit into followers")
        return Classification(wallet_class=WalletClass.LIKELY_INSIDER, flags=flags, reasons=tuple(reasons))

    if leads_pump:
        reasons.append(f"median lead vs pump {median(leads_pump):.0f}s over {len(wallet_events)} events")
    if ctx.distinct_tokens_bought is not None:
        reasons.append(f"base rate {hits}/{ctx.distinct_tokens_bought} tokens bought in window")
    return Classification(wallet_class=WalletClass.ALPHA_CANDIDATE, flags=flags, reasons=tuple(reasons))
