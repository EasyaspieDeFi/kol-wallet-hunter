"""Solana address helpers. Validation only — no keypairs, no signing, ever.

Base58 decode is implemented inline (~20 lines) rather than pulling a dependency,
because every candidate library in this space ships keypair/signing code in the
same package. Keeping the dependency tree free of signing capability is a
structural safety property of this project, not a style preference.
See tests/safety/test_no_trading.py.
"""

from __future__ import annotations

import re

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_INDEX = {c: i for i, c in enumerate(B58_ALPHABET)}

# A Solana pubkey is 32 bytes -> 32..44 base58 chars.
BASE58_PUBKEY_RE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")

WRAPPED_SOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"

QUOTE_MINTS = {WRAPPED_SOL: "SOL", USDC: "USDC", USDT: "USDT"}


def b58decode(text: str) -> bytes:
    """Decode base58. Raises ValueError on any non-alphabet character."""
    num = 0
    for ch in text:
        digit = _B58_INDEX.get(ch)
        if digit is None:
            raise ValueError(f"invalid base58 character {ch!r}")
        num = num * 58 + digit
    body = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    pad = len(text) - len(text.lstrip("1"))
    return b"\x00" * pad + body


def b58encode(data: bytes) -> str:
    """Encode bytes as base58. Used to mint deterministic test addresses."""
    num = int.from_bytes(data, "big")
    out = ""
    while num:
        num, rem = divmod(num, 58)
        out = B58_ALPHABET[rem] + out
    pad = len(data) - len(data.lstrip(b"\x00"))
    return "1" * pad + (out or "1")


def is_valid_pubkey(text: str) -> bool:
    """True iff `text` decodes to exactly 32 bytes of base58."""
    if not text or not (32 <= len(text) <= 44):
        return False
    try:
        return len(b58decode(text)) == 32
    except ValueError:
        return False


def find_pubkeys(text: str) -> list[str]:
    """Every substring that validates as a 32-byte pubkey, in order, deduplicated."""
    seen: dict[str, None] = {}
    for candidate in BASE58_PUBKEY_RE.findall(text or ""):
        if is_valid_pubkey(candidate):
            seen.setdefault(candidate, None)
    return list(seen)


def is_pump_fun_mint(mint: str) -> bool:
    """pump.fun mints are vanity-suffixed 'pump'. Heuristic, not authoritative."""
    return bool(mint) and mint.endswith("pump")


def quote_symbol(mint: str | None) -> str | None:
    return QUOTE_MINTS.get(mint or "")


def shorten(address: str, keep: int = 4) -> str:
    if not address or len(address) <= keep * 2 + 1:
        return address
    return f"{address[:keep]}…{address[-keep:]}"
