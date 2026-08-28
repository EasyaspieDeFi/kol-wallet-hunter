"""Safety gates. These assert against the resolved environment, not intentions.

If any of these fail, the build has acquired a capability it must not have.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "khunt"

# Anything that can produce or hold a signature.
SIGNING_MODULES = [
    "solders", "solders.keypair", "anchorpy", "solana.keypair", "solana.rpc",
    "nacl.signing", "ed25519", "bip_utils", "mnemonic", "eth_account", "web3",
]

FORBIDDEN_VERBS = ["buy", "sell", "trade", "execute", "follow", "auto-buy", "autobuy", "copy-trade"]

# Write-side RPC and any outbound delivery primitive.
FORBIDDEN_CALLS = [
    "sendTransaction", "signTransaction", "signAllTransactions", "requestAirdrop",
    "partialSign", "Keypair(", "from_seed", "from_bytes(secret",
]


def _sources() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_no_signing_library_is_importable():
    """No signing capability exists in the resolved environment, transitively."""
    present = [m for m in SIGNING_MODULES if importlib.util.find_spec(m.split(".")[0]) is not None]
    assert present == [], f"signing-capable packages resolvable in this env: {present}"


def test_pyproject_declares_no_signing_dependency():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf8")
    deps_block = text.split("dependencies = [", 1)[1].split("]", 1)[0].lower()
    for module in ("solders", "anchorpy", "solana", "nacl", "bip_utils", "mnemonic", "web3"):
        assert module not in deps_block, f"{module} declared as a dependency"


def test_no_source_imports_a_signing_module():
    offenders = []
    for path in _sources():
        text = path.read_text(encoding="utf8")
        for module in SIGNING_MODULES:
            root = module.split(".")[0]
            if re.search(rf"^\s*(import|from)\s+{re.escape(root)}\b", text, re.MULTILINE):
                offenders.append(f"{path.name}: {root}")
    assert offenders == [], f"signing imports found: {offenders}"


def test_no_trading_verb_is_registered_as_a_cli_command():
    """The CLI must not expose anything that looks like execution."""
    from khunt.cli import app

    registered = {c.name or (c.callback.__name__ if c.callback else "") for c in app.registered_commands}
    for group in app.registered_groups:
        registered |= {c.name or "" for c in (group.typer_instance.registered_commands if group.typer_instance else [])}
    registered = {n.lower() for n in registered if n}

    collisions = registered & set(FORBIDDEN_VERBS)
    assert collisions == set(), f"forbidden CLI verbs registered: {collisions}"


def test_no_write_side_rpc_or_signing_call_in_source():
    offenders = []
    for path in _sources():
        text = path.read_text(encoding="utf8")
        for needle in FORBIDDEN_CALLS:
            if needle in text:
                offenders.append(f"{path.name}: {needle}")
    assert offenders == [], f"execution-capable calls found: {offenders}"


def test_helius_rpc_allowlist_is_read_only():
    from khunt.providers.helius import ALLOWED_RPC_METHODS

    assert all(m.startswith("get") for m in ALLOWED_RPC_METHODS), ALLOWED_RPC_METHODS


def test_helius_rejects_a_non_allowlisted_rpc_method(settings):
    from khunt.cache import ApiCache
    from khunt.db import open_db
    from khunt.models import CacheMode
    from khunt.providers.base import HttpTransport
    from khunt.providers.helius import HeliusProvider

    conn = open_db(":memory:")
    provider = HeliusProvider(settings, HttpTransport(ApiCache(conn, CacheMode.REPLAY)))
    with pytest.raises(ValueError, match="read-only allowlist"):
        provider._rpc("sendTransaction", [])


def test_config_never_reads_a_private_key(tmp_path):
    """The repo's shared .secrets/ holds PHANTOM_PRIVATE_KEY_HEX. Prove we skip it."""
    from khunt.config import ALLOWED_SECRET_ENV, is_forbidden_env_name, load_secrets

    secrets_dir = tmp_path / ".secrets"
    secrets_dir.mkdir()
    (secrets_dir / "mixed.env").write_text(
        "ALLIUM_API_KEY=allowed-value\n"
        "PHANTOM_PRIVATE_KEY_HEX=deadbeef\n"
        "SOLANA_KEYPAIR=should-never-load\n"
        "WALLET_SECRET_KEY=nope\n",
        encoding="utf8",
    )
    loaded = load_secrets([secrets_dir])

    assert "ALLIUM_API_KEY" in loaded
    assert set(loaded) <= set(ALLOWED_SECRET_ENV)
    for banned in ("PHANTOM_PRIVATE_KEY_HEX", "SOLANA_KEYPAIR", "WALLET_SECRET_KEY"):
        assert banned not in loaded
        assert is_forbidden_env_name(banned)


def test_doctor_output_contains_no_secret_values(tmp_path, monkeypatch):
    """Key presence may be reported. Key material may not."""
    from typer.testing import CliRunner

    from khunt.cli import app

    monkeypatch.setenv("ALLIUM_API_KEY", "sk-super-secret-value-123")
    result = CliRunner().invoke(app, ["--db", str(tmp_path / "d.sqlite"), "--json", "doctor"])

    assert result.exit_code == 0, result.output
    assert "sk-super-secret-value-123" not in result.output
    assert "ALLIUM_API_KEY" in result.output


def test_watch_command_has_no_outbound_delivery_path():
    """Phase 5 writes evidence. It must have no send/post capability at all."""
    text = (SRC / "pipeline" / "watch.py").read_text(encoding="utf8")
    for needle in ("requests.post", "httpx.post", "telegram", "sendMessage", "webhook", "smtp"):
        assert needle not in text.lower().replace("no telegram", ""), f"{needle} present in watch.py"
