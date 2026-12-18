"""Standalone FastAPI server for the Embedded Support Agent.

Runs identically for Connected, Sovereign (default), and Air-gapped deployments.
Select the deployment via `PROFILE_PATH` env var (e.g. `deployments/aldervane/profile.yaml`).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from embedded_agent.config import DeploymentProfile, load_profile
from embedded_agent.llm import PluggableModelBackend
from embedded_agent.policy.audit import AuditLogger
from embedded_agent.policy.bundle import (
    DEFAULT_EXPORTS_ROOT,
    DEFAULT_KEYS_ROOT,
    DEFAULT_SAMPLE_BUNDLES_ROOT,
    ensure_halberd_sample_bundle,
)
from embedded_agent.policy.network_guard import AirGapViolationError, assert_network_allowed
from embedded_agent.policy.queue import ApprovalQueue
from embedded_agent.retrieval import LocalRetriever

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)


class DraftEscalationRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=1200)
    summary: str = Field(..., min_length=2, max_length=4000)
    category: Optional[str] = None
    severity: str = "P2"
    log_excerpts: List[str] = Field(default_factory=list)
    question: str = ""
    agent_answer: str = ""


class EditQueueItemRequest(BaseModel):
    title: Optional[str] = None
    summary: Optional[str] = None
    redacted_log_excerpts: Optional[List[str]] = None
    actor: str = "Customer Admin"


class ApproveRequest(BaseModel):
    actor: Optional[str] = None


class RejectRequest(BaseModel):
    actor: Optional[str] = None
    reason: str = ""


class BypassCaseRequest(BaseModel):
    reporter: str = Field(..., min_length=2, max_length=120)
    subject: str = Field(..., min_length=2, max_length=300)
    description: str = Field(..., min_length=2, max_length=4000)
    severity: str = "P2"


def create_embedded_agent_app(
    profile_path: str | Path,
    *,
    state_dir: Optional[Path] = None,
    keys_root: Path = DEFAULT_KEYS_ROOT,
    exports_root: Path = DEFAULT_EXPORTS_ROOT,
    cohere_http_client: Optional[Any] = None,
) -> FastAPI:
    profile: DeploymentProfile = load_profile(profile_path)
    retriever = LocalRetriever(profile)
    llm = PluggableModelBackend(profile)
    audit = AuditLogger(profile.customer_id, state_dir=state_dir)
    queue = ApprovalQueue(
        profile=profile,
        audit=audit,
        state_dir=state_dir,
        keys_root=keys_root,
        exports_root=exports_root,
    )

    if profile.customer_id == "halberd":
        ensure_halberd_sample_bundle(profile, keys_root=keys_root, exports_root=DEFAULT_SAMPLE_BUNDLES_ROOT)

    agent_app = FastAPI(
        title=f"North Embedded Support Agent — {profile.customer_name}",
        version="2.0.0",
    )
    # Expose components on app.state for tests
    agent_app.state.profile = profile
    agent_app.state.retriever = retriever
    agent_app.state.llm = llm
    agent_app.state.audit = audit
    agent_app.state.queue = queue

    @agent_app.get("/", include_in_schema=False)
    def serve_ui() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @agent_app.get("/api/profile")
    def get_profile() -> Dict[str, Any]:
        preset_questions = [
            f"Why is SharePoint sync failing on North {profile.north_version}?"
            if profile.customer_id == "aldervane"
            else (
                "Why are Confluence webhooks returning HTTP 429 during policy publish?"
                if profile.customer_id == "northgate"
                else "Why did local vLLM hit CUDA out of memory on 128k spec PDFs?"
            ),
            "How does PDF citation rendering work in our installed North version?",
            "What data can leave our environment under this deployment profile?",
        ]
        return {
            **profile.to_summary_dict(),
            "cohere_wiki_url": profile.cohere_wiki_url,
            "redaction_rules": {
                "redact_names": profile.redaction_rules.redact_names,
                "redact_emails": profile.redaction_rules.redact_emails,
                "redact_hostnames": profile.redaction_rules.redact_hostnames,
                "redact_document_contents": profile.redaction_rules.redact_document_contents,
                "redact_ip_addresses": profile.redaction_rules.redact_ip_addresses,
                "redact_tokens": profile.redaction_rules.redact_tokens,
                "custom_terms": profile.redaction_rules.custom_terms,
            },
            "preset_questions": preset_questions,
            "latest_docpack_version": retriever.docpack.latest_manifest.get("version", "2.5"),
        }

    @agent_app.post("/api/chat")
    def chat(req: ChatRequest) -> Dict[str, Any]:
        ret = retriever.retrieve(req.question)
        gen = llm.generate(req.question, ret["evidence"], ret["drift_notices"])
        citations = [
            {
                "index": idx + 1,
                **ev.to_dict(),
            }
            for idx, ev in enumerate(ret["evidence"])
        ]
        return {
            "customer_id": profile.customer_id,
            "tier": profile.tier,
            "question": req.question,
            "answer": gen["answer"],
            "backend_used": gen["backend_used"],
            "needs_escalation": gen["needs_escalation"],
            "north_version": ret["north_version"],
            "latest_version": ret["latest_version"],
            "drift_notices": ret["drift_notices"],
            "citations": citations,
            "log_excerpts": ret["log_lines"],
        }

    @agent_app.post("/api/escalations/draft")
    def draft_escalation(req: DraftEscalationRequest) -> Dict[str, Any]:
        default_cat = profile.allowed_data_categories[0] if profile.allowed_data_categories else "escalations"
        try:
            item = queue.draft_item(
                title=req.title,
                summary=req.summary,
                category=req.category or default_cat,
                severity=req.severity,
                log_excerpts=req.log_excerpts,
                question=req.question,
                agent_answer=req.agent_answer,
                auto_send_if_connected=True,
                http_client=cohere_http_client,
            )
            return item
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @agent_app.get("/api/queue")
    def list_queue() -> Dict[str, Any]:
        return {
            "customer_id": profile.customer_id,
            "tier": profile.tier,
            "approver_role": profile.approver_role,
            "items": queue.list_items(),
        }

    @agent_app.put("/api/queue/{item_id}")
    def edit_queue_item(item_id: str, req: EditQueueItemRequest) -> Dict[str, Any]:
        try:
            return queue.edit_item(
                item_id,
                title=req.title,
                summary=req.summary,
                redacted_log_excerpts=req.redacted_log_excerpts,
                actor=req.actor,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @agent_app.post("/api/queue/{item_id}/approve")
    def approve_queue_item(item_id: str, req: ApproveRequest) -> Dict[str, Any]:
        try:
            return queue.approve_and_send(
                item_id,
                actor=req.actor,
                http_client=cohere_http_client,
            )
        except (AirGapViolationError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc))

    @agent_app.post("/api/queue/{item_id}/reject")
    def reject_queue_item(item_id: str, req: RejectRequest) -> Dict[str, Any]:
        try:
            return queue.reject_item(item_id, actor=req.actor, reason=req.reason)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @agent_app.post("/api/queue/{item_id}/export-bundle")
    def export_bundle(item_id: str, req: ApproveRequest) -> JSONResponse:
        try:
            item, path, signed = queue.export_signed_bundle(item_id, actor=req.actor)
            return JSONResponse(
                {
                    "item": item,
                    "bundle_filename": path.name,
                    "bundle_path": str(path),
                    "bundle": signed,
                }
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @agent_app.post("/api/bypass")
    def bypass_to_human(req: BypassCaseRequest) -> Dict[str, Any]:
        if not profile.bypass_enabled:
            raise HTTPException(status_code=403, detail="Bypass path is disabled in deployment profile.")
        if profile.is_air_gapped:
            # Air-gapped bypass cannot make outbound network calls; log locally and instruct out-of-band phone/portal
            audit.record(
                tier=profile.tier,
                action="bypass_offline_ticket_ref",
                item_id=f"BYPASS-{profile.customer_id.upper()}",
                actor=req.reporter,
                categories=["bypass"],
                redaction_count=0,
                payload_preview={"subject": req.subject, "severity": req.severity},
                destination="offline_support_hotline",
            )
            return {
                "mode": "air_gapped_offline",
                "message": (
                    "Air-gapped policy blocks outbound network calls. Contact Cohere Cleared Support "
                    "out-of-band or export a signed .bundle file for manual import."
                ),
                "cohere_case": None,
            }

        target_base = profile.cohere_wiki_url or "http://127.0.0.1:8001"
        target_url = f"{target_base.rstrip('/')}/api/account-wiki/cases"
        assert_network_allowed(profile, action="bypass_open_case", target_url=target_url)

        body = {
            "customer_id": profile.customer_id,
            "origin": "bypass",
            "reporter": req.reporter,
            "subject": req.subject,
            "description": req.description,
            "severity": req.severity,
        }
        if cohere_http_client is not None:
            resp = cohere_http_client.post("/api/account-wiki/cases", json=body)
        else:
            resp = httpx.post(target_url, json=body, timeout=10.0)
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"Failed to open bypass case: {resp.text}")
        created = resp.json()
        audit.record(
            tier=profile.tier,
            action="bypass_case",
            item_id=created.get("case_id", "BYPASS"),
            actor=req.reporter,
            categories=["bypass"],
            redaction_count=0,
            payload_preview=body,
            destination=target_url,
        )
        return {"mode": "direct_human_bypass", "cohere_case": created}

    @agent_app.get("/api/audit")
    def get_audit() -> Dict[str, Any]:
        return {
            "customer_id": profile.customer_id,
            "tier": profile.tier,
            "entries": audit.list_entries(),
        }

    return agent_app


# Default ASGI entrypoint when launched via `PROFILE_PATH=... uvicorn embedded_agent.server:app`
_DEFAULT_PROFILE = os.environ.get("PROFILE_PATH", "deployments/aldervane/profile.yaml")
app = create_embedded_agent_app(_DEFAULT_PROFILE)
