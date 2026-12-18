"""Tests for the Hybrid Support Architecture: Air-gap isolation, Redaction & Approval, Audit Log,
Ed25519 Signed Bundles, Tier Visibility, Doc-Pack Version Drift, and Bypass."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app as wiki_app
from embedded_agent.config import load_profile
from embedded_agent.docpack import DocPackIndex
from embedded_agent.policy.audit import AuditLogger
from embedded_agent.policy.network_guard import AirGapViolationError
from embedded_agent.policy.queue import ApprovalQueue
from embedded_agent.policy.redactor import PolicyRedactor
from embedded_agent.server import create_embedded_agent_app

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_air_gapped_makes_zero_outbound_network_calls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Prove that Air-gapped mode (Halberd) performs zero outbound network calls and fails closed."""

    def _forbid_network(*args, **kwargs):
        raise AssertionError(f"Air-gapped mode attempted an outbound network call: args={args} kwargs={kwargs}")

    monkeypatch.setattr(socket.socket, "connect", _forbid_network)
    monkeypatch.setattr(socket, "create_connection", _forbid_network)
    monkeypatch.setattr(httpx.Client, "request", _forbid_network)
    monkeypatch.setattr(httpx.AsyncClient, "request", _forbid_network)

    profile = load_profile(REPO_ROOT / "deployments" / "halberd" / "profile.yaml")
    assert profile.is_air_gapped
    assert profile.cohere_wiki_url is None

    agent_app = create_embedded_agent_app(profile_path=REPO_ROOT / "deployments" / "halberd" / "profile.yaml")
    client = TestClient(agent_app)

    # 1. Chat locally using versioned North 2.3 docpack + local logs (zero network calls)
    chat_resp = client.post("/api/chat", json={"question": "Why are we seeing CUDA OOM in inference.log?"})
    assert chat_resp.status_code == 200
    chat_data = chat_resp.json()
    assert chat_data["tier"] == "air_gapped"
    assert chat_data["north_version"] == "2.3"
    assert chat_data["citations"], "Expected local docpack/log citations"
    assert any(
        "local_logs/inference.log" in str(c) or "north-2.3" in str(c) or "gpu_memory_tuning" in str(c)
        for c in chat_data["citations"]
    )
    assert chat_data["drift_notices"], "North 2.3 should flag version drift against latest 2.5 docs"

    # 2. Draft escalation -> redacted before queueing
    draft_resp = client.post(
        "/api/escalations/draft",
        json={
            "title": "GPU OOM in enclave",
            "summary": "CUDA OOM on gpu-node-03.enclave.halberd.mil for PROJECT-VALKYRIE in SCIF-BLDG-4",
            "category": "signed_export_bundles",
            "severity": "P2",
        },
    )
    assert draft_resp.status_code == 200
    item = draft_resp.json()
    assert "PROJECT-VALKYRIE" not in json.dumps(item)
    assert "SCIF-BLDG-4" not in json.dumps(item)
    assert "enclave.halberd.mil" not in json.dumps(item)

    # 3. Attempting approve-and-send MUST fail closed with 403 AirGapViolationError
    send_resp = client.post(f"/api/queue/{item['item_id']}/approve", json={"actor": "ISSO"})
    assert send_resp.status_code == 403
    assert "air-gapped" in send_resp.json()["detail"].lower()

    # 4. Export signed .bundle locally (zero network calls)
    exp_resp = client.post(f"/api/queue/{item['item_id']}/export-bundle", json={"actor": "ISSO"})
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["bundle"]["algorithm"] == "ed25519"
    assert Path(exp_data["bundle_path"]).exists()

    # 5. Audit log records the export event
    audit_resp = client.get("/api/audit")
    assert audit_resp.status_code == 200
    actions = [e["action"] for e in audit_resp.json()["entries"]]
    assert "bundle_export" in actions


def test_sovereign_redaction_approval_and_audit_log(tmp_path: Path) -> None:
    """Verify policy redaction before queueing, admin edit/reject/approve, and complete audit logging."""
    profile = load_profile(REPO_ROOT / "deployments" / "aldervane" / "profile.yaml")
    assert profile.is_sovereign

    redactor = PolicyRedactor(profile.redaction_rules)
    raw_text = (
        "Contact priya.raman@aldervane.com on sp-sync-eu-01.internal.aldervane.local (10.42.18.9) "
        "with Bearer sk-secret-token-1234567890 about ALD-409-protocol in eTMF-Phase3-ONC-2026.\n"
        'Document snippet: "Confidential clinical protocol text"'
    )
    redacted = redactor.redact_text(raw_text)
    assert "priya.raman@aldervane.com" not in redacted.redacted_text
    assert "10.42.18.9" not in redacted.redacted_text
    assert "sp-sync-eu-01.internal.aldervane.local" not in redacted.redacted_text
    assert "sk-secret-token-1234567890" not in redacted.redacted_text
    assert "ALD-409-protocol" not in redacted.redacted_text
    assert "eTMF-Phase3-ONC-2026" not in redacted.redacted_text
    assert redacted.total_redactions >= 6

    audit = AuditLogger(customer_id="aldervane", state_dir=tmp_path)
    queue = ApprovalQueue(profile=profile, audit=audit, state_dir=tmp_path)

    # Draft item -> stays pending in Sovereign mode
    item1 = queue.draft_item(
        title="SharePoint 429 timeout",
        summary="Seen by tomas.becker@aldervane.com on 10.42.18.9 for ALD-409-protocol",
        severity="P2",
        category="escalations",
        log_excerpts=["2026-12-14 WARN sp-sync-eu-01.internal.aldervane.local timeout"],
    )
    assert item1["status"] == "pending_approval"
    assert "tomas.becker@aldervane.com" not in item1["payload"]["summary"]
    assert "ALD-409-protocol" not in item1["payload"]["summary"]

    # Admin edits item before decision
    edited = queue.edit_item(item1["item_id"], title="SharePoint 429 timeout (verified)", actor="Tomas Becker")
    assert edited["payload"]["title"] == "SharePoint 429 timeout (verified)"

    # Admin rejects item -> nothing sent, audit logs rejected
    rejected = queue.reject_item(item1["item_id"], actor="Tomas Becker", reason="Resolved locally")
    assert rejected["status"] == "rejected"

    # Draft second item and approve+send end-to-end to Cohere Account Wiki via TestClient
    item2 = queue.draft_item(
        title="PDF citation viewer 11.4s latency",
        summary="EU Clinical Ops seeing slow PDF render for eTMF-Phase3-ONC-2026",
        severity="P2",
        category="escalations",
        log_excerpts=[],
    )
    wiki_client = TestClient(wiki_app)
    approved = queue.approve_and_send(item2["item_id"], actor="Tomas Becker", http_client=wiki_client)
    assert approved["status"] == "sent"
    assert approved["delivery"]["cohere_response"]["status"] == "ingested"
    assert approved["delivery"]["cohere_response"]["provenance"] == "customer_approved"
    assert "eTMF-Phase3-ONC-2026" not in json.dumps(approved["payload"])

    entries = audit.list_entries()
    actions = [e["action"] for e in entries]
    assert "rejected" in actions
    assert "approved_send" in actions
    send_entry = next(e for e in entries if e["action"] == "approved_send")
    assert send_entry["sha256"] and len(send_entry["sha256"]) == 64


def test_air_gapped_bundle_export_import_and_tamper_rejection(tmp_path: Path) -> None:
    """Export signed Halberd bundle, verify Cohere Account Wiki accepts valid and rejects tampered."""
    profile = load_profile(REPO_ROOT / "deployments" / "halberd" / "profile.yaml")
    audit = AuditLogger(customer_id="halberd", state_dir=tmp_path)
    queue = ApprovalQueue(
        profile=profile,
        audit=audit,
        state_dir=tmp_path,
        exports_root=tmp_path / "exports",
    )

    item = queue.draft_item(
        title="North 2.3 GPU OOM in enclave",
        summary="Inference OOM on A100 with 8k context on gpu-node-03.enclave.halberd.mil",
        severity="P2",
        category="signed_export_bundles",
        log_excerpts=["2026-12-10 ERROR CUDA out of memory on gpu-node-03.enclave.halberd.mil"],
    )
    with pytest.raises(AirGapViolationError):
        queue.approve_and_send(item["item_id"], actor="ISSO")

    _updated, bundle_path, bundle_dict = queue.export_signed_bundle(
        item["item_id"],
        actor="Capt. Elena Vasquez",
    )
    assert bundle_path.exists()

    wiki_client = TestClient(wiki_app)

    # Valid bundle import succeeds
    ok_resp = wiki_client.post("/api/account-wiki/import-bundle", json=bundle_dict)
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["status"] == "verified_and_ingested"
    assert ok_data["provenance"] == "air_gapped_bundle"
    assert ok_data["case"]["origin"] == "bundle_import"

    # Tampered bundle MUST be rejected with 400
    tampered = json.loads(json.dumps(bundle_dict))
    tampered["payload"]["escalation"]["summary"] = "MODIFIED AFTER SIGNING"
    bad_resp = wiki_client.post("/api/account-wiki/import-bundle", json=tampered)
    assert bad_resp.status_code == 400
    assert "verification failed" in bad_resp.json()["detail"].lower()


def test_tier_visibility_and_bypass_across_all_three_customers() -> None:
    """Verify Connected, Sovereign, Air-gapped visibility enforcement and Bypass case opening."""
    client = TestClient(wiki_app)

    # Side-by-side tier comparison endpoint returns all 3 customers
    cust_resp = client.get("/api/account-wiki/customers")
    assert cust_resp.status_code == 200
    customers = {c["customer_id"]: c for c in cust_resp.json()["customers"]}
    assert set(customers.keys()) == {"northgate", "aldervane", "halberd"}
    assert customers["northgate"]["tier"] == "connected"
    assert customers["aldervane"]["tier"] == "sovereign"
    assert customers["halberd"]["tier"] == "air_gapped"

    # Connected (Northgate) has live usage series and auto_telemetry log chunks
    ng_pages = client.get("/api/account-wiki/pages?customer=northgate&force_demo=true").json()
    assert len(ng_pages["structured"]["usage_series"]) == 12
    assert ng_pages["stats"]["provenance_breakdown"].get("auto_telemetry", 0) >= 1

    # Air-gapped (Halberd) has NO usage series and rejects network /ingest-approved with 403
    hb_pages = client.get("/api/account-wiki/pages?customer=halberd&force_demo=true").json()
    assert hb_pages["structured"]["usage_series"] == []
    assert hb_pages["stats"]["provenance_breakdown"].get("auto_telemetry", 0) == 0
    forbid_resp = client.post(
        "/api/account-wiki/ingest-approved",
        json={
            "customer_id": "halberd",
            "tier": "air_gapped",
            "approved_by": "ISSO",
            "item": {"item_id": "ESC-999", "title": "Should fail"},
        },
    )
    assert forbid_resp.status_code == 403

    # Bypass path opens a support case directly for any tier
    bypass_resp = client.post(
        "/api/account-wiki/cases",
        json={
            "customer_id": "aldervane",
            "origin": "bypass",
            "reporter": "Grace Okafor",
            "subject": "Direct human support request",
            "description": "Skip AI agent and connect with Ravi Patel on SUP-1041.",
        },
    )
    assert bypass_resp.status_code == 200
    bypass_data = bypass_resp.json()
    assert bypass_data["origin"] == "bypass"
    assert bypass_data["provenance"] == "human_bypass"
    assert bypass_data["visibility"]["tier"] == "sovereign"


def test_docpack_version_drift_detection() -> None:
    """Verify older deployments (2.3, 2.4) detect doc drift against latest 2.5 docs."""
    idx_23 = DocPackIndex(REPO_ROOT / "docpacks" / "north-2.3.tar")
    idx_24 = DocPackIndex(REPO_ROOT / "docpacks" / "north-2.4.tar")
    idx_25 = DocPackIndex(REPO_ROOT / "docpacks" / "north-2.5.tar")

    drift_23 = idx_23.check_version_drift(["gpu_inference_vllm", "sharepoint_connector"])
    assert len(drift_23) >= 2
    assert any(d["installed_version"] == "2.3" and d["latest_version"] == "2.5" for d in drift_23)

    drift_24 = idx_24.check_version_drift(["sharepoint_connector"])
    assert len(drift_24) == 1
    assert drift_24[0]["installed_version"] == "2.4" and drift_24[0]["latest_version"] == "2.5"

    drift_25 = idx_25.check_version_drift(["sharepoint_connector", "gpu_inference_vllm"])
    assert drift_25 == []


def test_mounted_embedded_agents_on_main_app() -> None:
    """Single-service deployment (Render + local) mounts all 3 embedded agents under /agents/<customer>/."""
    from app.main import app as main_app

    client = TestClient(main_app)

    for cid, expected_tier in (("aldervane", "sovereign"), ("northgate", "connected"), ("halberd", "air_gapped")):
        ui_resp = client.get(f"/agents/{cid}/")
        assert ui_resp.status_code == 200
        assert "Embedded Support Agent" in ui_resp.text

        prof_resp = client.get(f"/agents/{cid}/api/profile")
        assert prof_resp.status_code == 200
        prof = prof_resp.json()
        assert prof["customer_id"] == cid
        assert prof["tier"] == expected_tier

    # Sovereign (Aldervane): draft -> approve -> delivered in-process to Account Wiki Support Console
    draft_resp = client.post(
        "/agents/aldervane/api/escalations/draft",
        json={
            "title": "Mounted sovereign escalation test",
            "summary": "Connector timeout on sharepoint-sync.aldervane.internal for grace@aldervane.com",
            "severity": "P2",
        },
    )
    assert draft_resp.status_code == 200
    draft = draft_resp.json()
    assert draft["status"] == "pending_approval"
    approve_resp = client.post(
        f"/agents/aldervane/api/queue/{draft['item_id']}/approve",
        json={"actor": "Aldervane Admin"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "sent"

    # Connected (Northgate): draft auto-syncs in-process to Account Wiki
    ng_draft = client.post(
        "/agents/northgate/api/escalations/draft",
        json={
            "title": "Mounted connected auto-sync test",
            "summary": "Confluence webhook HTTP 429 burst during policy publish.",
            "severity": "P2",
        },
    )
    assert ng_draft.status_code == 200
    assert ng_draft.json()["status"] == "sent"

    # Air-gapped (Halberd): network approve still fails closed (403); bypass stays offline
    hb_draft = client.post(
        "/agents/halberd/api/escalations/draft",
        json={
            "title": "Mounted air-gapped escalation test",
            "summary": "Local vLLM CUDA OOM on 128k PDF.",
            "severity": "P1",
        },
    )
    assert hb_draft.status_code == 200
    hb_approve = client.post(
        f"/agents/halberd/api/queue/{hb_draft.json()['item_id']}/approve",
        json={"actor": "ISSO"},
    )
    assert hb_approve.status_code == 403

    hb_bypass = client.post(
        "/agents/halberd/api/bypass",
        json={
            "reporter": "Enclave Engineer",
            "subject": "Offline bypass check",
            "description": "Verify air-gapped bypass never sends over network.",
        },
    )
    assert hb_bypass.status_code == 200
    assert hb_bypass.json()["mode"] == "air_gapped_offline"

    # Direct bypass from mounted Aldervane agent opens case in Support Console
    bp_resp = client.post(
        "/agents/aldervane/api/bypass",
        json={
            "reporter": "Grace Okafor",
            "subject": "Mounted bypass test",
            "description": "Skip AI agent from mounted /agents/aldervane/.",
        },
    )
    assert bp_resp.status_code == 200
    assert bp_resp.json()["mode"] == "direct_human_bypass"
    assert bp_resp.json()["cohere_case"]["provenance"] == "human_bypass"

