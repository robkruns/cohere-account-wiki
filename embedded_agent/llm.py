"""Pluggable model backend for the Embedded Support Agent.

Supports:
  (a) Cohere API (`cohere_api`) for Connected tier
  (b) Local open-weight models via Ollama (`ollama`) or vLLM (`vllm`) for Sovereign & Air-gapped tiers
  (c) Zero-network local grounded RAG synthesis fallback when Ollama/vLLM or API keys are unavailable

In `air_gapped` mode, outbound network calls are strictly forbidden (fail closed).
"""

from __future__ import annotations

import os
from typing import Any, Dict, List
from urllib.parse import urlparse

import httpx

from embedded_agent.config import DeploymentProfile
from embedded_agent.policy.network_guard import assert_network_allowed
from embedded_agent.retrieval import LocalEvidence


def _is_loopback(url: str) -> bool:
    parsed = urlparse(url or "")
    return parsed.scheme in ("http", "https") and parsed.hostname in ("127.0.0.1", "localhost", "::1")


class PluggableModelBackend:
    def __init__(self, profile: DeploymentProfile) -> None:
        self.profile = profile

    def _local_grounded_synthesis(
        self,
        question: str,
        evidence: List[LocalEvidence],
        drift_notices: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        """Deterministic, zero-network grounded answer with inline doc & log-line citations."""
        logs = [e for e in evidence if e.source_kind == "local_log"]
        docs = [e for e in evidence if e.source_kind == "docpack"]

        idx_map = {e.citation_ref: i + 1 for i, e in enumerate(evidence)}
        parts: List[str] = []

        if logs:
            top_log = logs[0]
            log_ref = f"[{idx_map[top_log.citation_ref]}]"
            parts.append(
                f"**Root cause observed in local logs ({top_log.citation_ref})** {log_ref}:\n"
                f"`{top_log.text}`"
            )
            if len(logs) > 1:
                second = logs[1]
                parts.append(f"- Supporting log line (`{second.citation_ref}`) [{idx_map[second.citation_ref]}]: `{second.text}`")

        if docs:
            top_doc = docs[0]
            doc_ref = f"[{idx_map[top_doc.citation_ref]}]"
            snippet = " ".join(top_doc.text.split())[:360]
            parts.append(
                f"\n**Guidance from North {self.profile.north_version} doc pack ({top_doc.citation_ref})** {doc_ref}:\n"
                f"{snippet}"
            )

        if not logs and not docs:
            parts.append(
                f"No exact match found in North {self.profile.north_version} doc pack or local logs for \"{question}\". "
                "You can draft an escalation with redacted diagnostics or use the Bypass button to contact Cohere Support directly."
            )

        needs_escalation = bool(
            any("ERROR" in l.text for l in logs) or drift_notices
        )
        if needs_escalation:
            if self.profile.is_air_gapped:
                parts.append(
                    "\n**Recommended Next Step:** This issue cannot be fully resolved by local configuration alone on "
                    f"North {self.profile.north_version}. Draft an escalation below to export a redacted, Ed25519-signed `.bundle` file."
                )
            elif self.profile.is_sovereign:
                parts.append(
                    "\n**Recommended Next Step:** A permanent fix requires Cohere engineering / upgrade. "
                    "Click **Draft Escalation** to send a redacted context bundle to your admin's Approval Queue."
                )
            else:
                parts.append(
                    "\n**Recommended Next Step:** Apply the North 2.5 config setting above or draft an escalation "
                    "(auto-synced in Connected tier) — or click **Bypass** to open a case with Cohere Support."
                )

        return {
            "answer": "\n".join(parts),
            "backend_used": f"local_grounded_rag ({self.profile.model_backend.provider}:{self.profile.model_backend.model_id} fallback)",
            "needs_escalation": needs_escalation,
        }

    def generate(
        self,
        question: str,
        evidence: List[LocalEvidence],
        drift_notices: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        provider = self.profile.model_backend.provider
        model_id = self.profile.model_backend.model_id

        # 1. Cohere API backend (Connected tier only — strictly blocked in air-gapped mode)
        if provider == "cohere_api":
            assert_network_allowed(self.profile, action="cohere_api_chat", target_url="https://api.cohere.com")
            api_key = os.environ.get("COHERE_API_KEY", "").strip()
            if api_key:
                try:
                    import cohere

                    co = cohere.ClientV2(api_key=api_key)
                    context_block = "\n".join(
                        f"[{i + 1}] ({e.citation_ref}) {e.text}" for i, e in enumerate(evidence)
                    )
                    resp = co.chat(
                        model=model_id,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    f"You are the North {self.profile.north_version} embedded support agent for "
                                    f"{self.profile.customer_name}. Cite sources inline as [1], [2], etc."
                                ),
                            },
                            {"role": "user", "content": f"Question: {question}\n\nLocal Sources:\n{context_block}"},
                        ],
                        temperature=0.15,
                        max_tokens=500,
                    )
                    text = "".join(
                        getattr(b, "text", "") for b in (resp.message.content or []) if getattr(b, "type", "text") == "text"
                    )
                    if text.strip():
                        return {
                            "answer": text.strip(),
                            "backend_used": f"cohere_api:{model_id}",
                            "needs_escalation": any("ERROR" in e.text for e in evidence if e.source_kind == "local_log"),
                        }
                except Exception:
                    pass
            return self._local_grounded_synthesis(question, evidence, drift_notices)

        # 2. Local open-weight model via Ollama or vLLM (Sovereign & Air-gapped)
        # Only attempt HTTP to local Ollama/vLLM when explicitly enabled via EMBEDDED_USE_LOCAL_LLM=1
        # so air-gapped tests and default demo runs make zero socket calls when no daemon is running.
        use_local_daemon = os.environ.get("EMBEDDED_USE_LOCAL_LLM", "0") == "1"
        if use_local_daemon and provider in ("ollama", "vllm"):
            base_url = (
                os.environ.get("OLLAMA_BASE_URL")
                if provider == "ollama"
                else os.environ.get("VLLM_BASE_URL")
            ) or (self.profile.model_backend.base_url or "http://127.0.0.1:11434")

            if self.profile.is_air_gapped and not _is_loopback(base_url):
                assert_network_allowed(self.profile, action=f"{provider}_chat", target_url=base_url)

            context_block = "\n".join(
                f"[{i + 1}] ({e.citation_ref}) {e.text}" for i, e in enumerate(evidence)
            )
            prompt = (
                f"You are the North {self.profile.north_version} embedded support agent. "
                f"Answer concisely using ONLY the sources below and cite them as [1], [2].\n\n"
                f"Sources:\n{context_block}\n\nQuestion: {question}"
            )
            try:
                with httpx.Client(trust_env=False, timeout=15.0) as local_client:
                    if provider == "ollama":
                        r = local_client.post(
                            f"{base_url.rstrip('/')}/api/chat",
                            json={
                                "model": os.environ.get("LOCAL_OLLAMA_MODEL", model_id),
                                "messages": [{"role": "user", "content": prompt}],
                                "stream": False,
                            },
                        )
                        if r.status_code == 200:
                            content = (r.json().get("message") or {}).get("content", "").strip()
                            if content:
                                return {
                                    "answer": content,
                                    "backend_used": f"ollama:{model_id}",
                                    "needs_escalation": any("ERROR" in e.text for e in evidence if e.source_kind == "local_log"),
                                }
                    else:
                        r = local_client.post(
                            f"{base_url.rstrip('/')}/chat/completions",
                            json={
                                "model": os.environ.get("LOCAL_VLLM_MODEL", model_id),
                                "messages": [{"role": "user", "content": prompt}],
                                "temperature": 0.15,
                            },
                        )
                        if r.status_code == 200:
                            choices = r.json().get("choices") or []
                            content = ((choices[0].get("message") or {}).get("content", "") if choices else "").strip()
                            if content:
                                return {
                                    "answer": content,
                                    "backend_used": f"vllm:{model_id}",
                                    "needs_escalation": any("ERROR" in e.text for e in evidence if e.source_kind == "local_log"),
                                }
            except Exception:
                pass

        return self._local_grounded_synthesis(question, evidence, drift_notices)
