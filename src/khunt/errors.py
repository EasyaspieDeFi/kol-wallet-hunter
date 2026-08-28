"""Exception hierarchy. Every failure mode that must be loud has a type here."""

from __future__ import annotations


class KhuntError(Exception):
    """Base for everything this package raises deliberately."""


class ConfigError(KhuntError):
    pass


class ProviderError(KhuntError):
    """A provider returned something we could not use."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider


class ProviderUnavailable(ProviderError):
    """No credential, or the provider is not reachable. Triggers failover."""


class ProviderSchemaError(ProviderError):
    """Response did not validate. A silent field rename must fail here, loudly."""


class NoProviderAvailable(KhuntError):
    """Every provider in a capability chain was unavailable."""


class ReplayCacheMiss(KhuntError):
    """Replay mode wanted a request that is not in the cache.

    This never falls through to the network. A test suite that quietly reaches
    the internet when a fixture is missing is a test suite that passes for the
    wrong reason.
    """

    def __init__(self, provider: str, endpoint: str, params_hash: str) -> None:
        super().__init__(
            f"replay cache miss: {provider} {endpoint} params_hash={params_hash}. "
            "Record this fixture (--cache-mode record, with keys) or fix the caller. "
            "Replay mode never falls back to the network."
        )
        self.provider = provider
        self.endpoint = endpoint
        self.params_hash = params_hash


class NetworkBlocked(KhuntError):
    """A network call was attempted while networking is disabled."""


class CostLimitExceeded(KhuntError):
    """Projected provider spend passed --max-cost-usd. Hard abort."""


class ResolutionAmbiguous(KhuntError):
    """Ticker resolved below the confidence floor. Never auto-accepted."""
