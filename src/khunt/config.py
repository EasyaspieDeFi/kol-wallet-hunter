"""Configuration and credential loading.

Two hard rules, both enforced in code below:

1. Only env vars on `ALLOWED_SECRET_ENV` are ever read. The repo's shared
   `.secrets/` directory contains unrelated credentials — including
   `PHANTOM_PRIVATE_KEY_HEX` — and this package must be structurally incapable
   of loading a signing key even by accident. An allowlist does that; a denylist
   would not.
2. Secret *values* never leave this module. `doctor` and every log line report
   presence only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"
KNOWN_ADDRESSES_PATH = PROJECT_ROOT / "config" / "known_addresses.yaml"
KOLS_PATH = PROJECT_ROOT / "config" / "kols.yaml"

# The complete set of credentials this package may read. Nothing else. Ever.
ALLOWED_SECRET_ENV: tuple[str, ...] = (
    "ALLIUM_API_KEY",
    "BITQUERY_API_KEY",
    "BIRDEYE_API_KEY",
    "HELIUS_API_KEY",
    "SOLANATRACKER_API_KEY",
    "DUNE_API_KEY",
)

# Anything matching these is a signing credential. Reading one is a bug; this
# pattern exists so tests/safety can assert we never do.
FORBIDDEN_SECRET_PATTERNS = (
    re.compile(r"PRIVATE_KEY", re.IGNORECASE),
    re.compile(r"SECRET_KEY", re.IGNORECASE),
    re.compile(r"MNEMONIC", re.IGNORECASE),
    re.compile(r"SEED_PHRASE", re.IGNORECASE),
    re.compile(r"KEYPAIR", re.IGNORECASE),
)

PROVIDER_ENV: dict[str, str | None] = {
    "dexscreener": None,  # keyless
    "birdeye": "BIRDEYE_API_KEY",
    "bitquery": "BITQUERY_API_KEY",
    "solanatracker": "SOLANATRACKER_API_KEY",
    "helius": "HELIUS_API_KEY",
    "allium": "ALLIUM_API_KEY",
    "dune": "DUNE_API_KEY",
}

USER_AGENT = "khunt/0.1 (+research; read-only)"


def is_forbidden_env_name(name: str) -> bool:
    return any(p.search(name) for p in FORBIDDEN_SECRET_PATTERNS)


def _parse_env_file(path: Path) -> dict[str, str]:
    """Minimal KEY=VALUE parser. Only allowlisted keys are retained."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key not in ALLOWED_SECRET_ENV:
            continue  # allowlist: unrelated secrets are dropped, not stored
        value = value.strip().strip("'\"")
        if value:
            out[key] = value
    return out


def load_secrets(search_dirs: list[Path] | None = None) -> dict[str, str]:
    """Collect allowlisted credentials from the process env and `.secrets/*.env`.

    Process env wins over files. Returns real values — callers must never print
    them; use `secret_presence()` for anything user-facing.
    """
    found: dict[str, str] = {}
    dirs = search_dirs if search_dirs is not None else [PROJECT_ROOT / ".secrets", PROJECT_ROOT.parent / ".secrets"]
    for directory in dirs:
        if not directory.is_dir():
            continue
        for env_file in sorted(directory.glob("*.env")):
            found.update(_parse_env_file(env_file))
    for name in ALLOWED_SECRET_ENV:
        value = os.environ.get(name)
        if value:
            found[name] = value.strip()
    return found


def secret_presence(secrets: dict[str, str] | None = None) -> dict[str, bool]:
    """Presence map only. This is the one thing `doctor` is allowed to show."""
    resolved = load_secrets() if secrets is None else secrets
    return {name: bool(resolved.get(name)) for name in ALLOWED_SECRET_ENV}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


@dataclass
class Settings:
    """Resolved configuration. `raw` is the merged YAML; sections are dict views."""

    raw: dict[str, Any]
    config_path: Path
    known_addresses: dict[str, str] = field(default_factory=dict)
    _secrets: dict[str, str] = field(default_factory=dict, repr=False)

    # -- section accessors -------------------------------------------------- #
    def section(self, name: str) -> dict[str, Any]:
        value = self.raw.get(name, {})
        if not isinstance(value, dict):
            raise ConfigError(f"config section {name!r} must be a mapping")
        return value

    @property
    def resolve(self) -> dict[str, Any]:
        return self.section("resolve")

    @property
    def candles(self) -> dict[str, Any]:
        return self.section("candles")

    @property
    def detect(self) -> dict[str, Any]:
        return self.section("detect")

    @property
    def buyers(self) -> dict[str, Any]:
        return self.section("buyers")

    @property
    def score(self) -> dict[str, Any]:
        return self.section("score")

    @property
    def classify(self) -> dict[str, Any]:
        return self.section("classify")

    @property
    def simulate(self) -> dict[str, Any]:
        return self.section("simulate")

    @property
    def cluster(self) -> dict[str, Any]:
        return self.section("cluster")

    @property
    def providers(self) -> dict[str, list[str]]:
        return self.section("providers")

    @property
    def limits(self) -> dict[str, Any]:
        return self.section("limits")

    # -- credentials -------------------------------------------------------- #
    def api_key(self, provider: str) -> str | None:
        env_name = PROVIDER_ENV.get(provider, "__unknown__")
        if env_name is None:
            return None  # keyless provider
        if env_name not in ALLOWED_SECRET_ENV:
            raise ConfigError(f"provider {provider!r} requests non-allowlisted env {env_name!r}")
        return self._secrets.get(env_name)

    def has_key(self, provider: str) -> bool:
        env_name = PROVIDER_ENV.get(provider, "__unknown__")
        if env_name is None:
            return True  # keyless providers are always "available"
        return bool(self._secrets.get(env_name))

    def presence(self) -> dict[str, bool]:
        return secret_presence(self._secrets)

    # -- provenance --------------------------------------------------------- #
    def config_hash(self) -> str:
        """Stable hash of the tunables. Recorded on every run for reproducibility."""
        payload = json.dumps(self.raw, sort_keys=True, default=str).encode()
        return hashlib.sha256(payload).hexdigest()[:16]

    def is_infrastructure(self, address: str) -> bool:
        return address in self.known_addresses

    def label_for(self, address: str) -> str | None:
        return self.known_addresses.get(address)


def load_known_addresses(path: Path | None = None) -> dict[str, str]:
    """Flatten known_addresses.yaml into address -> label."""
    target = path or KNOWN_ADDRESSES_PATH
    if not target.exists():
        return {}
    data = yaml.safe_load(target.read_text(encoding="utf8")) or {}
    flat: dict[str, str] = {}
    for key, group in data.items():
        if key == "version" or not isinstance(group, dict):
            continue
        for address, label in group.items():
            flat[str(address)] = f"{key}:{label}"
    return flat


def load_settings(
    config_path: Path | None = None,
    *,
    overrides: dict[str, Any] | None = None,
    load_credentials: bool = True,
) -> Settings:
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise ConfigError(f"config not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"config root must be a mapping: {path}")
    if overrides:
        raw = _deep_merge(raw, overrides)
    return Settings(
        raw=raw,
        config_path=path,
        known_addresses=load_known_addresses(),
        _secrets=load_secrets() if load_credentials else {},
    )
