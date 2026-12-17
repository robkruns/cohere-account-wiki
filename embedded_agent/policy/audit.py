"""Append-only customer-viewable audit log recording every send, rejection, and export."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Dict, List

from embedded_agent.config import REPO_ROOT


class AuditLogger:
    def __init__(self, customer_id: str, state_dir: Path | None = None) -> None:
        self.customer_id = customer_id
        base = state_dir or (REPO_ROOT / ".embedded_agent_state" / customer_id)
        base.mkdir(parents=True, exist_ok=True)
        self.log_path = base / "audit.jsonl"

    def record(
        self,
        *,
        tier: str,
        action: str,
        item_id: str,
        actor: str,
        categories: List[str],
        redaction_count: int,
        payload_preview: Any,
        destination: str,
    ) -> Dict[str, Any]:
        canonical = json.dumps(payload_preview, sort_keys=True, default=str).encode("utf-8")
        digest = hashlib.sha256(canonical).hexdigest()
        entry: Dict[str, Any] = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "customer_id": self.customer_id,
            "tier": tier,
            "action": action,
            "item_id": item_id,
            "actor": actor,
            "categories": categories,
            "redaction_count": redaction_count,
            "destination": destination,
            "sha256": digest,
        }
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        return entry

    def list_entries(self, limit: int = 100) -> List[Dict[str, Any]]:
        if not self.log_path.exists():
            return []
        lines = [ln.strip() for ln in self.log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        entries = [json.loads(ln) for ln in lines]
        return list(reversed(entries[-limit:]))
