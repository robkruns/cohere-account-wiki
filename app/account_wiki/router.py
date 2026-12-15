"""FastAPI router for the Account Wiki module (/api/account-wiki/*)."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.rag import AccountWikiRAG, PRELOADED_QUESTIONS
from app.account_wiki.wiki_builder import AccountWikiBuilder
from app.cohere_service import CohereService


class AskAccountRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1000)
    top_k: int = Field(default=14, ge=3, le=30)
    top_n: int = Field(default=6, ge=1, le=12)
    force_demo: bool = False


class GenerateArtifactRequest(BaseModel):
    force_demo: bool = False
    force_rebuild: bool = False


def build_account_wiki_router(
    service: CohereService,
) -> Tuple[APIRouter, AccountWikiStore, AccountWikiRAG, AccountWikiBuilder]:
    store = AccountWikiStore(service=service)
    rag = AccountWikiRAG(store=store, service=service)
    builder = AccountWikiBuilder(store=store, rag=rag, service=service)
    router = APIRouter(prefix="/api/account-wiki", tags=["Account Wiki"])

    @router.get("/status")
    def wiki_status(
        force_demo: bool = False,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        stats = store.ensure_loaded(
            api_key=x_cohere_api_key,
            force_demo=force_demo or not service.has_live_key(x_cohere_api_key),
        )
        return {
            **stats,
            "has_live_key": service.has_live_key(x_cohere_api_key),
            "preloaded_questions": PRELOADED_QUESTIONS,
        }

    @router.get("/pages")
    def get_all_pages(
        force_demo: bool = False,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        return builder.build_wiki(api_key=x_cohere_api_key, force_demo=force_demo)

    @router.get("/pages/{section}")
    def get_single_page(
        section: str,
        force_demo: bool = False,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        wiki = builder.build_wiki(api_key=x_cohere_api_key, force_demo=force_demo)
        if section not in wiki["pages"]:
            raise HTTPException(
                status_code=404,
                detail=f"Unknown wiki section '{section}'. Valid: {list(wiki['pages'].keys())}",
            )
        return wiki["pages"][section]

    @router.get("/chunk/{chunk_id}")
    def get_source_chunk(chunk_id: str) -> Dict[str, Any]:
        chunk = store.get_chunk(chunk_id)
        if not chunk:
            raise HTTPException(status_code=404, detail=f"Chunk '{chunk_id}' not found.")
        return chunk

    @router.post("/ask")
    def ask_account(
        req: AskAccountRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        return rag.ask(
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
        return builder.generate_deployment_brief(
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
        )

    @router.post("/friction-digest")
    def friction_digest(
        req: GenerateArtifactRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        return builder.generate_friction_digest(
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
        )

    @router.post("/rebuild")
    def rebuild_wiki(
        req: GenerateArtifactRequest,
        x_cohere_api_key: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        return builder.build_wiki(
            api_key=x_cohere_api_key,
            force_demo=req.force_demo,
            force_rebuild=True,
        )

    return router, store, rag, builder
