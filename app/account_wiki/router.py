"""FastAPI router for the Multi-Customer Account Wiki, Bundle Import, and Support Console (/api/account-wiki/*)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, File, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.rag import AccountWikiRAG, PRELOADED_QUESTIONS_BY_CUSTOMER
from app.account_wiki.tiers import (
    MERMAID_HYBRID_ARCHITECTURE_DIAGRAM,
    SupportCaseStore,
    build_visibility_summary,
    load_all_profiles,
)
from app.account_wiki.wiki_builder import AccountWikiBuilder
from app.cohere_service import CohereService
from embedded_agent.policy.bundle import ensure_halberd_sample_bundle, verify_signed_bundle

DEFAULT_CUSTOMER = "aldervane"


class AskAccountRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    customer: str = DEFAULT_CUSTOMER
    top_k: int = Field(default=14, ge=3, le=30)
    top_n: int = Field(default=6, ge=1, le=12)
    force_demo: bool = False


class GenerateArtifactRequest(BaseModel):
    customer: str = DEFAULT_CUSTOMER
    force_demo: bool = False
    force_rebuild: bool = False


class IngestApprovedRequest(BaseModel):
    customer_id: str
    tier: str
    approved_by: str
    provenance: str = "customer_approved"
    item: Dict[str, Any]


class OpenSupportCaseRequest(BaseModel):
    customer_id: str = DEFAULT_CUSTOMER
    origin: str = "bypass"  # bypass | escalation | bundle_import
    reporter: str = Field(..., min_length=2, max_length=120)
    subject: str = Field(..., min_length=2, max_length=300)
    description: str = Field(..., min_length=2, max_length=4000)
    severity: str = "P2"
    approved_context: Optional[Dict[str, Any]] = None


def build_account_wiki_router(
    service: CohereService,
) -> Tuple[APIRouter, AccountWikiStore, AccountWikiRAG, AccountWikiBuilder]:
    profiles = load_all_profiles()
    stores: Dict[str, AccountWikiStore] = {}
    rags: Dict[str, AccountWikiRAG] = {}
    builders: Dict[str, AccountWikiBuilder] = {}

    for cid in ("aldervane", "northgate", "halberd"):
        st = AccountWikiStore(service=service, customer_id=cid)
        rg = AccountWikiRAG(store=st, service=service)
        bd = AccountWikiBuilder(store=st, rag=rg, service=service)
        stores[cid] = st
        rags[cid] = rg
        builders[cid] = bd

    import os

    if "halberd" in profiles and os.environ.get("COHERE_READONLY_PUBLIC_KEYS") != "1":
        ensure_halberd_sample_bundle(profiles["halberd"])

    case_store = SupportCaseStore()
    router = APIRouter(prefix="/api/account-wiki", tags=["Account Wiki"])

    def _get_bundle(customer: str) -> Tuple[AccountWikiStore, AccountWikiRAG, AccountWikiBuilder]:
        cid = (customer or DEFAULT_CUSTOMER).strip().lower()
        if cid not in stores:
            raise HTTPException(status_code=404, detail=f"Unknown customer '{cid}'. Valid: {list(stores.keys())}")
        return stores[cid], rags[cid], builders[cid]

    @router.get("/customers")
    def list_customers() -> Dict[str, Any]:
        order = ["northgate", "aldervane", "halberd"]
        items: List[Dict[str, Any]] = []
        for cid in order:
            prof = profiles.get(cid)
            if not prof:
                continue
            st = stores[cid]
            items.append(build_visibility_summary(prof, st.load_ingested_items()))
        return {
            "customers": items,
            "hybrid_architecture_diagram": MERMAID_HYBRID_ARCHITECTURE_DIAGRAM,
        }

    @router.get("/status")
    def wiki_status(
        customer: str = DEFAULT_CUSTOMER,
        force_demo: bool = False,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        st, _, _ = _get_bundle(customer)
        stats = st.ensure_loaded(
            api_key=x_cohere_api_key,
            force_demo=force_demo or not service.has_live_key(x_cohere_api_key),
        )
        vis = build_visibility_summary(st.profile, st.load_ingested_items()) if st.profile else None
        return {
            **stats,
            "visibility": vis,
            "has_live_key": service.has_live_key(x_cohere_api_key),
            "preloaded_questions": PRELOADED_QUESTIONS_BY_CUSTOMER.get(st.customer_id, PRELOADED_QUESTIONS_BY_CUSTOMER[DEFAULT_CUSTOMER]),
        }

    @router.get("/pages")
    def get_all_pages(
        customer: str = DEFAULT_CUSTOMER,
        force_demo: bool = False,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        _, _, bd = _get_bundle(customer)
        return bd.build_wiki(api_key=x_cohere_api_key, force_demo=force_demo)

    @router.get("/pages/{section}")
    def get_single_page(
        section: str,
        customer: str = DEFAULT_CUSTOMER,
        force_demo: bool = False,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        _, _, bd = _get_bundle(customer)
        wiki = bd.build_wiki(api_key=x_cohere_api_key, force_demo=force_demo)
        if section not in wiki["pages"]:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown wiki section '{section}'. Valid: {list(wiki['pages'].keys())}",
            )
        return wiki["pages"][section]

    @router.get("/chunk/{chunk_id}")
    def get_source_chunk(chunk_id: str, customer: str = DEFAULT_CUSTOMER) -> Dict[str, Any]:
        st, _, _ = _get_bundle(customer)
        chunk = st.get_chunk(chunk_id)
        if not chunk:
            raise HTTPException(status_code=404, detail=f"Chunk '{chunk_id}' not found.")
        return chunk

    @router.post("/ask")
    def ask_account(
        req: AskAccountRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        _, rg, _ = _get_bundle(req.customer)
        return rg.ask(
            question=req.question,
            top_k=req.top_k,
            top_n=req.top_n,
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
        )

    @router.post("/deployment-brief")
    def deployment_brief(
        req: GenerateArtifactRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        _, _, bd = _get_bundle(req.customer)
        return bd.generate_deployment_brief(
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
        )

    @router.post("/friction-digest")
    def friction_digest(
        req: GenerateArtifactRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        _, _, bd = _get_bundle(req.customer)
        return bd.generate_friction_digest(
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
        )

    @router.post("/rebuild")
    def rebuild_wiki(
        req: GenerateArtifactRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        _, _, bd = _get_bundle(req.customer)
        return bd.build_wiki(
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
            force_rebuild=True,
        )

    @router.post("/ingest-approved")
    def ingest_approved_item(req: IngestApprovedRequest) -> Dict[str, Any]:
        st, _, _ = _get_bundle(req.customer_id)
        if st.tier == "air_gapped":
            raise HTTPException(
                status_code=403,
                detail="Air-gapped customers cannot ingest over network API. Use /api/account-wiki/import-bundle with a signed .bundle file.",
            )
        item_record = {
            **req.item,
            "approved_by": req.approved_by,
            "provenance": "auto_telemetry" if st.tier == "connected" else "customer_approved",
            "source_file": f"approved/{req.item.get('item_id', 'item')}.json",
        }
        saved = st.add_ingested_item(item_record)
        case = case_store.create_case(
            customer_id=st.customer_id,
            customer_name=st.account_name,
            tier=st.tier,
            origin="escalation",
            provenance=saved["provenance"],
            reporter=req.approved_by,
            subject=str(saved.get("title") or saved.get("item_id")),
            description=str(saved.get("summary") or ""),
            severity=str(saved.get("severity") or "P2"),
            approved_context={
                "item_id": saved.get("item_id"),
                "north_version": saved.get("north_version"),
                "redacted_log_excerpts": saved.get("redacted_log_excerpts") or [],
                "redaction_report": saved.get("redaction_report") or {},
            },
        )
        return {
            "status": "ingested",
            "customer_id": st.customer_id,
            "tier": st.tier,
            "provenance": saved["provenance"],
            "chunk_id": f"ingested-{saved.get('item_id')}",
            "case": case,
        }

    @router.get("/sample-bundle/halberd")
    def get_halberd_sample_bundle() -> Dict[str, Any]:
        prof = profiles.get("halberd")
        if not prof:
            raise HTTPException(status_code=404, detail="Halberd profile not found.")
        if os.environ.get("COHERE_READONLY_PUBLIC_KEYS") == "1":
            from embedded_agent.policy.bundle import DEFAULT_SAMPLE_BUNDLES_ROOT

            path = DEFAULT_SAMPLE_BUNDLES_ROOT / "halberd-escalation-2026-12-12.bundle"
            if not path.exists():
                raise HTTPException(
                    status_code=404,
                    detail="Halberd sample bundle not yet exported by agent-halberd.",
                )
        else:
            path = ensure_halberd_sample_bundle(prof)
        return {
            "filename": path.name,
            "bundle": json.loads(path.read_text(encoding="utf-8")),
        }

    @router.post("/import-bundle")
    async def import_air_gapped_bundle(
        request: Request,
        file: Optional[UploadFile] = File(default=None),
    ) -> Dict[str, Any]:
        if file is not None:
            raw_bytes = await file.read()
            source_name = file.filename or "uploaded.bundle"
        else:
            raw_bytes = await request.body()
            source_name = "manual-import.bundle"

        ok, payload, msg = verify_signed_bundle(raw_bytes)
        if not ok:
            raise HTTPException(status_code=400, detail=f"Bundle verification failed: {msg}")

        cid = str(payload["customer_id"])
        st, _, _ = _get_bundle(cid)
        esc = dict(payload.get("escalation") or {})
        esc.setdefault("item_id", payload.get("bundle_id", "BND-IMPORT"))
        esc["approved_by"] = payload.get("exported_by", "Customer ISSO")
        esc["provenance"] = "air_gapped_bundle"
        esc["source_file"] = f"bundles/{source_name}"
        esc["north_version"] = payload.get("north_version", esc.get("north_version", "2.3"))

        saved = st.add_ingested_item(esc)
        case = case_store.create_case(
            customer_id=st.customer_id,
            customer_name=st.account_name,
            tier=st.tier,
            origin="bundle_import",
            provenance="air_gapped_bundle",
            reporter=esc["approved_by"],
            subject=str(esc.get("title") or esc["item_id"]),
            description=str(esc.get("summary") or ""),
            severity=str(esc.get("severity") or "P2"),
            approved_context={
                "bundle_id": payload.get("bundle_id"),
                "north_version": esc["north_version"],
                "exported_at": payload.get("exported_at"),
                "verification": msg,
                "redacted_log_excerpts": esc.get("redacted_log_excerpts") or [],
                "redaction_report": esc.get("redaction_report") or {},
            },
        )
        return {
            "status": "verified_and_ingested",
            "verification_message": msg,
            "customer_id": st.customer_id,
            "tier": st.tier,
            "provenance": "air_gapped_bundle",
            "chunk_id": f"ingested-{saved.get('item_id')}",
            "bundle_id": payload.get("bundle_id"),
            "case": case,
        }

    @router.get("/cases")
    def list_support_cases(customer: Optional[str] = None) -> Dict[str, Any]:
        cases = case_store.list_cases(customer_id=customer)
        enriched = []
        for c in cases:
            cid = c["customer_id"]
            st = stores.get(cid)
            vis = build_visibility_summary(st.profile, st.load_ingested_items()) if (st and st.profile) else None
            enriched.append({**c, "visibility": vis})
        return {"cases": enriched}

    @router.post("/cases")
    def open_support_case(req: OpenSupportCaseRequest) -> Dict[str, Any]:
        st, _, _ = _get_bundle(req.customer_id)
        if st.profile and not st.profile.bypass_enabled and req.origin == "bypass":
            raise HTTPException(status_code=403, detail="Bypass is disabled for this customer.")
        prov = "human_bypass" if req.origin == "bypass" else ("auto_telemetry" if st.tier == "connected" else "customer_approved")
        case = case_store.create_case(
            customer_id=st.customer_id,
            customer_name=st.account_name,
            tier=st.tier,
            origin=req.origin,
            provenance=prov,
            reporter=req.reporter,
            subject=req.subject,
            description=req.description,
            severity=req.severity,
            approved_context=req.approved_context or {},
        )
        vis = build_visibility_summary(st.profile, st.load_ingested_items()) if st.profile else None
        return {**case, "visibility": vis}

    return router, stores[DEFAULT_CUSTOMER], rags[DEFAULT_CUSTOMER], builders[DEFAULT_CUSTOMER]
