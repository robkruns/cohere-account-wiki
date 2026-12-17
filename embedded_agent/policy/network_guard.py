"""Fail-closed outbound network guard for Air-gapped deployments."""

from __future__ import annotations

from embedded_agent.config import DeploymentProfile


class AirGapViolationError(RuntimeError):
    """Raised whenever code attempts an outbound network call in air-gapped mode."""


def assert_network_allowed(profile: DeploymentProfile, action: str, target_url: str | None = None) -> None:
    """Fail closed if the deployment profile is air-gapped."""
    if profile.is_air_gapped:
        raise AirGapViolationError(
            f"Air-gapped policy violation: outbound network action '{action}' "
            f"(target={target_url or 'remote'}) is strictly blocked for {profile.customer_name}. "
            f"Export a signed .bundle file for manual transfer instead."
        )
