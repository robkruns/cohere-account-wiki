"""FastAPI entrypoint for the standalone Account Wiki demo."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.account_wiki.router import build_account_wiki_router
from app.cohere_service import CohereService

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


def _load_dotenv() -> None:
    env_path = BASE_DIR.parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


_load_dotenv()

app = FastAPI(
    title="Account Wiki — DeepWiki for Customer Accounts",
    description="AI-generated, cited Account Wiki & MCP server powered by Cohere Embed, Rerank, and Command.",
    version="1.0.0",
)

service = CohereService()
wiki_router, wiki_store, wiki_rag, wiki_builder = build_account_wiki_router(service)
app.include_router(wiki_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def get_status(x_cohere_api_key: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    return service.get_status(override_key=x_cohere_api_key)
