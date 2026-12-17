"""Model Context Protocol (MCP) stdio server for the Multi-Customer Account Wiki.

Exposes 4 tools over JSON-RPC 2.0 stdio respecting each customer's sharing tier visibility:
  - ask_account(question, customer="aldervane")
  - get_wiki_page(section, customer="aldervane")
  - get_deployment_brief(customer="aldervane")
  - get_friction_digest(customer="aldervane")
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional, Tuple

from app.account_wiki.build import _load_dotenv
from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.rag import AccountWikiRAG
from app.account_wiki.wiki_builder import AccountWikiBuilder, WIKI_SECTIONS
from app.cohere_service import CohereService

SERVER_INFO = {
    "name": "cohere-account-wiki",
    "version": "2.0.0",
}
PROTOCOL_VERSION = "2024-11-05"

SECTION_IDS = [s["id"] for s in WIKI_SECTIONS]
CUSTOMER_IDS = ["aldervane", "northgate", "halberd"]

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "ask_account",
        "description": (
            "Ask a natural-language question about a customer account (aldervane, northgate, or halberd). "
            "Respects each customer's sharing tier visibility (Connected / Sovereign / Air-gapped) and cites provenance."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "Natural-language question about the account.",
                },
                "customer": {
                    "type": "string",
                    "enum": CUSTOMER_IDS,
                    "default": "aldervane",
                    "description": "Customer ID: aldervane (Sovereign), northgate (Connected), or halberd (Air-gapped).",
                },
            },
            "required": ["question"],
        },
    },
    {
        "name": "get_wiki_page",
        "description": "Fetch a generated, cited, tier-aware Account Wiki page for a customer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "enum": SECTION_IDS,
                    "description": f"Wiki section ID: {', '.join(SECTION_IDS)}.",
                },
                "customer": {
                    "type": "string",
                    "enum": CUSTOMER_IDS,
                    "default": "aldervane",
                },
            },
            "required": ["section"],
        },
    },
    {
        "name": "get_deployment_brief",
        "description": "Generate a cited Presales-to-FDE Deployment Handoff Brief respecting customer tier visibility.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "customer": {
                    "type": "string",
                    "enum": CUSTOMER_IDS,
                    "default": "aldervane",
                }
            },
        },
    },
    {
        "name": "get_friction_digest",
        "description": "Cluster visible Support and Jira tickets into themes ranked by ARR at risk, respecting tier visibility.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "customer": {
                    "type": "string",
                    "enum": CUSTOMER_IDS,
                    "default": "aldervane",
                }
            },
        },
    },
]


class AccountWikiMCPServer:
    def __init__(self, force_demo: bool = False) -> None:
        _load_dotenv()
        self.force_demo = force_demo
        self.service = CohereService()
        self._bundles: Dict[str, Tuple[AccountWikiStore, AccountWikiRAG, AccountWikiBuilder]] = {}

    def _get_bundle(self, customer: str) -> Tuple[AccountWikiStore, AccountWikiRAG, AccountWikiBuilder]:
        cid = (customer or "aldervane").strip().lower()
        if cid not in CUSTOMER_IDS:
            raise ValueError(f"Unknown customer '{cid}'. Choose from: {', '.join(CUSTOMER_IDS)}")
        if cid not in self._bundles:
            st = AccountWikiStore(service=self.service, customer_id=cid)
            rg = AccountWikiRAG(store=st, service=self.service)
            bd = AccountWikiBuilder(store=st, rag=rg, service=self.service)
            self._bundles[cid] = (st, rg, bd)
        return self._bundles[cid]

    def _call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        customer = str(arguments.get("customer") or "aldervane").strip().lower()
        _st, rg, bd = self._get_bundle(customer)

        if name == "ask_account":
            question = str(arguments.get("question", "")).strip()
            if not question:
                raise ValueError("Missing required argument: question")
            res = rg.ask(question=question, force_demo=self.force_demo)
            cit_lines = [
                f"[{c['index']}] {c['title']} ({c['file']}, {c['date']}, provenance={c.get('provenance')})"
                for c in res["citations"]
            ]
            header = f"[Visibility: {res.get('visibility_badge', res.get('tier'))}]\n\n"
            text = header + f"{res['answer']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_wiki_page":
            section = str(arguments.get("section", "overview")).strip()
            if section not in SECTION_IDS:
                raise ValueError(f"Unknown section '{section}'. Choose from: {', '.join(SECTION_IDS)}")
            wiki = bd.build_wiki(force_demo=self.force_demo)
            page = wiki["pages"][section]
            vis = (wiki.get("visibility") or {}).get("visibility_badge", wiki.get("tier"))
            cit_lines = [f"[{c['index']}] {c['title']} ({c['file']}, {c['date']}, provenance={c.get('provenance')})" for c in page["citations"]]
            text = f"# {page['title']} ({wiki['account_name']} — {vis})\n\n{page['markdown']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_deployment_brief":
            res = bd.generate_deployment_brief(force_demo=self.force_demo)
            cit_lines = [f"[{c['index']}] {c['title']} ({c['file']}, {c['date']})" for c in res["citations"]]
            text = f"{res['markdown']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        if name == "get_friction_digest":
            res = bd.generate_friction_digest(force_demo=self.force_demo)
            cit_lines = [f"[{c['index']}] {c['title']} ({c['file']}, {c['date']})" for c in res["citations"]]
            text = f"{res['markdown']}\n\n### Sources\n" + "\n".join(cit_lines)
            return {"content": [{"type": "text", "text": text}], "isError": False}

        raise ValueError(f"Unknown tool: {name}")

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = req.get("method")
        req_id = req.get("id")
        params = req.get("params") or {}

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
