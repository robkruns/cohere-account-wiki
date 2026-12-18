"""Multi-customer tier visibility metadata, hybrid Mermaid diagram, and Support Engineer Case Store."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from embedded_agent.config import DeploymentProfile, REPO_ROOT, discover_profiles

DEFAULT_CACHE_DIR = REPO_ROOT / ".account_wiki_data"

MERMAID_HYBRID_ARCHITECTURE_DIAGRAM = """flowchart TB
    subgraph CUST["Customer Environment (VPC / On-Prem / Air-Gapped Enclave)"]
        direction TB
        USER["Product User"]
        AGENT["Embedded Support Agent\\n(Same Codebase Across All Tiers)"]
        MODEL["Model Backend\\nConnected: Cohere API\\nSovereign / Air-Gapped: Local Ollama / vLLM"]
        DOCPACK["Versioned Doc Pack\\n(docpacks/north-2.3 / 2.4 / 2.5.tar)"]
        LOGS["Local Deployment Logs & Config\\n(deployment/local_logs/)"]
        GATE["Policy Gate & Redactor\\n(Names, Emails, Hosts, Docs)"]
        QUEUE["Admin Approval Queue & Audit Log\\n(Preview, Edit, Approve / Reject)"]
        BUNDLE["Signed .bundle Export\\n(Ed25519 + SHA-256 · Zero Network)"]

        USER -->|"In-Product Chat"| AGENT
        AGENT <--> MODEL
        DOCPACK --> AGENT
        LOGS --> AGENT
        AGENT -->|"Draft Escalation / Summary"| GATE
        GATE -->|"Sovereign: Queue for Review"| QUEUE
        GATE -->|"Air-Gapped: Offline Export Only"| BUNDLE
    end

    subgraph COHERE["Cohere Cloud (Support & Account Intelligence)"]
        direction TB
        WIKI["Account Wiki + Qdrant\\n(Tier & Provenance Tagged Chunks)"]
        IMPORT["Air-Gapped Bundle Import\\n(Ed25519 Signature Verification)"]
        CONSOLE["Support Engineer Console\\n(Case + Account Wiki + Approved Context)"]

        IMPORT -->|"Verified Escalation"| WIKI
        WIKI <--> CONSOLE
    end

    USER ==>|"Bypass Path (Any Tier): Skip Agent -> Direct Human Case"| CONSOLE
    GATE -.->|"Connected Tier: Auto Usage, Logs & Tickets"| WIKI
    QUEUE -->|"Sovereign Tier: Admin-Approved Data Only"| WIKI
    BUNDLE -.->|"Air-Gapped Tier: Manual Out-of-Band Transfer"| IMPORT"""


def build_visibility_summary(
    profile: DeploymentProfile,
    dynamic_items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    items = dynamic_items or []
    last_received = profile.last_received_label
    if items:
        last_received = f"updated {items[-1].get('ingested_at', 'just now')}"

    if profile.is_connected:
        badge = f"Connected: automatic usage, logs & tickets · {last_received}"
        can_see = [
            "Automatic weekly usage & adoption trends",
            "Connector & application diagnostic logs",
            "Support & Jira tickets + escalations",
            "CRM, presales, and QBR records",
        ]
        cannot_see = [
            "Raw customer document contents (redacted)",
            "Secrets / auth tokens & bank routing numbers (redacted)",
        ]
        data_path = "Automatic real-time sync from Hosted Model Vault to Account Wiki"
    elif profile.is_sovereign:
        badge = f"Sovereign: approved summaries only · last received {last_received}"
        can_see = [
            "Admin-approved escalations & redacted log excerpts",
            "Approved executive health summaries",
            "Cohere-side CRM, presales, calls & Jira records",
        ]
        cannot_see = [
            "Unapproved local deployment logs (stays in eu-central-1 VPC)",
            "Raw clinical documents, EU user names/emails, internal hostnames",
            "Unapproved live telemetry",
        ]
        data_path = "Policy Gate redaction -> Customer Admin Approval Queue -> Account Wiki"
    else:
        badge = f"Air-gapped: manual signed bundles only · {last_received}"
        can_see = [
            "Manually imported Ed25519-signed escalation .bundle files",
            "Cohere-side commercial/presales & accreditation records",
        ]
        cannot_see = [
            "Any live network telemetry or usage metrics (no network path)",
            "Local enclave logs, vLLM diagnostics, or ticket feeds",
            "Classified document contents, hostnames, IPs, or user identities",
        ]
        data_path = "Zero network calls -> ISSO exports Ed25519 .bundle -> Manual import & signature verify"

    return {
        "customer_id": profile.customer_id,
        "customer_name": profile.customer_name,
        "account_name": profile.customer_name,
        "tier": profile.tier,
        "environment": profile.environment,
        "north_version": profile.north_version,
        "model_backend": profile.model_backend.provider,
        "model_id": profile.model_backend.model_id,
        "model_license": profile.model_backend.license,
        "bypass_enabled": profile.bypass_enabled,
        "approver_role": profile.approver_role,
        "agent_port": profile.agent_port,
        "agent_url": (
            f"/agents/{profile.customer_id}/"
            if (
                os.environ.get("MOUNT_EMBEDDED_AGENTS", "1") != "0"
                and os.environ.get("COHERE_READONLY_PUBLIC_KEYS", "0") != "1"
            )
            else f"http://127.0.0.1:{profile.agent_port}"
        ),
        "visibility_badge": badge,
        "last_received": last_received,
        "cohere_can_see": can_see,
        "cohere_cannot_see": cannot_see,
        "cohere_sees": can_see,
        "stays_local": cannot_see,
        "data_path": data_path,
        "ingested_external_items": len(items),
        "external_items_ingested": len(items),
    }


class SupportCaseStore:
    """Persists Bypass and Escalation support cases for the Cohere Support Engineer Console."""

    def __init__(self, cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cases_file = self.cache_dir / "support_cases.json"
        self._lock = threading.RLock()
        self._ensure_seeded()

    def _ensure_seeded(self) -> None:
        if self.cases_file.exists():
            return
        seeded = [
            {
                "case_id": "CASE-1041",
                "customer_id": "aldervane",
                "customer_name": "Aldervane Therapeutics",
                "tier": "sovereign",
                "origin": "escalation",
                "provenance": "customer_approved",
                "severity": "P2",
                "status": "Open",
                "reporter": "Tomas Becker (Approved Summary)",
                "subject": "SUP-1041: SharePoint EU eTMF 900s sync timeout (North 2.4)",
                "description": "Approved escalation summary: 48,000-file EU eTMF library times out at 900s without Graph cursor checkpointing (ENG-4812 ETA Dec 18).",
                "approved_context": {
                    "north_version": "2.4",
                    "redacted_log_excerpts": [
                        "ERROR [sharepoint-connector] host=[REDACTED_HOST] error=\"TimeoutError: 900s exceeded\" processed_items=29012 remaining_items=18988 checkpoint_saved=false"
                    ],
                },
                "created_at": "2026-12-12T10:15:00Z",
            },
            {
                "case_id": "CASE-2018",
                "customer_id": "northgate",
                "customer_name": "Northgate Mutual",
                "tier": "connected",
                "origin": "escalation",
                "provenance": "auto_telemetry",
                "severity": "P3",
                "status": "Open",
                "reporter": "Kevin Cho (Connected Auto-Sync)",
                "subject": "SUP-2018: Confluence webhook burst triggers HTTP 429 OAuth refresh",
                "description": "Connected-tier logs automatically synced: quarterly policy publish (>60 webhooks/min) hit Atlassian 429 rate limit; enable CONFLUENCE_OAUTH_SINGLEFLIGHT=true.",
                "approved_context": {
                    "north_version": "2.5",
                    "redacted_log_excerpts": [
                        "ERROR [confluence-connector] status=429 msg=\"Concurrent OAuth token refresh burst triggered HTTP 429 (SUP-2018)\""
                    ],
                },
                "created_at": "2026-12-10T16:10:00Z",
            },
        ]
        self.cases_file.write_text(json.dumps(seeded, indent=2), encoding="utf-8")

    def list_cases(self, customer_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            self._ensure_seeded()
            cases: List[Dict[str, Any]] = json.loads(self.cases_file.read_text(encoding="utf-8"))
        if customer_id:
            cases = [c for c in cases if c.get("customer_id") == customer_id]
        return list(reversed(cases))

    def create_case(
        self,
        *,
        customer_id: str,
        customer_name: str,
        tier: str,
        origin: str,  # "bypass" | "escalation" | "bundle_import"
        provenance: str,
        reporter: str,
        subject: str,
        description: str,
        severity: str = "P2",
        approved_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            self._ensure_seeded()
            cases: List[Dict[str, Any]] = json.loads(self.cases_file.read_text(encoding="utf-8"))
            case = {
                "case_id": f"CASE-{uuid.uuid4().hex[:6].upper()}",
                "customer_id": customer_id,
                "customer_name": customer_name,
                "tier": tier,
                "origin": origin,
                "provenance": provenance,
                "severity": severity,
                "status": "Open",
                "reporter": reporter,
                "subject": subject,
                "description": description,
                "approved_context": approved_context or {},
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            cases.append(case)
            self.cases_file.write_text(json.dumps(cases, indent=2), encoding="utf-8")
            return case


def load_all_profiles() -> Dict[str, DeploymentProfile]:
    return discover_profiles(REPO_ROOT / "deployments")
