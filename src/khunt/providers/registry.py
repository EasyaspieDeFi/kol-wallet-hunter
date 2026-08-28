"""Config-driven provider selection with failover.

`for_capability` walks the configured chain and returns the first provider whose
credential is present. It records *why* each provider was skipped so `doctor` and
`run.json` can explain a degraded run instead of silently producing thinner data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TypeVar

from ..cache import ApiCache
from ..config import PROVIDER_ENV, Settings
from ..errors import NoProviderAvailable, ProviderUnavailable
from ..models import CacheMode
from .allium import AlliumProvider
from .base import (
    CandleSource,
    FundingSource,
    HttpTransport,
    PairSource,
    Provider,
    TokenResolver,
    TradeSource,
    WalletHistorySource,
)
from .birdeye import BirdeyeProvider
from .bitquery import BitqueryProvider
from .dexscreener import DexScreenerProvider
from .helius import HeliusProvider
from .solanatracker import SolanaTrackerProvider

PROVIDER_CLASSES: dict[str, type[Provider]] = {
    "dexscreener": DexScreenerProvider,
    "birdeye": BirdeyeProvider,
    "bitquery": BitqueryProvider,
    "solanatracker": SolanaTrackerProvider,
    "helius": HeliusProvider,
    "allium": AlliumProvider,
}

CAPABILITY_ABC: dict[str, type[Provider]] = {
    "token_resolver": TokenResolver,
    "pair_source": PairSource,
    "candle_source": CandleSource,
    "trade_source": TradeSource,
    "wallet_history": WalletHistorySource,
    "funding_source": FundingSource,
}

#: Without these a live run cannot produce a single ranked wallet. Missing one
#: aborts before the first network call rather than after a paid one.
REQUIRED_LIVE_CAPABILITIES: tuple[str, ...] = ("pair_source", "candle_source", "trade_source")

#: Missing these degrades a live run instead of emptying it: wallets with no
#: base-rate denominator are excluded from ranking, never scored optimistically.
RECOMMENDED_LIVE_CAPABILITIES: tuple[str, ...] = ("token_resolver", "wallet_history", "funding_source")

T = TypeVar("T", bound=Provider)


@dataclass(frozen=True)
class CapabilityReadiness:
    """Would this capability work with `--cache-mode live`, right now?"""

    capability: str
    chain: tuple[str, ...]
    ready_with: str | None
    #: "provider(ENV_VAR_NAME)" for each provider that cannot serve. Names only.
    blocked: tuple[str, ...]
    #: Env var *names* that would unblock the chain. Values are never read here.
    unblocked_by: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return self.ready_with is not None

    def as_dict(self) -> dict[str, object]:
        return {
            "capability": self.capability,
            "chain": list(self.chain),
            "ready": self.ready,
            "ready_with": self.ready_with,
            "blocked": list(self.blocked),
            "unblocked_by": list(self.unblocked_by),
        }


@dataclass
class Registry:
    settings: Settings
    transport: HttpTransport
    _instances: dict[str, Provider] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def get(self, name: str) -> Provider:
        if name not in self._instances:
            cls = PROVIDER_CLASSES.get(name)
            if cls is None:
                raise NoProviderAvailable(f"unknown provider {name!r}")
            self._instances[name] = cls(self.settings, self.transport)
        return self._instances[name]

    def chain(self, capability: str) -> list[str]:
        names = self.settings.providers.get(capability) or []
        if not names:
            raise NoProviderAvailable(f"no providers configured for capability {capability!r}")
        return list(names)

    def for_capability(self, capability: str, *, required: bool = True) -> Provider | None:
        """First provider in the chain that implements the ABC and has a key."""
        abc = CAPABILITY_ABC.get(capability)
        if abc is None:
            raise NoProviderAvailable(f"unknown capability {capability!r}")

        skipped: list[str] = []
        for name in self.chain(capability):
            provider = self.get(name)
            if not isinstance(provider, abc):
                skipped.append(f"{name}(does not implement {abc.__name__})")
                continue
            if not provider.available:
                skipped.append(f"{name}(missing {PROVIDER_ENV.get(name) or 'credential'})")
                continue
            if skipped:
                self.warnings.append(f"{capability}: using {name}; skipped {', '.join(skipped)}")
            return provider

        message = f"capability {capability!r} unavailable: {', '.join(skipped) or 'empty chain'}"
        if required:
            raise NoProviderAvailable(message)
        self.warnings.append(message)
        return None

    def typed(self, capability: str, abc: type[T], *, required: bool = True) -> T | None:
        provider = self.for_capability(capability, required=required)
        if provider is None:
            return None
        if not isinstance(provider, abc):  # pragma: no cover - guarded by CAPABILITY_ABC
            raise NoProviderAvailable(f"{provider.name} is not a {abc.__name__}")
        return provider

    def live_readiness(self) -> list[CapabilityReadiness]:
        """Per-capability live GO/NO-GO, evaluated as if `--cache-mode live`.

        `Provider.available` is True for everything in record/replay, which is
        right for offline runs and useless for answering "would this work with a
        real key?". This asks the credential layer directly, so `doctor` returns
        the same live verdict in every cache mode.
        """
        out: list[CapabilityReadiness] = []
        for capability, abc in CAPABILITY_ABC.items():
            chain = tuple(self.settings.providers.get(capability) or ())
            ready_with: str | None = None
            blocked: list[str] = []
            unblocked_by: list[str] = []

            for name in chain:
                try:
                    provider = self.get(name)
                except NoProviderAvailable:
                    blocked.append(f"{name}(unknown provider)")
                    continue
                if not isinstance(provider, abc):
                    blocked.append(f"{name}(does not implement {abc.__name__})")
                    continue
                env_name = PROVIDER_ENV.get(name)
                if env_name is not None and not self.settings.has_key(name):
                    blocked.append(f"{name}({env_name})")
                    unblocked_by.append(env_name)
                    continue
                if ready_with is None:
                    ready_with = name

            out.append(
                CapabilityReadiness(
                    capability=capability,
                    chain=chain,
                    ready_with=ready_with,
                    blocked=tuple(blocked),
                    unblocked_by=tuple(dict.fromkeys(unblocked_by)),
                )
            )
        return out

    def require_live_ready(self, capabilities: tuple[str, ...] = REQUIRED_LIVE_CAPABILITIES) -> None:
        """Abort before the first request if a required capability has no key.

        The message names env vars and never reads their values — a live run
        that is going to produce nothing should say so in one line, not after
        spending money to discover it.
        """
        by_capability = {r.capability: r for r in self.live_readiness()}
        missing = [by_capability[c] for c in capabilities if c in by_capability and not by_capability[c].ready]
        if not missing:
            return

        lines = []
        for r in missing:
            wants = ", ".join(r.unblocked_by) or "a provider that implements it"
            lines.append(f"  {r.capability}: chain [{', '.join(r.chain) or 'empty'}] -> set one of {wants}")
        raise NoProviderAvailable(
            "live mode is missing credentials for required capabilities:\n"
            + "\n".join(lines)
            + "\nOnly env var NAMES are shown; khunt never reads or prints a key value."
        )

    def status(self) -> list[dict[str, object]]:
        """Availability report for `khunt doctor`. Key presence only, never values."""
        rows: list[dict[str, object]] = []
        for name in sorted(PROVIDER_CLASSES):
            provider = self.get(name)
            env_name = PROVIDER_ENV.get(name)
            capabilities = sorted(cap for cap, abc in CAPABILITY_ABC.items() if isinstance(provider, abc))
            contract = provider.CONTRACT
            rows.append(
                {
                    "provider": name,
                    "env": env_name or "(keyless)",
                    "key_present": True if env_name is None else self.settings.has_key(name),
                    "available": provider.available,
                    "capabilities": capabilities,
                    "contract": contract.endpoint if contract else None,
                    # False until a real key has produced a real row. Printed so
                    # nobody reads "available" as "known to work".
                    "contract_verified_live": bool(contract and contract.verified_live),
                }
            )
        return rows


def build_registry(settings: Settings, cache: ApiCache) -> Registry:
    limits = settings.limits
    transport = HttpTransport(
        cache,
        timeout=float(limits.get("http_timeout_s", 30.0)),
        max_retries=int(limits.get("max_retries", 3)),
    )
    return Registry(settings=settings, transport=transport)


def missing_capabilities(registry: Registry) -> dict[str, str]:
    """capability -> reason, for every capability with no usable provider."""
    out: dict[str, str] = {}
    for capability in CAPABILITY_ABC:
        try:
            if registry.for_capability(capability, required=True) is None:
                out[capability] = "no provider"
        except (NoProviderAvailable, ProviderUnavailable) as exc:
            out[capability] = str(exc)
    return out


def is_replay(registry: Registry) -> bool:
    return registry.transport.mode is CacheMode.REPLAY
