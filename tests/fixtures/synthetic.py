"""Deterministic synthetic provider data.

Rather than hand-transcribing cache keys, the fixture builder drives the *real*
adapters with `HttpTransport._fetch` swapped for the responder below. The cache
is therefore keyed exactly as production would key it, and a change to any
adapter's request shape re-keys the fixtures automatically instead of silently
producing a replay miss.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from khunt.lib.solana import b58encode
from khunt.lib.timeutil import UTC, iso

T0 = datetime(2026, 7, 14, 12, 0, 0, tzinfo=UTC)
MENTION_TS = datetime(2026, 7, 14, 18, 32, 0, tzinfo=UTC)


def addr(seed: str) -> str:
    """Deterministic, structurally valid 32-byte pubkey from a label."""
    return b58encode(hashlib.sha256(seed.encode()).digest())


MINT = addr("mint:MOON")
PAIR = addr("pair:MOON/SOL")
CURVE = addr("pair:MOON/curve")
CREATOR = addr("creator:MOON")

# Three alpha wallets appear across every event; the noise wallets appear once.
ALPHA = [addr(f"alpha:{i}") for i in range(3)]
NOISE = [addr(f"noise:{i}") for i in range(6)]
ROUTER = "JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4"  # in known_addresses.yaml

EVENT_IDS = ["evt_001", "evt_002", "evt_003", "evt_004"]


def event_anchor(event_id: str) -> datetime:
    return MENTION_TS + timedelta(days=EVENT_IDS.index(event_id))


def event_mint(event_id: str) -> str:
    return addr(f"mint:{event_id}")


def pump_candles(anchor: datetime, *, peak_mult: float = 3.0) -> list[dict[str, Any]]:
    """Flat base, then a sustained 3x on heavy volume, then a partial fade.

    Shaped to clear every gate in detect.py: volume spike, >=2x multiple,
    sustained above 70% of peak for well over 3 minutes.
    """
    start = anchor - timedelta(hours=2)
    items: list[dict[str, Any]] = []
    price = 0.001
    for minute in range(300):
        ts = start + timedelta(minutes=minute)
        if minute < 130:  # quiet base
            close, volume = price, 300.0
        elif minute < 150:  # the pump
            progress = (minute - 129) / 21.0
            close = price * (1.0 + (peak_mult - 1.0) * progress)
            volume = 9000.0
        elif minute < 220:  # holds near the peak
            close = price * peak_mult * 0.92
            volume = 2500.0
        else:  # fade
            close = price * peak_mult * 0.55
            volume = 800.0
        items.append(
            {
                "unixTime": int(ts.timestamp()),
                "o": close, "h": close * 1.01, "l": close * 0.99, "c": close,
                "vUsd": volume, "nTrades": 12,
            }
        )
    return items


def buy_rows(event_id: str, anchor: datetime) -> list[dict[str, Any]]:
    """Buys before the anchor. Alpha wallets lead; noise trails; router is infra."""
    mint = event_mint(event_id)
    rows: list[dict[str, Any]] = []
    index = EVENT_IDS.index(event_id)

    for i, wallet in enumerate(ALPHA):
        ts = anchor - timedelta(minutes=45 - i * 5)
        rows.append(_trade(mint, wallet, ts, "buy", usd=1200.0 + 100 * i, slot=1000 + i))

    for i, wallet in enumerate(NOISE[: 3 + index]):
        ts = anchor - timedelta(minutes=8 - i)
        rows.append(_trade(mint, wallet, ts, "buy", usd=200.0 + 10 * i, slot=1100 + i))

    # Infrastructure: many small fills, must be filtered out of every result.
    for i in range(25):
        rows.append(
            _trade(mint, ROUTER, anchor - timedelta(minutes=30 - i % 20), "buy", usd=50.0, slot=1200 + i)
        )
    return rows


def sell_rows(event_id: str, anchor: datetime) -> list[dict[str, Any]]:
    mint = event_mint(event_id)
    rows = []
    for i, wallet in enumerate(ALPHA):
        # Alpha wallets sell into the sustained peak at ~2.7x their entry.
        rows.append(_trade(mint, wallet, anchor + timedelta(hours=2, minutes=i), "sell", usd=3100.0 + 100 * i, slot=2000 + i))
    for i, wallet in enumerate(NOISE[:3]):
        rows.append(_trade(mint, wallet, anchor + timedelta(hours=6), "sell", usd=150.0, slot=2100 + i))
    return rows


def _trade(mint: str, wallet: str, ts: datetime, side: str, *, usd: float, slot: int) -> dict[str, Any]:
    price = 0.001 if side == "buy" else 0.00276
    return {
        "Block": {"Time": iso(ts), "Slot": slot},
        "Transaction": {"Signature": addr(f"sig:{mint}:{wallet}:{side}:{slot}"), "Signer": wallet},
        "Trade": {
            "Side": {"Type": side},
            "Amount": usd / price,
            "AmountInUSD": usd,
            "PriceInUSD": price,
            "Dex": {"ProtocolName": "raydium", "ProgramAddress": ROUTER},
            "Account": {"Address": addr(f"ata:{wallet}:{mint}"), "Owner": wallet},
            "Market": {"MarketAddress": PAIR},
        },
    }


def wallet_transactions(address: str) -> dict[str, Any]:
    """Base-rate denominator. Alpha wallets are selective; noise buys everything."""
    breadth = 12 if address in ALPHA else 300
    items = []
    for i in range(breadth):
        items.append(
            {
                "block_timestamp": iso(T0 + timedelta(hours=i)),
                "activity_type": "swap",
                "token_out_address": addr(f"hist:{address}:{i}"),
            }
        )
    for event_id in EVENT_IDS:  # the study events themselves
        items.append(
            {
                "block_timestamp": iso(event_anchor(event_id)),
                "activity_type": "swap",
                "token_out_address": event_mint(event_id),
            }
        )
    return {"items": items}


def respond(provider: str, endpoint: str, params: dict | None, json_body: dict | None, url: str) -> Any:
    """Synthetic responder. Mirrors each provider's documented envelope exactly."""
    params = params or {}

    if provider == "dexscreener":
        mint = url.rstrip("/").split("/")[-1] if "token-pairs" in url else None
        if endpoint == "token-pairs":
            anchor = next((event_anchor(e) for e in EVENT_IDS if event_mint(e) == mint), MENTION_TS)
            return [
                {
                    "chainId": "solana", "dexId": "raydium", "pairAddress": PAIR,
                    "baseToken": {"address": mint, "name": "Moon", "symbol": "MOON"},
                    "quoteToken": {"address": "So11111111111111111111111111111111111111112", "symbol": "SOL"},
                    "priceUsd": "0.001",
                    "liquidity": {"usd": 250000.0},
                    "pairCreatedAt": int((anchor - timedelta(days=1)).timestamp() * 1000),
                    "volume": {"h24": 500000.0},
                }
            ]
        if endpoint == "search":
            return {"pairs": [
                {
                    "chainId": "solana", "dexId": "raydium", "pairAddress": PAIR,
                    "baseToken": {"address": MINT, "name": "Moon", "symbol": "MOON"},
                    "quoteToken": {"address": "So11111111111111111111111111111111111111112", "symbol": "SOL"},
                    "liquidity": {"usd": 250000.0},
                    "pairCreatedAt": int((MENTION_TS - timedelta(days=1)).timestamp() * 1000),
                    "volume": {"h24": 500000.0},
                },
                {
                    "chainId": "solana", "dexId": "orca", "pairAddress": addr("pair:impostor"),
                    "baseToken": {"address": addr("mint:impostor"), "name": "Moon", "symbol": "MOON"},
                    "quoteToken": {"address": "So11111111111111111111111111111111111111112", "symbol": "SOL"},
                    "liquidity": {"usd": 900.0},
                    "pairCreatedAt": int((MENTION_TS - timedelta(hours=2)).timestamp() * 1000),
                    "volume": {"h24": 400.0},
                },
            ]}

    if provider == "birdeye" and endpoint == "defi/ohlcv":
        mint = params.get("address")
        anchor = next((event_anchor(e) for e in EVENT_IDS if event_mint(e) == mint), MENTION_TS)
        return {"success": True, "data": {"items": pump_candles(anchor)}}

    if provider == "bitquery":
        variables = (json_body or {}).get("variables") or {}
        mint = variables.get("mint")
        event_id = next((e for e in EVENT_IDS if event_mint(e) == mint), None)
        if event_id is None:
            return {"data": {"Solana": {"DEXTradeByTokens": []}}}
        anchor = event_anchor(event_id)
        rows = buy_rows(event_id, anchor) + sell_rows(event_id, anchor)
        t_from = datetime.fromisoformat(variables["from"].replace("Z", "+00:00"))
        t_to = datetime.fromisoformat(variables["to"].replace("Z", "+00:00"))
        rows = [r for r in rows if t_from <= datetime.fromisoformat(r["Block"]["Time"].replace("Z", "+00:00")) <= t_to]
        return {"data": {"Solana": {"DEXTradeByTokens": rows}}}

    if provider == "allium":
        address = url.rstrip("/").split("/")[-2]
        if endpoint == "wallet/transfers":
            return {"items": []}
        return wallet_transactions(address)

    if provider == "helius":
        return []

    raise AssertionError(f"no synthetic response for {provider}/{endpoint} ({url})")
