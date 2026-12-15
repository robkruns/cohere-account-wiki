"""Model Context Protocol (MCP) stdio server for the Aldervane Therapeutics Account Wiki.

Exposes 4 tools over JSON-RPC 2.0 stdio so Devin, Claude Desktop, or a North agent
can query the cited Account Wiki as live enterprise context:
  - ask_account(question)
  - get_wiki_page(section)
  - get_deployment_brief()
  - get_friction_digest()

Run:
    python -m app.account_wiki.mcp_server
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional

from app.account_wiki.build import _load_dotenv
from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.rag import AccountWikiRAG
from app.account_wiki.wiki_builder import AccountWikiBuilder, WIKI_SECTIONS
from app.cohere_service import CohereService

SERVER_INFO = {
    "name": "cohere-account-wiki",
    "version": "1.0.0",
}
PROTOCOL_VERSION = "2024-11-05"

SECTION_IDS = [s["id"] for s in WIKI_SECTIONS]

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ask_account",
        "description": (
            "Ask a natural-language question about Aldervane Therapeutics ($2.4M ARR, North for Pharma). "
            "Runs Cohere Embed -> Qdrant -> Cohere Rerank -> Cohere Command and returns a grounded answer with citations."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "Natural-language question about the account (e.g., EU data residency, adoption blockers, FDE skills).",
                }
            },
            "required": ["question"],
        },
    },
    {
        "name": "get_wiki_page",
        "description": "Fetch a generated, cited Account Wiki page for Aldervane Therapeutics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "enum": SECTION_IDS,
                    "description": f"Wiki section ID: {', '.join(SECTION_IDS)}.",
                }
            },
            "required": ["section"],
        },
    },
    {
        "name": "get_deployment_brief",
        "description": (
            "Generate the cited Presales-to-FDE Deployment Handoff Brief (use cases, promises, "
            "architecture, stakeholders, and technical risks) in Markdown."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "get_friction_digest",
        "description": (
            "Cluster Support and Jira tickets into themes ranked by ARR at risk, "
            "framed as a weekly product evidence note."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


class AccountWikiMCPServer:
    def __init__(self, force_demo: bool = False) -> None:
        _load_dotenv()
        self.force_demo = force_demo
        self.service = CohereService()
        self.store = AccountWikiStore(service=self.service)
        self.rag = AccountWikiRAG(store=self.store, service=self.service)
        self.builder = AccountWikiBuilder(store=self.store, rag=self.rag, service=self.service)

    def _call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if name == "ask_account":
            question = str(arguments.get("question", "")).strip()
            if not question:
                raise ValueError("Missing required argument: question")
            res = self.rag.ask(question=question, force_demo=self.force_demo)
            cit_lines = [
                f"[{c['index']}] {c['title']} ({c['file']}, {c['date']}, {c['author']})"
                for c in res["citations"]
            ]
            text = f"{res['answer']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_wiki_page":
            section = str(arguments.get("section", "overview")).strip()
            if section not in SECTION_IDS:
                raise ValueError(f"Unknown section '{section}'. Choose from: {', '.join(SECTION_IDS)}")
            wiki = self.builder.build_wiki(force_demo=self.force_demo)
            page = wiki["pages"][section]
            cit_lines = [f"[{c['index']}] {c['title']} ({c['file']}, {c['date']})" for c in page["citations"]]
            text = f"# {page['title']}\n\n{page['markdown']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_deployment_brief":
            res = self.builder.generate_deployment_brief(force_demo=self.force_demo)
            cit_lines = [f"[{c['index']}] {c['title']} ({c['file']}, {c['date']})" for c in res["citations"]]
            text = f"{res['markdown']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_friction_digest":
            res = self.builder.generate_friction_digest(force_demo=self.force_demo)
            cit_lines = [f"[{c['index']}] {c['title']} ({c['file']}, {c['date']})" for c in res["citations"]]
            text = f"{res['markdown']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        raise ValueError(f"Unknown tool: {name}")

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = req.get("method")
        req_id = req.get("id")
        params = req.get("params") or {}

        # Notifications have no id and expect no response
        if req_id is None and method and method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                result: Any = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                result = self._call_tool(tool_name, tool_args)
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def serve_stdio(self) -> None:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                err = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                sys.stdout.write(json.dumps(err) + "\n")
                sys.stdout.flush()
                continue
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()


def main() -> None:
    force_demo = "--demo" in sys.argv
    server = AccountWikiMCPServer(force_demo=force_demo)
    server.serve_stdio()


if __name__ == "__main__":
    main()
