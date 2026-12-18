"""FastAPI entrypoint for the standalone Account Wiki demo."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Optional

from fastapi import APIRouter, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles

from app.account_wiki.router import build_account_wiki_router
from app.cohere_service import CohereService
from embedded_agent.server import create_embedded_agent_app

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
STATIC_DIR = BASE_DIR / "static"
DEPLOYMENTS_DIR = REPO_ROOT / "deployments"


class _InProcessWikiClient:
    """Dispatches mounted Embedded Agent POSTs straight into the local wiki router.

    Avoids loopback HTTP calls (which would fail or deadlock single-worker Render
    deployments) while still running every Pydantic validator and air-gap check.
    """

    def __init__(self, router: APIRouter) -> None:
        self._routes: Dict[str, APIRoute] = {}
        for route in router.routes:
            if isinstance(route, APIRoute) and "POST" in (route.methods or set()):
                self._routes[route.path] = route

    def post(self, path: str, json: Optional[Dict[str, Any]] = None) -> SimpleNamespace:  # noqa: A002
        route = self._routes.get(path)
        if route is None:
            return SimpleNamespace(
                status_code=404,
                text=f"Unknown in-process route: {path}",
                json=lambda: {"detail": f"Unknown in-process route: {path}"},
            )
        try:
            body_field = route.dependant.body_params[0] if route.dependant.body_params else None
            if body_field is not None:
                model_cls = body_field.field_info.annotation
                parsed = model_cls.model_validate(json or {})
                result = route.endpoint(parsed)
            else:
                result = route.endpoint()
            return SimpleNamespace(
                status_code=200,
                text="",
                json=lambda r=result: r,
            )
        except HTTPException as exc:
            return SimpleNamespace(
                status_code=exc.status_code,
                text=str(exc.detail),
                json=lambda d=exc.detail: {"detail": d},
            )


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

_mount_agents = (
    os.environ.get("MOUNT_EMBEDDED_AGENTS", "1") != "0"
    and os.environ.get("COHERE_READONLY_PUBLIC_KEYS", "0") != "1"
)
if _mount_agents:
    _in_process_wiki_client = _InProcessWikiClient(wiki_router)
    for _customer_id in ("aldervane", "northgate", "halberd"):
        _profile_path = DEPLOYMENTS_DIR / _customer_id / "profile.yaml"
        if _profile_path.exists():
            app.mount(
                f"/agents/{_customer_id}",
                create_embedded_agent_app(
                    _profile_path,
                    cohere_http_client=_in_process_wiki_client,
                ),
            )


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def get_status(x_cohere_api_key: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    return service.get_status(override_key=x_cohere_api_key)
