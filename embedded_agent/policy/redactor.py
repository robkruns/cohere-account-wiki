"""Policy-gate redactor applied before any escalation or summary is queued or exported."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

from embedded_agent.config import RedactionConfig

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_HOSTNAME_RE = re.compile(
    r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:internal|local|corp|lan|example|vault|mil|gov|enclave)\b",
    re.IGNORECASE,
)
_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_TOKEN_RE = re.compile(r"\b(?:sk-[A-Za-z0-9]{12,}|Bearer\s+[A-Za-z0-9._-]{12,}|token=[A-Za-z0-9._-]{8,})\b")
_DOC_SNIPPET_RE = re.compile(r'(?:doc_snippet|doc|document_content)="([^"]{8,})"')

# Known synthetic stakeholder names to redact when redact_names=True
_KNOWN_NAMES = [
    "Dr. Priya Raman",
    "Priya Raman",
    "Tomas Becker",
    "Grace Okafor",
    "Claire Dubois",
    "Rachel Alvarez",
    "Kevin Cho",
    "Miriam Osei",
    "Col. (Ret.) David Marsh",
    "David Marsh",
    "Sandra Kowalski",
]


@dataclass
class RedactionResult:
    original_text: str
    redacted_text: str
    counts_by_category: Dict[str, int] = field(default_factory=dict)

    @property
    def total_redactions(self) -> int:
        return sum(self.counts_by_category.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_redactions": self.total_redactions,
            "counts_by_category": dict(self.counts_by_category),
        }


class PolicyRedactor:
    """Applies customer-configured redaction rules deterministically."""

    def __init__(self, config: RedactionConfig) -> None:
        self.config = config

    def redact_text(self, text: str) -> RedactionResult:
        out = text
        counts: Dict[str, int] = {}

        def _sub(pattern: re.Pattern[str], repl: str, category: str) -> None:
            nonlocal out
            out, n = pattern.subn(repl, out)
            if n:
                counts[category] = counts.get(category, 0) + n

        if self.config.redact_document_contents:
            def _doc_repl(match: re.Match[str]) -> str:
                key = match.group(0).split("=", 1)[0]
                return f'{key}="[REDACTED_DOCUMENT_CONTENT]"'

            out, n = _DOC_SNIPPET_RE.subn(_doc_repl, out)
            if n:
                counts["document_contents"] = counts.get("document_contents", 0) + n

        if self.config.redact_tokens:
            _sub(_TOKEN_RE, "[REDACTED_TOKEN]", "tokens")

        if self.config.redact_emails:
            _sub(_EMAIL_RE, "[REDACTED_EMAIL]", "emails")

        if self.config.redact_hostnames:
            _sub(_HOSTNAME_RE, "[REDACTED_HOST]", "hostnames")

        if self.config.redact_ip_addresses:
            _sub(_IP_RE, "[REDACTED_IP]", "ip_addresses")

        if self.config.redact_names:
            for name in _KNOWN_NAMES:
                pat = re.compile(re.escape(name), re.IGNORECASE)
                _sub(pat, "[REDACTED_NAME]", "names")

        for term in self.config.custom_terms:
            if term and term.strip():
                pat = re.compile(re.escape(term.strip()), re.IGNORECASE)
                _sub(pat, "[REDACTED_TERM]", "custom_terms")

        return RedactionResult(original_text=text, redacted_text=out, counts_by_category=counts)

    def redact_payload(self, payload: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, Any]]:
        """Recursively redact all string fields in a dict/list payload and return (redacted, summary)."""
        total_counts: Dict[str, int] = {}

        def _walk(obj: Any) -> Any:
            if isinstance(obj, str):
                res = self.redact_text(obj)
                for k, v in res.counts_by_category.items():
                    total_counts[k] = total_counts.get(k, 0) + v
                return res.redacted_text
            if isinstance(obj, list):
                return [_walk(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _walk(v) for k, v in obj.items()}
            return obj

        redacted = _walk(payload)
        summary = {
            "total_redactions": sum(total_counts.values()),
            "counts_by_category": total_counts,
        }
        return redacted, summary
