"""End-to-end tests for the Aldervane Therapeutics Account Wiki & MCP Server."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.account_wiki.ingest import DEFAULT_DATA_DIR, load_and_chunk_corpus
from app.account_wiki.rag import PRELOADED_QUESTIONS
from app.main import app

client = TestClient(app)


def test_aldervane_synthetic_corpus_completeness():
    assert (DEFAULT_DATA_DIR / "crm" / "opportunity.json").exists()
    assert (DEFAULT_DATA_DIR / "presales" / "sa_discovery_notes.md").exists()
    assert (DEFAULT_DATA_DIR / "presales" / "technical_win_summary.md").exists()
    assert (DEFAULT_DATA_DIR / "usage" / "weekly_usage.csv").exists()

    slack_files = list((DEFAULT_DATA_DIR / "slack").glob("*.json"))
    assert len(slack_files) >= 3
    total_msgs = sum(len(json.loads(p.read_text(encoding="utf-8"))["messages"]) for p in slack_files)
    assert 60 <= total_msgs <= 100

    jira = json.loads((DEFAULT_DATA_DIR / "jira" / "tickets.json").read_text(encoding="utf-8"))
    assert len(jira) == 25

    support = json.loads((DEFAULT_DATA_DIR / "support" / "tickets.json").read_text(encoding="utf-8"))
    assert len(support) == 15
    open_p2s = [t for t in support if t["status"] == "Open" and t["priority"] == "P2"]
    assert len(open_p2s) == 2

    calls = list((DEFAULT_DATA_DIR / "calls").glob("*.md"))
    assert len(calls) == 3

    chunks = load_and_chunk_corpus(DEFAULT_DATA_DIR)
    assert len(chunks) >= 60


def test_account_wiki_pages_and_chunk_lookup():
    res = client.get("/api/account-wiki/pages?force_demo=true")
    assert res.status_code == 200
    data = res.json()
    assert data["account_name"] == "Aldervane Therapeutics"
    expected_sections = ["overview", "promises", "deployment", "people", "adoption", "issues", "learnings"]
    assert data["sections_order"] == expected_sections
    for sec in expected_sections:
        page = data["pages"][sec]
        assert page["markdown"]
        assert len(page["citations"]) >= 1
        # Verify clickable chunk endpoint resolves
        cid = page["citations"][0]["chunk_id"]
        cres = client.get(f"/api/account-wiki/chunk/{cid}")
        assert cres.status_code == 200
        assert cres.json()["chunk_id"] == cid

    assert len(data["structured"]["usage_series"]) == 12
    assert data["structured"]["usage_series"][-1]["total_wau"] == 210


def test_account_wiki_three_preloaded_questions():
    expected_keywords = [
        ["eu-central", "fde-108"],
        ["210", "300", "sup-1041", "sup-1044"],
        ["pubmed", "chunker", "helixbio"],
    ]
    for question, keywords in zip(PRELOADED_QUESTIONS, expected_keywords):
        res = client.post(
            "/api/account-wiki/ask",
            json={"question": question, "force_demo": True},
        )
        assert res.status_code == 200
        data = res.json()
        assert len(data["citations"]) >= 3
        lower = data["answer"].lower()
        for kw in keywords:
            assert kw in lower, f"Expected '{kw}' in answer to '{question}': {data['answer']}"


def test_deployment_brief_and_friction_digest_under_30s():
    t0 = time.perf_counter()
    b_res = client.post("/api/account-wiki/deployment-brief", json={"force_demo": True})
    assert b_res.status_code == 200
    assert (time.perf_counter() - t0) < 30.0
    brief = b_res.json()
    assert "Aldervane" in brief["markdown"]
    assert "eu-central" in brief["markdown"].lower()
    assert len(brief["citations"]) >= 3

    t1 = time.perf_counter()
    d_res = client.post("/api/account-wiki/friction-digest", json={"force_demo": True})
    assert d_res.status_code == 200
    assert (time.perf_counter() - t1) < 30.0
    digest = d_res.json()
    assert digest["total_tickets_analyzed"] == 40
    assert len(digest["clusters"]) >= 4
    assert digest["clusters"][0]["arr_at_risk_usd"] >= 2400000
    assert len(digest["citations"]) >= 3


def test_account_wiki_mcp_stdio_server():
    repo_root = Path(__file__).resolve().parent.parent
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "ask_account", "arguments": {"question": PRELOADED_QUESTIONS[0]}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_wiki_page", "arguments": {"section": "overview"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "get_deployment_brief", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "get_friction_digest", "arguments": {}},
        },
    ]
    stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"
    proc = subprocess.run(
        [sys.executable, "-m", "app.account_wiki.mcp_server", "--demo"],
        input=stdin_payload,
        text=True,
        capture_output=True,
        cwd=str(repo_root),
        timeout=30,
        check=True,
    )
    responses = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
    assert len(responses) == 6
    assert responses[0]["result"]["serverInfo"]["name"] == "cohere-account-wiki"
    tool_names = {t["name"] for t in responses[1]["result"]["tools"]}
    assert tool_names == {"ask_account", "get_wiki_page", "get_deployment_brief", "get_friction_digest"}
    for r in responses[2:]:
        assert r["result"]["isError"] is False
        assert len(r["result"]["content"][0]["text"]) > 100
