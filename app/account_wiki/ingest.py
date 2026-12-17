"""Ingest synthetic customer corpora with tier-aware policy filtering, provenance tagging, Cohere Embed, and Qdrant."""

from __future__ import annotations

import csv
import hashlib
import json
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from app.cohere_service import CohereService
from embedded_agent.config import DeploymentProfile, load_profile

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "aldervane"
DEFAULT_CACHE_DIR = REPO_ROOT / ".account_wiki_data"

DEFAULT_EMBED_MODEL = "embed-v5.0-fast"
DEFAULT_EMBED_DIM = 512
COLLECTION_NAME = "account_wiki"


@dataclass
class SourceChunk:
    chunk_id: str
    source_type: str
    file: str
    title: str
    date: str
    author: str
    text: str
    customer_id: str = "aldervane"
    tier: str = "sovereign"
    provenance: str = "cohere_internal"


def _resolve_profile_for_data_dir(data_dir: Path) -> Optional[DeploymentProfile]:
    cid = data_dir.name
    prof_path = REPO_ROOT / "deployments" / cid / "profile.yaml"
    if prof_path.exists():
        return load_profile(prof_path)
    return None


def compute_corpus_hash(data_dir: Path = DEFAULT_DATA_DIR, extra_files: Optional[List[Path]] = None) -> str:
    """Compute a deterministic SHA-256 fingerprint across all allowed corpus files."""
    h = hashlib.sha256()
    for p in sorted(data_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(data_dir).as_posix()
            # Local deployment logs only affect corpus hash when connected tier ingests them
            h.update(rel.encode("utf-8"))
            h.update(p.read_bytes())
    for ef in sorted(extra_files or []):
        if ef.exists() and ef.is_file():
            h.update(ef.name.encode("utf-8"))
            h.update(ef.read_bytes())
    return h.hexdigest()[:16]


def _split_markdown(text: str, max_chars: int = 1200) -> List[str]:
    """Split markdown into logical sections/paragraphs keeping headings attached."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: List[str] = []
    buf = ""
    for para in paragraphs:
        if buf and len(buf) + len(para) + 2 > max_chars:
            chunks.append(buf.strip())
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf.strip():
        chunks.append(buf.strip())
    return chunks or [text.strip()]


def load_and_chunk_corpus(
    data_dir: Path = DEFAULT_DATA_DIR,
    profile: Optional[DeploymentProfile] = None,
    ingested_items: Optional[List[Dict[str, Any]]] = None,
) -> List[SourceChunk]:
    """Load artifacts in data/<customer>/ strictly respecting the customer's sharing tier policy."""
    prof = profile or _resolve_profile_for_data_dir(data_dir)
    customer_id = prof.customer_id if prof else data_dir.name
    tier = prof.tier if prof else "sovereign"
    chunks: List[SourceChunk] = []

    # 1. CRM Opportunity (Cohere internal)
    crm_path = data_dir / "crm" / "opportunity.json"
    if crm_path.exists():
        opp = json.loads(crm_path.read_text(encoding="utf-8"))
        rel = crm_path.relative_to(REPO_ROOT).as_posix()
        ae_name = next((p["name"] for p in opp.get("stakeholders", {}).get("cohere", []) if "AE" in p.get("role", "")), "Account Executive")
        chunks.append(
            SourceChunk(
                chunk_id="crm-opportunity-summary",
                source_type="crm",
                file=rel,
                title=f"CRM Opportunity {opp['opportunity_id']} — {opp['account_name']}",
                date=opp.get("as_of_date", "2026-12-14"),
                author=f"{ae_name} (AE)",
                customer_id=customer_id,
                tier=tier,
                provenance="cohere_internal",
                text=(
                    f"Account: {opp['account_name']} ({opp['industry']}, ~{opp['employee_count']} employees, {opp['headquarters']}). "
                    f"Sharing Tier: {tier}. Deal: {opp['contract_term_years']}-year {opp['product']} signed {opp['signed_date']}, "
                    f"${opp['arr_usd']:,} ARR (${opp['tcv_usd']:,} TCV), renewal date {opp['renewal_date']}. "
                    f"Deployment: {opp['deployment_model']} using models {', '.join(opp['models_licensed'])} and connectors {', '.join(opp['connectors_in_scope'])}. "
                    f"Current status (Day {opp['current_day']} as of {opp['as_of_date']}): Health {opp['health_score']}, Renewal Risk {opp['renewal_risk']}. "
                    f"{opp['renewal_risk_summary']}"
                ),
            )
        )
        criteria_lines = [
            f"- {sc['id']} [{sc['status']}]: {sc['criterion']} — Evidence: {sc['current_evidence']}"
            for sc in opp.get("success_criteria", [])
        ]
        uc_lines = [
            f"- {uc['id']} {uc['name']} ({uc['department']}): {uc['current_wau']}/{uc['target_users']} WAU"
            for uc in opp.get("use_cases", [])
        ]
        chunks.append(
            SourceChunk(
                chunk_id="crm-success-criteria-and-use-cases",
                source_type="crm",
                file=rel,
                title="CRM Success Criteria & Use-Case Adoption Breakdown",
                date=opp.get("as_of_date", "2026-12-14"),
                author=f"{ae_name} (AE)",
                customer_id=customer_id,
                tier=tier,
                provenance="cohere_internal",
                text="Contractual Success Criteria:\n" + "\n".join(criteria_lines) + "\n\nUse Cases:\n" + "\n".join(uc_lines),
            )
        )
        cust_people = [f"- {p['name']} ({p['title']}, {p['role']}, {p['location']}): {p['sentiment']}" for p in opp["stakeholders"]["customer"]]
        cohere_people = [f"- {p['name']} ({p['role']})" for p in opp["stakeholders"]["cohere"]]
        chunks.append(
            SourceChunk(
                chunk_id="crm-stakeholders",
                source_type="crm",
                file=rel,
                title=f"Account Stakeholders ({opp['account_name']} & Cohere)",
                date=opp.get("as_of_date", "2026-12-14"),
                author=f"{ae_name} (AE)",
                customer_id=customer_id,
                tier=tier,
                provenance="cohere_internal",
                text="Customer Stakeholders:\n" + "\n".join(cust_people) + "\n\nCohere Team:\n" + "\n".join(cohere_people),
            )
        )

    # 2. Presales Markdown Docs (Cohere internal)
    presales_dir = data_dir / "presales"
    if presales_dir.exists():
        for md_path in sorted(presales_dir.glob("*.md")):
            rel = md_path.relative_to(REPO_ROOT).as_posix()
            raw = md_path.read_text(encoding="utf-8")
            date = "2026-09-30" if "win" in md_path.name else "2026-06-24"
            for idx, part in enumerate(_split_markdown(raw, max_chars=1100), start=1):
                chunks.append(
                    SourceChunk(
                        chunk_id=f"presales-{md_path.stem}-{idx:02d}",
                        source_type="presales",
                        file=rel,
                        title=f"Presales: {md_path.stem.replace('_', ' ').title()} (Part {idx})",
                        date=date,
                        author="Solutions Architect (SA)",
                        customer_id=customer_id,
                        tier=tier,
                        provenance="cohere_internal",
                        text=part,
                    )
                )

    # 3. Call Transcripts (Cohere internal)
    calls_dir = data_dir / "calls"
    if calls_dir.exists():
        for call_path in sorted(calls_dir.glob("*.md")):
            rel = call_path.relative_to(REPO_ROOT).as_posix()
            raw = call_path.read_text(encoding="utf-8")
            date = call_path.name[:10] if len(call_path.name) >= 10 else "2026-12-03"
            for idx, part in enumerate(_split_markdown(raw, max_chars=1100), start=1):
                chunks.append(
                    SourceChunk(
                        chunk_id=f"call-{call_path.stem}-{idx:02d}",
                        source_type="call",
                        file=rel,
                        title=f"Call Transcript: {call_path.stem.replace('_', ' ')} (Part {idx})",
                        date=date,
                        author="CSM & Stakeholders",
                        customer_id=customer_id,
                        tier=tier,
                        provenance="cohere_internal",
                        text=part,
                    )
                )

    # 4. Slack Exports (Cohere internal / shared channel)
    slack_dir = data_dir / "slack"
    if slack_dir.exists():
        for slack_path in sorted(slack_dir.glob("*.json")):
            rel = slack_path.relative_to(REPO_ROOT).as_posix()
            data = json.loads(slack_path.read_text(encoding="utf-8"))
            channel = data.get("channel", slack_path.stem)
            msgs = data.get("messages", [])
            window = 4
            for i in range(0, len(msgs), window):
                group = msgs[i : i + window]
                lines = [f"[{m['date']}] {m['author']}: {m['text']}" for m in group]
                authors = sorted({m["author"] for m in group})
                chunks.append(
                    SourceChunk(
                        chunk_id=f"slack-{slack_path.stem}-{(i // window) + 1:02d}",
                        source_type="slack",
                        file=rel,
                        title=f"Slack {channel} ({group[0]['date']} to {group[-1]['date']})",
                        date=group[-1]["date"],
                        author=", ".join(authors[:3]),
                        customer_id=customer_id,
                        tier=tier,
                        provenance="cohere_internal",
                        text=f"Channel: {channel}\n" + "\n".join(lines),
                    )
                )

    # 5. Jira Tickets (Cohere internal engineering/FDE tracking)
    jira_path = data_dir / "jira" / "tickets.json"
    if jira_path.exists():
        rel = jira_path.relative_to(REPO_ROOT).as_posix()
        for t in json.loads(jira_path.read_text(encoding="utf-8")):
            chunks.append(
                SourceChunk(
                    chunk_id=f"jira-{t['id']}",
                    source_type="jira",
                    file=rel,
                    title=f"Jira {t['id']} [{t['priority']} / {t['status']}]: {t['summary']}",
                    date=t.get("updated", t.get("created", "2026-12-14")),
                    author=t.get("assignee", "FDE Team"),
                    customer_id=customer_id,
                    tier=tier,
                    provenance="cohere_internal",
                    text=(
                        f"Jira Ticket {t['id']} ({t['type']}, Priority {t['priority']}, Status: {t['status']}, Theme: {t['theme']}). "
                        f"Assignee: {t['assignee']}. Created: {t['created']}, Updated: {t['updated']}. "
                        f"Summary: {t['summary']}. Details: {t['description']}"
                    ),
                )
            )

    # 6. Support Tickets (tier-tagged provenance)
    sup_path = data_dir / "support" / "tickets.json"
    if sup_path.exists():
        rel = sup_path.relative_to(REPO_ROOT).as_posix()
        sup_prov = "auto_telemetry" if tier == "connected" else "customer_approved"
        for s in json.loads(sup_path.read_text(encoding="utf-8")):
            linked = f" Linked Jira: {', '.join(s['linked_jira'])}." if s.get("linked_jira") else ""
            chunks.append(
                SourceChunk(
                    chunk_id=f"support-{s['id']}",
                    source_type="support",
                    file=rel,
                    title=f"Support {s['id']} [{s['priority']} / {s['status']}]: {s['summary']}",
                    date=s.get("updated", s.get("resolved", s.get("created", "2026-12-14"))),
                    author=f"{s.get('owner', 'Ravi Patel')} (reported by {s.get('reporter', 'Customer')})",
                    customer_id=customer_id,
                    tier=tier,
                    provenance=sup_prov,
                    text=(
                        f"Support Ticket {s['id']} (Priority {s['priority']}, Status: {s['status']}, Theme: {s['theme']}). "
                        f"Reporter: {s['reporter']}, Owner: {s['owner']}, Created: {s['created']}.{linked} "
                        f"Summary: {s['summary']}. Details: {s['details']}"
                    ),
                )
            )

    # 7. Usage CSV — STRICTLY gated by tier policy! Air-gapped customers never stream usage telemetry.
    csv_path = data_dir / "usage" / "weekly_usage.csv"
    if csv_path.exists() and tier != "air_gapped":
        rel = csv_path.relative_to(REPO_ROOT).as_posix()
        with csv_path.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if rows:
            latest = rows[-1]
            table_lines = [
                f"{r['week']} ({r['week_start']}, Day {r['day_of_deployment']}): Total WAU={r['total_wau']}/{r['target_wau']} "
                f"(UC1={r['lit_review_wau']}, UC2={r['protocol_qa_wau']}, UC3={r['comp_briefs_wau']}), "
                f"Agent Runs={r['agent_runs']}, Tokens={r['tokens_millions']}M"
                for r in rows
            ]
            usage_prov = "auto_telemetry" if tier == "connected" else "customer_approved"
            acct_label = prof.customer_name if prof else customer_id.title()
            chunks.append(
                SourceChunk(
                    chunk_id="usage-weekly-adoption-summary",
                    source_type="usage",
                    file=rel,
                    title=f"Weekly Usage Metrics (W01–{latest['week']}, Day {latest['day_of_deployment']})",
                    date=latest["week_start"],
                    author="North Telemetry Export" if tier == "connected" else "Approved Executive Health Summary",
                    customer_id=customer_id,
                    tier=tier,
                    provenance=usage_prov,
                    text=(
                        f"{acct_label} 12-week adoption trend as of Day {latest['day_of_deployment']} ({latest['week_start']}): "
                        f"Current WAU is {latest['total_wau']} vs {latest['target_wau']} Day-90 target.\n\n" + "\n".join(table_lines)
                    ),
                )
            )

    # 8. FDE Custom Repo Files (Cohere internal)
    fde_dir = data_dir / "fde_repo"
    if fde_dir.exists():
        for fde_path in sorted(fde_dir.iterdir()):
            if fde_path.is_file():
                rel = fde_path.relative_to(REPO_ROOT).as_posix()
                raw = fde_path.read_text(encoding="utf-8")
                chunks.append(
                    SourceChunk(
                        chunk_id=f"fde-{fde_path.stem}",
                        source_type="fde_repo",
                        file=rel,
                        title=f"FDE Custom Code: {fde_path.name}",
                        date="2026-12-11",
                        author="FDE Lead",
                        customer_id=customer_id,
                        tier=tier,
                        provenance="cohere_internal",
                        text=raw[:2400],
                    )
                )

    # 9. Deployment Local Logs — ONLY auto-ingested for Connected tier (with profile redaction applied)!
    # Sovereign and Air-gapped local_logs NEVER cross into Cohere's Account Wiki automatically.
    logs_dir = data_dir / "deployment" / "local_logs"
    if logs_dir.exists() and tier == "connected":
        from embedded_agent.policy.redactor import PolicyRedactor

        redactor = PolicyRedactor(profile.redaction_rules) if profile else None
        for log_path in sorted(logs_dir.glob("*.log")):
            rel = log_path.relative_to(REPO_ROOT).as_posix()
            raw = log_path.read_text(encoding="utf-8").strip()
            if raw:
                cleaned = redactor.redact_text(raw).redacted_text if redactor else raw
                chunks.append(
                    SourceChunk(
                        chunk_id=f"log-{log_path.stem}",
                        source_type="deployment_log",
                        file=rel,
                        title=f"Auto-Synced Log: {log_path.name} (Connected Tier)",
                        date="2026-12-14",
                        author="Connected Tier Telemetry Sync",
                        customer_id=customer_id,
                        tier=tier,
                        provenance="auto_telemetry",
                        text=cleaned[:2400],
                    )
                )

    # 10. Dynamically ingested approved escalations (Sovereign) & verified .bundle imports (Air-gapped)
    for item in ingested_items or []:
        item_id = item.get("item_id", "ext-item")
        prov = item.get("provenance", "customer_approved")
        excerpts = "\n".join(item.get("redacted_log_excerpts") or [])
        chunks.append(
            SourceChunk(
                chunk_id=f"ingested-{item_id}",
                source_type="air_gapped_bundle" if prov == "air_gapped_bundle" else "approved_escalation",
                file=item.get("source_file", f"ingested/{item_id}.json"),
                title=f"[{prov}] {item.get('title', item_id)}",
                date=str(item.get("ingested_at", "2026-12-14"))[:10],
                author=item.get("approved_by", "Customer Admin"),
                customer_id=customer_id,
                tier=tier,
                provenance=prov,
                text=(
                    f"Item ID: {item_id} · Provenance: {prov} · Tier: {tier} · North Version: {item.get('north_version', 'unknown')}\n"
                    f"Title: {item.get('title', '')}\n"
                    f"Summary: {item.get('summary', '')}\n"
                    + (f"Redacted Log Excerpts:\n{excerpts}" if excerpts else "")
                ),
            )
        )

    return chunks


class AccountWikiStore:
    """Local Qdrant vector store + tier-aware metadata cache for one customer's Account Wiki."""

    def __init__(
        self,
        service: CohereService,
        data_dir: Path = DEFAULT_DATA_DIR,
        cache_dir: Path = DEFAULT_CACHE_DIR,
        customer_id: Optional[str] = None,
    ) -> None:
        self.service = service
        self.customer_id = customer_id or data_dir.name
        self.data_dir = REPO_ROOT / "data" / self.customer_id if customer_id else data_dir
        self.profile = _resolve_profile_for_data_dir(self.data_dir)
        self.tier = self.profile.tier if self.profile else "sovereign"
        self.account_name = self.profile.customer_name if self.profile else "Aldervane Therapeutics"
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ingested_dir = self.cache_dir / "ingested_items"
        self.ingested_dir.mkdir(parents=True, exist_ok=True)
        self.ingested_file = self.ingested_dir / f"{self.customer_id}.json"

        self.collection_name = f"{self.customer_id}_account_wiki"
        self.qdrant = QdrantClient(":memory:")
        self.chunks: List[SourceChunk] = []
        self.chunk_map: Dict[str, SourceChunk] = {}
        self.corpus_hash: str = ""
        self.embed_model: str = DEFAULT_EMBED_MODEL
        self.embed_mode: str = "demo"
        self.last_ingested_at: Optional[str] = None
        self.ingest_latency_ms: float = 0.0
        self._loaded: bool = False
        self._lock = threading.RLock()

    def load_ingested_items(self) -> List[Dict[str, Any]]:
        if not self.ingested_file.exists():
            return []
        try:
            return json.loads(self.ingested_file.read_text(encoding="utf-8"))
        except Exception:
            return []

    def add_ingested_item(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Persist an approved escalation or verified air-gapped bundle and refresh Qdrant."""
        with self._lock:
            items = self.load_ingested_items()
            item = dict(item)
            item.setdefault("ingested_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            # Deduplicate by item_id if re-imported
            items = [x for x in items if x.get("item_id") != item.get("item_id")]
            items.append(item)
            self.ingested_file.write_text(json.dumps(items, indent=2), encoding="utf-8")
            self.ensure_loaded(force_demo=(self.embed_mode == "demo"), force_reingest=True)
            return item

    def _populate_qdrant(self, vectors: List[List[float]]) -> None:
        with self._lock:
            dim = len(vectors[0]) if vectors else DEFAULT_EMBED_DIM
            if self.qdrant.collection_exists(self.collection_name):
                self.qdrant.delete_collection(self.collection_name)
            self.qdrant.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
            )
            points = [
                PointStruct(
                    id=idx + 1,
                    vector=vec,
                    payload=asdict(chunk),
                )
                for idx, (chunk, vec) in enumerate(zip(self.chunks, vectors))
            ]
            if points:
                self.qdrant.upsert(collection_name=self.collection_name, points=points)
            self._loaded = True

    def _store_file_for_mode(self, mode: str) -> Path:
        return self.cache_dir / f"vector_store_{self.customer_id}_{mode}.json"

    def ensure_loaded(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        force_reingest: bool = False,
    ) -> Dict[str, Any]:
        """Load cached embeddings into Qdrant, or re-ingest if corpus changed or forced."""
        with self._lock:
            current_hash = compute_corpus_hash(self.data_dir, extra_files=[self.ingested_file])
            desired_mode = "demo" if (force_demo or not self.service.has_live_key(api_key)) else "live"

            if (
                self._loaded
                and not force_reingest
                and self.corpus_hash == current_hash
                and self.embed_mode == desired_mode
            ):
                return self.get_stats()

            cache_file = self._store_file_for_mode(desired_mode)
            if not force_reingest and cache_file.exists():
                try:
                    saved = json.loads(cache_file.read_text(encoding="utf-8"))
                    if (
                        saved.get("corpus_hash") == current_hash
                        and saved.get("embed_mode") == desired_mode
                    ):
                        self.chunks = [SourceChunk(**c) for c in saved["chunks"]]
                        self.chunk_map = {c.chunk_id: c for c in self.chunks}
                        self.corpus_hash = saved["corpus_hash"]
                        self.embed_model = saved.get("embed_model", DEFAULT_EMBED_MODEL)
                        self.embed_mode = saved.get("embed_mode", "demo")
                        self.last_ingested_at = saved.get("last_ingested_at")
                        self.ingest_latency_ms = saved.get("ingest_latency_ms", 0.0)
                        self._populate_qdrant(saved["vectors"])
                        return self.get_stats()
                except Exception:
                    pass

            return self.ingest(api_key=api_key, force_demo=force_demo)

    def ingest(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        embed_model: str = DEFAULT_EMBED_MODEL,
    ) -> Dict[str, Any]:
        """Chunk allowed files for this customer, embed with Cohere Embed, and upsert into Qdrant."""
        t0 = time.perf_counter()
        self.chunks = load_and_chunk_corpus(
            self.data_dir,
            profile=self.profile,
            ingested_items=self.load_ingested_items(),
        )
        self.chunk_map = {c.chunk_id: c for c in self.chunks}
        self.corpus_hash = compute_corpus_hash(self.data_dir, extra_files=[self.ingested_file])
        self.embed_model = embed_model

        vectors: List[List[float]] = []
        mode_used = "demo"
        batch_size = 32
        for i in range(0, len(self.chunks), batch_size):
            batch = self.chunks[i : i + batch_size]
            res = self.service.embed(
                texts=[f"{c.title}\n{c.text}" for c in batch],
                model=embed_model,
                input_type="search_document",
                output_dimension=DEFAULT_EMBED_DIM,
                api_key=api_key,
                force_demo=force_demo,
            )
            vectors.extend(res["vectors"])
            mode_used = res.get("mode", "demo")

        self.embed_mode = mode_used
        self.ingest_latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        self.last_ingested_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        self._populate_qdrant(vectors)

        payload = {
            "corpus_hash": self.corpus_hash,
            "embed_model": self.embed_model,
            "embed_mode": self.embed_mode,
            "last_ingested_at": self.last_ingested_at,
            "ingest_latency_ms": self.ingest_latency_ms,
            "chunks": [asdict(c) for c in self.chunks],
            "vectors": vectors,
        }
        self._store_file_for_mode(self.embed_mode).write_text(json.dumps(payload), encoding="utf-8")
        return self.get_stats()

    def vector_search(
        self,
        query: str,
        top_k: int = 12,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> List[Dict[str, Any]]:
        """Embed query and retrieve top_k candidate chunks from Qdrant."""
        with self._lock:
            self.ensure_loaded(api_key=api_key, force_demo=force_demo)
            if not self.chunks:
                return []
            use_demo = force_demo or self.embed_mode == "demo"
            q_res = self.service.embed(
                texts=[query],
                model=self.embed_model,
                input_type="search_query",
                output_dimension=DEFAULT_EMBED_DIM,
                api_key=api_key,
                force_demo=use_demo,
            )
            q_vec = q_res["vectors"][0]
            hits = self.qdrant.query_points(
                collection_name=self.collection_name,
                query=q_vec,
                limit=min(top_k, len(self.chunks)),
            ).points
            results: List[Dict[str, Any]] = []
            for h in hits:
                p = dict(h.payload or {})
                p["vector_score"] = round(float(h.score), 4)
                results.append(p)
            return results

    def get_chunk(self, chunk_id: str) -> Optional[Dict[str, Any]]:
        self.ensure_loaded(force_demo=True)
        c = self.chunk_map.get(chunk_id)
        return asdict(c) if c else None

    def get_stats(self) -> Dict[str, Any]:
        by_type: Dict[str, int] = {}
        by_prov: Dict[str, int] = {}
        for c in self.chunks:
            by_type[c.source_type] = by_type.get(c.source_type, 0) + 1
            by_prov[c.provenance] = by_prov.get(c.provenance, 0) + 1
        return {
            "customer_id": self.customer_id,
            "account_name": self.account_name,
            "tier": self.tier,
            "corpus_hash": self.corpus_hash,
            "chunk_count": len(self.chunks),
            "source_breakdown": by_type,
            "provenance_breakdown": by_prov,
            "embed_model": self.embed_model,
            "embed_mode": self.embed_mode,
            "vector_store": "Qdrant (local embedded)",
            "last_ingested_at": self.last_ingested_at,
            "ingest_latency_ms": self.ingest_latency_ms,
        }
