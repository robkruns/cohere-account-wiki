"""Deployment profile loader for the Embedded Support Agent.

One agent codebase serves Connected, Sovereign (default), and Air-gapped tiers.
Only `deployments/<customer>/profile.yaml` changes per customer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
VALID_TIERS = {"connected", "sovereign", "air_gapped"}


@dataclass
class RedactionConfig:
    redact_names: bool = True
    redact_emails: bool = True
    redact_hostnames: bool = True
    redact_document_contents: bool = True
    redact_ip_addresses: bool = True
    redact_tokens: bool = True
    custom_terms: List[str] = field(default_factory=list)


@dataclass
class ModelBackendConfig:
    provider: str = "ollama"  # cohere_api | ollama | vllm
    model_id: str = "command-r7b"
    huggingface_repo: Optional[str] = "CohereLabs/c4ai-command-r7b-12-2024"
    license: str = "CC-BY-NC-4.0"
    base_url: Optional[str] = "http://127.0.0.1:11434"
    fallback_to_local_rag: bool = True


@dataclass
class SigningConfig:
    algorithm: str = "ed25519"
    key_id: str = "customer-default-2026"


@dataclass
class DeploymentProfile:
    customer_id: str
    customer_name: str
    tier: str = "sovereign"
    environment: str = "Customer Private VPC"
    north_version: str = "2.4"
    docpack_path: str = "docpacks/north-2.4.tar"
    local_logs_dir: str = ""
    agent_port: int = 8101
    cohere_wiki_url: Optional[str] = "http://127.0.0.1:8001"
    bypass_enabled: bool = True
    approver_role: str = "Customer Admin"
    last_received_label: str = "2 days ago"
    allowed_data_categories: List[str] = field(default_factory=lambda: ["escalations", "health_summaries"])
    blocked_data_categories: List[str] = field(default_factory=lambda: ["raw_logs", "document_contents"])
    redaction_rules: RedactionConfig = field(default_factory=RedactionConfig)
    model_backend: ModelBackendConfig = field(default_factory=ModelBackendConfig)
    signing: SigningConfig = field(default_factory=SigningConfig)
    profile_path: str = ""

    @property
    def is_air_gapped(self) -> bool:
        return self.tier == "air_gapped"

    @property
    def is_sovereign(self) -> bool:
        return self.tier == "sovereign"

    @property
    def is_connected(self) -> bool:
        return self.tier == "connected"

    def resolve_path(self, rel_or_abs: str) -> Path:
        p = Path(rel_or_abs)
        return p if p.is_absolute() else (REPO_ROOT / p)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "customer_id": self.customer_id,
            "customer_name": self.customer_name,
            "tier": self.tier,
            "environment": self.environment,
            "north_version": self.north_version,
            "docpack_path": self.docpack_path,
            "agent_port": self.agent_port,
            "bypass_enabled": self.bypass_enabled,
            "approver_role": self.approver_role,
            "last_received_label": self.last_received_label,
            "allowed_data_categories": list(self.allowed_data_categories),
            "blocked_data_categories": list(self.blocked_data_categories),
            "model_backend": {
                "provider": self.model_backend.provider,
                "model_id": self.model_backend.model_id,
                "huggingface_repo": self.model_backend.huggingface_repo,
                "license": self.model_backend.license,
            },
            "signing": {
                "algorithm": self.signing.algorithm,
                "key_id": self.signing.key_id,
            },
            "network_egress_allowed": not self.is_air_gapped,
        }


def load_profile(profile_path: str | Path) -> DeploymentProfile:
    path = Path(profile_path)
    if not path.is_absolute():
        path = REPO_ROOT / path
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    tier = str(raw.get("tier") or "sovereign").strip().lower()
    if tier not in VALID_TIERS:
        raise ValueError(f"Invalid tier '{tier}' in {path}. Expected one of {sorted(VALID_TIERS)}.")

    rr_raw = raw.get("redaction_rules") or {}
    redaction = RedactionConfig(
        redact_names=bool(rr_raw.get("redact_names", True)),
        redact_emails=bool(rr_raw.get("redact_emails", True)),
        redact_hostnames=bool(rr_raw.get("redact_hostnames", True)),
        redact_document_contents=bool(rr_raw.get("redact_document_contents", True)),
        redact_ip_addresses=bool(rr_raw.get("redact_ip_addresses", True)),
        redact_tokens=bool(rr_raw.get("redact_tokens", True)),
        custom_terms=list(rr_raw.get("custom_terms") or []),
    )

    mb_raw = raw.get("model_backend") or {}
    model_backend = ModelBackendConfig(
        provider=str(mb_raw.get("provider") or ("cohere_api" if tier == "connected" else "ollama")),
        model_id=str(mb_raw.get("model_id") or ("command-a-03-2025" if tier == "connected" else "command-r7b")),
        huggingface_repo=mb_raw.get("huggingface_repo"),
        license=str(mb_raw.get("license") or ""),
        base_url=mb_raw.get("base_url"),
        fallback_to_local_rag=bool(mb_raw.get("fallback_to_local_rag", True)),
    )

    sig_raw = raw.get("signing") or {}
    signing = SigningConfig(
        algorithm=str(sig_raw.get("algorithm") or "ed25519"),
        key_id=str(sig_raw.get("key_id") or f"{raw['customer_id']}-2026"),
    )

    # Air-gapped deployments fail closed: never retain a remote Cohere wiki URL
    import os

    cohere_url = (
        None
        if tier == "air_gapped"
        else (os.environ.get("COHERE_WIKI_URL") or raw.get("cohere_wiki_url", "http://127.0.0.1:8001"))
    )

    return DeploymentProfile(
        customer_id=str(raw["customer_id"]),
        customer_name=str(raw["customer_name"]),
        tier=tier,
        environment=str(raw.get("environment") or ""),
        north_version=str(raw.get("north_version") or "2.4"),
        docpack_path=str(raw.get("docpack_path") or f"docpacks/north-{raw.get('north_version', '2.4')}.tar"),
        local_logs_dir=str(raw.get("local_logs_dir") or f"data/{raw['customer_id']}/deployment/local_logs"),
        agent_port=int(raw.get("agent_port") or 8101),
        cohere_wiki_url=cohere_url,
        bypass_enabled=bool(raw.get("bypass_enabled", True)),
        approver_role=str(raw.get("approver_role") or "Customer Admin"),
        last_received_label=str(raw.get("last_received_label") or "unknown"),
        allowed_data_categories=list(raw.get("allowed_data_categories") or ["escalations", "health_summaries"]),
        blocked_data_categories=list(raw.get("blocked_data_categories") or ["raw_logs", "document_contents"]),
        redaction_rules=redaction,
        model_backend=model_backend,
        signing=signing,
        profile_path=str(path),
    )


def discover_profiles(deployments_dir: Path = REPO_ROOT / "deployments") -> Dict[str, DeploymentProfile]:
    profiles: Dict[str, DeploymentProfile] = {}
    if not deployments_dir.exists():
        return profiles
    for p in sorted(deployments_dir.glob("*/profile.yaml")):
        prof = load_profile(p)
        profiles[prof.customer_id] = prof
    return profiles
