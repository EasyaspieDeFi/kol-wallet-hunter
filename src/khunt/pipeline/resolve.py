"""Token / pair resolution via a confidence ladder.

Ambiguity is the silent killer: one wrong `$MOON` poisons every downstream score,
and nothing in the report would look wrong. So resolution never auto-accepts
below a configured floor — a low-confidence match is returned as `ambiguous`
with its alternatives, for a human to confirm.

The live DexScreener probe on 2026-08-26 made the risk concrete: searching "WIF"
returns two impostor "dogwifhat" tokens *ahead* of the canonical mint. Taking
rank 0 would have been wrong on the very first query.
"""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlparse

from ..config import Settings
from ..lib.solana import find_pubkeys, is_valid_pubkey
from ..lib.stats import norm_log
from ..lib.timeutil import to_utc
from ..models import PairInfo, Resolution, TokenCandidate
from ..providers.base import PairSource, TokenResolver
from ..providers.registry import Registry

CASHTAG_RE = re.compile(r"\$([A-Za-z][A-Za-z0-9_]{1,15})")
URL_RE = re.compile(r"https?://[^\s\)\]]+")

# host -> path segment index that carries the mint (negative = from the end)
MINT_URL_HOSTS = {
    "dexscreener.com": -1,
    "birdeye.so": -1,
    "pump.fun": -1,
    "solscan.io": -1,
    "jup.ag": -1,
    "photon-sol.tinyastro.io": -1,
    "gmgn.ai": -1,
}


def extract_cashtag(text: str) -> str | None:
    m = CASHTAG_RE.search(text or "")
    return m.group(1).upper() if m else None


def parse_mint_from_url(url: str) -> str | None:
    """Pull a mint out of a known explorer/DEX URL. Validates before returning."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.netloc or "").lower().removeprefix("www.")
    if not any(host == h or host.endswith(f".{h}") for h in MINT_URL_HOSTS):
        return None
    segments = [s for s in (parsed.path or "").split("/") if s]
    for segment in reversed(segments):
        candidate = segment.split("?")[0]
        if is_valid_pubkey(candidate):
            return candidate
    for values in (parsed.query or "").split("&"):
        _, _, value = values.partition("=")
        if is_valid_pubkey(value):
            return value
    return None


def recency_bonus(created_at: datetime | None, at_ts: datetime) -> float:
    """Newer pairs score higher: a KOL pump is almost never a two-year-old pool."""
    if created_at is None:
        return 0.0
    age_days = max(0.0, (to_utc(at_ts) - to_utc(created_at)).total_seconds() / 86400.0)
    return max(0.0, min(1.0, 1.0 / (1.0 + age_days / 30.0)))


def resolve_mint(
    registry: Registry,
    settings: Settings,
    *,
    text: str | None = None,
    symbol: str | None = None,
    at_ts: datetime | None = None,
) -> Resolution:
    cfg = settings.resolve
    weights = cfg.get("weights", {})
    floor = float(cfg.get("min_confidence", 0.75))
    blob = " ".join(x for x in (text, symbol) if x)

    # Tier 1 - an explicit mint in the text. Nothing beats this.
    for candidate in find_pubkeys(blob):
        return Resolution(mint=candidate, confidence=1.0, method="explicit_mint")

    # Tier 2 - an explorer/DEX URL carrying the mint.
    for url in URL_RE.findall(blob):
        mint = parse_mint_from_url(url)
        if mint:
            host = (urlparse(url).netloc or "").lower()
            return Resolution(mint=mint, confidence=0.95, method=f"url:{host}")

    # Tier 3 - ticker search, scored against the mention time.
    ticker = extract_cashtag(blob) or (symbol or "").lstrip("$").upper() or None
    if not ticker:
        return Resolution(mint=None, confidence=0.0, method="no_signal")

    resolver = registry.typed("token_resolver", TokenResolver, required=False)
    if resolver is None:
        return Resolution(mint=None, confidence=0.0, method="no_resolver", note="token_resolver unavailable")

    anchor = to_utc(at_ts) if at_ts else None
    candidates = resolver.search(ticker)

    scored: list[tuple[float, TokenCandidate]] = []
    for cand in candidates:
        if (cand.symbol or "").upper().lstrip("$") != ticker:
            continue
        # A pair that did not exist yet cannot be the one that was mentioned.
        if anchor and cand.pair_created_at and to_utc(cand.pair_created_at) > anchor:
            continue
        s = (
            float(weights.get("liquidity", 0.45)) * norm_log(cand.liquidity_usd)
            + float(weights.get("volume", 0.35)) * norm_log(cand.volume_24h_usd)
            + float(weights.get("recency", 0.20)) * (recency_bonus(cand.pair_created_at, anchor) if anchor else 0.0)
        )
        scored.append((s, cand))

    if not scored:
        return Resolution(mint=None, confidence=0.0, method="no_candidates", note=f"ticker={ticker}")

    # Deterministic ordering: score desc, then mint asc so ties never flip runs.
    scored.sort(key=lambda pair: (-pair[0], pair[1].mint))
    top_score, top = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0.0

    # Confidence is about *separation*, not absolute score: one strong candidate
    # among five near-identical impostors is exactly the case to hold back.
    margin = (top_score - second_score) / max(top_score, 1e-9)
    confidence = min(0.90, 0.5 + 0.5 * margin)
    alternatives = tuple(c for _, c in scored[: int(cfg.get("max_alternatives", 5))])

    if confidence < floor:
        return Resolution(
            mint=top.mint,
            confidence=confidence,
            method="ambiguous",
            alternatives=alternatives,
            note=f"below floor {floor}; {len(scored)} candidates for ${ticker}",
        )
    return Resolution(mint=top.mint, confidence=confidence, method="ticker_search", alternatives=alternatives)


def pairs_for_mint(registry: Registry, mint: str, *, min_liquidity_usd: float = 0.0) -> list[PairInfo]:
    """Every meaningful pair for the mint. Buyers must be aggregated across all."""
    source = registry.typed("pair_source", PairSource, required=False)
    if source is None:
        return []
    pairs = [p for p in source.pairs_for_mint(mint) if p.liquidity_usd >= min_liquidity_usd]
    return sorted(pairs, key=lambda p: (-p.liquidity_usd, p.id))


def reference_pair(pairs: list[PairInfo], quote_preference: list[str] | None = None) -> PairInfo | None:
    """Pricing reference = deepest liquidity, tie-broken by quote preference."""
    if not pairs:
        return None
    from ..lib.solana import quote_symbol

    preference = [q.upper() for q in (quote_preference or ["SOL", "USDC"])]

    def rank(p: PairInfo) -> tuple:
        symbol = (quote_symbol(p.quote_mint) or "").upper()
        position = preference.index(symbol) if symbol in preference else len(preference)
        return (-p.liquidity_usd, position, p.id)

    return sorted(pairs, key=rank)[0]
