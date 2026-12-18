"""Customer Admin Approval Queue for Sovereign escalations, Air-gapped exports, and Connected sync."""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

import httpx

from embedded_agent.config import DeploymentProfile, REPO_ROOT
from embedded_agent.policy.audit import AuditLogger
from embedded_agent.policy.bundle import DEFAULT_EXPORTS_ROOT, DEFAULT_KEYS_ROOT, create_signed_bundle
from embedded_agent.policy.network_guard import assert_network_allowed
from embedded_agent.policy.redactor import PolicyRedactor


class ApprovalQueue:
    """Manages redacted escalation/summary items prior to leaving the customer environment."""

    def __init__(
        self,
        profile: DeploymentProfile,
        audit: AuditLogger,
        state_dir: Path | None = None,
        keys_root: Path = DEFAULT_KEYS_ROOT,
        exports_root: Path = DEFAULT_EXPORTS_ROOT,
    ) -> None:
        self.profile = profile
        self.audit = audit
        self.redactor = PolicyRedactor(profile.redaction_rules)
        self.keys_root = keys_root
        self.exports_root = exports_root
        base = state_dir or (REPO_ROOT / ".embedded_agent_state" / profile.customer_id)
        base.mkdir(parents=True, exist_ok=True)
        self.queue_path = base / "queue.json"
        self._lock_path = base / "queue.lock"
        self._lock = threading.RLock()

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        """Serialize queue read-modify-write across both threads and processes."""
        with self._lock:
            if fcntl is None:
                yield
                return
            self._lock_path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock_path.open("a+", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _assert_category_allowed(self, category: str) -> None:
        cat = (category or "").strip()
        if cat in self.profile.blocked_data_categories:
            raise PermissionError(
                f"Category '{cat}' is blocked by {self.profile.customer_name}'s sharing policy ({self.profile.tier})."
            )
        if self.profile.allowed_data_categories and cat not in self.profile.allowed_data_categories:
            raise PermissionError(
                f"Category '{cat}' is not in {self.profile.customer_name}'s allowed_data_categories "
                f"({self.profile.allowed_data_categories})."
            )

    def _load(self) -> List[Dict[str, Any]]:
        if not self.queue_path.exists():
            return []
        try:
            return json.loads(self.queue_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save(self, items: List[Dict[str, Any]]) -> None:
        tmp_path = self.queue_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(items, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.queue_path)

    def list_items(self) -> List[Dict[str, Any]]:
        with self._locked():
            return list(reversed(self._load()))

    def get_item(self, item_id: str) -> Optional[Dict[str, Any]]:
        with self._locked():
            for it in self._load():
                if it["item_id"] == item_id:
                    return it
            return None

    def draft_item(
        self,
        *,
        title: str,
        summary: str,
        category: str = "escalations",
        severity: str = "P2",
        log_excerpts: Optional[List[str]] = None,
        question: str = "",
        agent_answer: str = "",
        auto_send_if_connected: bool = True,
        http_client: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Apply policy redaction before queuing an escalation or health summary."""
        self._assert_category_allowed(category)
        item_id = f"ESC-{self.profile.customer_id[:3].upper()}-{uuid.uuid4().hex[:6].upper()}"
        raw_payload = {
            "item_id": item_id,
            "customer_id": self.profile.customer_id,
            "customer_name": self.profile.customer_name,
            "tier": self.profile.tier,
            "category": category,
            "severity": severity,
            "title": title,
            "summary": summary,
            "question": question,
            "agent_answer": agent_answer,
            "north_version": self.profile.north_version,
            "config_summary": {
                "tier": self.profile.tier,
                "environment": self.profile.environment,
                "north_version": self.profile.north_version,
                "model_backend": self.profile.model_backend.model_id,
            },
            "redacted_log_excerpts": list(log_excerpts or []),
        }
        redacted_payload, redaction_report = self.redactor.redact_payload(raw_payload)
        if len(redacted_payload.get("title", "")) > 110:
            redacted_payload["title"] = redacted_payload["title"][:107].rstrip() + "..."
        redacted_payload["redaction_report"] = redaction_report

        record: Dict[str, Any] = {
            "item_id": item_id,
            "status": "pending_approval",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "redaction_report": redaction_report,
            "payload": redacted_payload,
            "delivery": None,
        }

        with self._locked():
            items = self._load()
            items.append(record)
            self._save(items)

        # Connected tier can automatically sync allowed items without blocking on manual review
        if self.profile.is_connected and auto_send_if_connected:
            try:
                return self.approve_and_send(item_id, actor="Automated Connected Sync", http_client=http_client)
            except Exception as exc:
                record["delivery"] = {"status": "queued_sync_failed", "error": str(exc)}
                self._replace(record)
        return record

    def _replace(self, updated: Dict[str, Any]) -> None:
        with self._locked():
            items = self._load()
            for i, it in enumerate(items):
                if it["item_id"] == updated["item_id"]:
                    items[i] = updated
                    break
            self._save(items)

    def edit_item(
        self,
        item_id: str,
        *,
        title: Optional[str] = None,
        summary: Optional[str] = None,
        redacted_log_excerpts: Optional[List[str]] = None,
        actor: str = "Customer Admin",
    ) -> Dict[str, Any]:
        item = self.get_item(item_id)
        if not item:
            raise KeyError(f"Queue item '{item_id}' not found.")
        payload = dict(item["payload"])
        if title is not None:
            payload["title"] = title
        if summary is not None:
            payload["summary"] = summary
        if redacted_log_excerpts is not None:
            payload["redacted_log_excerpts"] = redacted_log_excerpts

        # Re-run redactor so admin edits never accidentally introduce unredacted PII
        redacted_payload, report = self.redactor.redact_payload(payload)
        redacted_payload["redaction_report"] = report
        item["payload"] = redacted_payload
        item["redaction_report"] = report
        item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        item["last_edited_by"] = actor
        self._replace(item)
        return item

    def reject_item(self, item_id: str, actor: str | None = None, reason: str = "") -> Dict[str, Any]:
        item = self.get_item(item_id)
        if not item:
            raise KeyError(f"Queue item '{item_id}' not found.")
        who = actor or self.profile.approver_role
        item["status"] = "rejected"
        item["rejected_reason"] = reason
        item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._replace(item)
        self.audit.record(
            tier=self.profile.tier,
            action="rejected",
            item_id=item_id,
            actor=who,
            categories=[item["payload"].get("category", "escalations")],
            redaction_count=item["redaction_report"]["total_redactions"],
            payload_preview=item["payload"],
            destination="discarded_locally",
        )
        return item

    def export_signed_bundle(self, item_id: str, actor: str | None = None) -> Tuple[Dict[str, Any], Path, Dict[str, Any]]:
        """Generate a signed .bundle file locally (zero network calls) and log it in audit."""
        item = self.get_item(item_id)
        if not item:
            raise KeyError(f"Queue item '{item_id}' not found.")
        who = actor or self.profile.approver_role
        signed = create_signed_bundle(
            profile=self.profile,
            escalation=item["payload"],
            actor=who,
            keys_root=self.keys_root,
        )
        self.exports_root.mkdir(parents=True, exist_ok=True)
        out_path = self.exports_root / f"{self.profile.customer_id}-{item_id.lower()}.bundle"
        out_path.write_text(json.dumps(signed, indent=2), encoding="utf-8")

        item["status"] = "exported_bundle"
        item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        item["delivery"] = {
            "method": "signed_bundle_file",
            "bundle_file": str(out_path),
            "key_id": signed["key_id"],
            "sha256": signed["sha256"],
        }
        self._replace(item)

        self.audit.record(
            tier=self.profile.tier,
            action="bundle_export",
            item_id=item_id,
            actor=who,
            categories=[item["payload"].get("category", "escalations")],
            redaction_count=item["redaction_report"]["total_redactions"],
            payload_preview=signed["payload"],
            destination=str(out_path),
        )
        return item, out_path, signed

    def approve_and_send(
        self,
        item_id: str,
        actor: str | None = None,
        cohere_url_override: str | None = None,
        http_client: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Approve item and send to Cohere Account Wiki (strictly blocked in air-gapped mode!)."""
        item = self.get_item(item_id)
        if not item:
            raise KeyError(f"Queue item '{item_id}' not found.")

        self._assert_category_allowed(str(item["payload"].get("category") or ""))

        target_base = cohere_url_override or self.profile.cohere_wiki_url or ""
        target_url = f"{target_base.rstrip('/')}/api/account-wiki/ingest-approved"
        # Fail closed in air-gapped mode!
        assert_network_allowed(self.profile, action="ingest_approved_escalation", target_url=target_url)

        who = actor or self.profile.approver_role
        body = {
            "customer_id": self.profile.customer_id,
            "tier": self.profile.tier,
            "approved_by": who,
            "provenance": "auto_telemetry" if self.profile.is_connected else "customer_approved",
            "item": item["payload"],
        }

        if http_client is not None:
            resp = http_client.post("/api/account-wiki/ingest-approved", json=body)
        else:
            resp = httpx.post(target_url, json=body, timeout=10.0)

        if resp.status_code >= 400:
            raise RuntimeError(f"Cohere Account Wiki rejected item ({resp.status_code}): {resp.text}")

        item["status"] = "sent"
        item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        item["delivery"] = {
            "method": "auto_sync" if self.profile.is_connected else "approved_send",
            "target_url": target_url,
            "cohere_response": resp.json(),
        }
        self._replace(item)

        self.audit.record(
            tier=self.profile.tier,
            action="auto_sync" if self.profile.is_connected else "approved_send",
            item_id=item_id,
            actor=who,
            categories=[item["payload"].get("category", "escalations")],
            redaction_count=item["redaction_report"]["total_redactions"],
            payload_preview=item["payload"],
            destination=target_url,
        )
        return item
