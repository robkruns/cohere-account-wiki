"""Ingest synthetic Aldervane Therapeutics corpus, chunk with metadata, embed via Cohere, and index in Qdrant."""

from __future__ import annotations

import csv
import hashlib
import json
import threading
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from app.cohere_service import CohereService

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "aldervane"
DEFAULT_CACHE_DIR = REPO_ROOT / ".account_wiki_data"

DEFAULT_EMBED_MODEL = "embed-v5.0-fast"
DEFAULT_EMBED_DIM = 512
COLLECTION_NAME = "aldervane_account_wiki"


@dataclass
class SourceChunk:
    chunk_id: str
    source_type: str
    file: str
    title: str
    date: str
    author: str
    text: str


def compute_corpus_hash(data_dir: Path = DEFAULT_DATA_DIR) -> str:
    """Compute a deterministic SHA-256 fingerprint across all files in data/aldervane/."""
    h = hashlib.sha256()
    for p in sorted(data_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(data_dir).as_posix()
            h.update(rel.encode("utf-8"))
            h.update(p.read_bytes())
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


def load_and_chunk_corpus(data_dir: Path = DEFAULT_DATA_DIR) -> List[SourceChunk]:
    """Load every artifact in data/aldervane/ and return metadata-rich chunks."""
    chunks: List[SourceChunk] = []

    # 1. CRM Opportunity
    crm_path = data_dir / "crm" / "opportunity.json"
    if crm_path.exists():
        opp = json.loads(crm_path.read_text(encoding="utf-8"))
        rel = crm_path.relative_to(REPO_ROOT).as_posix()
        chunks.append(
            SourceChunk(
                chunk_id="crm-opportunity-summary",
                source_type="crm",
                file=rel,
                title=f"CRM Opportunity {opp['opportunity_id']} — {opp['account_name']}",
                date=opp.get("as_of_date", "2026-12-14"),
                author="Marcus Vance (AE)",
                text=(
                    f"Account: {opp['account_name']} ({opp['industry']}, ~{opp['employee_count']} employees, {opp['headquarters']}). "
                    f"Deal: {opp['contract_term_years']}-year {opp['product']} signed {opp['signed_date']}, "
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
                author="Marcus Vance (AE)",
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
                title="Account Stakeholders (Aldervane & Cohere)",
                date=opp.get("as_of_date", "2026-12-14"),
                author="Marcus Vance (AE)",
                text="Customer Stakeholders:\n" + "\n".join(cust_people) + "\n\nCohere Team:\n" + "\n".join(cohere_people),
            )
        )

    # 2. Presales Markdown Docs
    for md_path in sorted((data_dir / "presales").glob("*.md")):
        rel = md_path.relative_to(REPO_ROOT).as_posix()
        raw = md_path.read_text(encoding="utf-8")
        date = "2026-09-30" if "win" in md_path.name else "2026-06-24"
        author = "Elena Rostova (SA)"
        for idx, part in enumerate(_split_markdown(raw, max_chars=1100), start=1):
            chunks.append(
                SourceChunk(
                    chunk_id=f"presales-{md_path.stem}-{idx:02d}",
                    source_type="presales",
                    file=rel,
                    title=f"Presales: {md_path.stem.replace('_', ' ').title()} (Part {idx})",
                    date=date,
                    author=author,
                    text=part,
                )
            )

    # 3. Call Transcripts
    for call_path in sorted((data_dir / "calls").glob("*.md")):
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
                    author="Hannah Lin (CSM) & Stakeholders",
                    text=part,
                )
            )

    # 4. Slack Exports (grouped in windows of 4 messages for rich conversational context)
    for slack_path in sorted((data_dir / "slack").glob("*.json")):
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
                    text=f"Channel: {channel}\n" + "\n".join(lines),
                )
            )

    # 5. Jira Tickets (1 chunk per ticket for crisp ticket-level citations)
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
                    text=(
                        f"Jira Ticket {t['id']} ({t['type']}, Priority {t['priority']}, Status: {t['status']}, Theme: {t['theme']}). "
                        f"Assignee: {t['assignee']}. Created: {t['created']}, Updated: {t['updated']}. "
                        f"Summary: {t['summary']}. Details: {t['description']}"
                    ),
                )
            )

    # 6. Support Tickets (1 chunk per ticket)
    sup_path = data_dir / "support" / "tickets.json"
    if sup_path.exists():
        rel = sup_path.relative_to(REPO_ROOT).as_posix()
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
                    text=(
                        f"Support Ticket {s['id']} (Priority {s['priority']}, Status: {s['status']}, Theme: {s['theme']}). "
                        f"Reporter: {s['reporter']}, Owner: {s['owner']}, Created: {s['created']}.{linked} "
                        f"Summary: {s['summary']}. Details: {s['details']}"
                    ),
                )
            )

    # 7. Usage CSV (summary chunk + trend chunk)
    csv_path = data_dir / "usage" / "weekly_usage.csv"
    if csv_path.exists():
        rel = csv_path.relative_to(REPO_ROOT).as_posix()
        with csv_path.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if rows:
            latest = rows[-1]
            table_lines = [
                f"{r['week']} ({r['week_start']}, Day {r['day_of_deployment']}): Total WAU={r['total_wau']}/{r['target_wau']} "
                f"(Lit Review={r['lit_review_wau']}, Protocol Q&A={r['protocol_qa_wau']}, Comp Briefs={r['comp_briefs_wau']}), "
                f"Agent Runs={r['agent_runs']}, Tokens={r['tokens_millions']}M"
                for r in rows
            ]
            chunks.append(
                SourceChunk(
                    chunk_id="usage-weekly-adoption-summary",
                    source_type="usage",
                    file=rel,
                    title=f"Weekly Usage Metrics (W01–{latest['week']}, Day {latest['day_of_deployment']})",
                    date=latest["week_start"],
                    author="North 2 Telemetry Export",
                    text=(
                        f"Aldervane 12-week adoption trend as of Day {latest['day_of_deployment']} ({latest['week_start']}): "
                        f"Current WAU is {latest['total_wau']} vs {latest['target_wau']} Day-90 target (90 users behind). "
                        f"Breakdown: Literature Review {latest['lit_review_wau']}/140, Clinical Protocol Q&A {latest['protocol_qa_wau']}/110 (stalled since W09), "
                        f"Competitive Briefs {latest['comp_briefs_wau']}/50.\n\n" + "\n".join(table_lines)
                    ),
                )
            )

    # 8. FDE Custom Repo Files
    for fde_path in sorted((data_dir / "fde_repo").iterdir()):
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
                    author="Devon Park (FDE Lead)",
                    text=raw[:2400],
                )
            )

    return chunks


class AccountWikiStore:
    """Local Qdrant vector store + metadata cache for the Aldervane Account Wiki."""

    def __init__(
        self,
        service: CohereService,
        data_dir: Path = DEFAULT_DATA_DIR,
        cache_dir: Path = DEFAULT_CACHE_DIR,
    ) -> None:
        self.service = service
        self.data_dir = data_dir
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.store_file = self.cache_dir / "vector_store.json"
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

    def _populate_qdrant(self, vectors: List[List[float]]) -> None:
        with self._lock:
            dim = len(vectors[0]) if vectors else DEFAULT_EMBED_DIM
            if self.qdrant.collection_exists(COLLECTION_NAME):
                self.qdrant.delete_collection(COLLECTION_NAME)
            self.qdrant.create_collection(
                collection_name=COLLECTION_NAME,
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
            self.qdrant.upsert(collection_name=COLLECTION_NAME, points=points)
            self._loaded = True

    def _store_file_for_mode(self, mode: str) -> Path:
        return self.cache_dir / f"vector_store_{mode}.json"

    def ensure_loaded(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        force_reingest: bool = False,
    ) -> Dict[str, Any]:
        """Load cached embeddings into Qdrant, or re-ingest if corpus changed or forced."""
        with self._lock:
            current_hash = compute_corpus_hash(self.data_dir)
            desired_mode = "demo" if (force_demo or not self.service.has_live_key(api_key)) else "live"

            # Fast path: already loaded in memory with matching hash and exact mode
            if (
                self._loaded
                and not force_reingest
                and self.corpus_hash == current_hash
                and self.embed_mode == desired_mode
            ):
                return self.get_stats()

            # Disk cache path: reuse persisted embeddings if corpus hash and mode match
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

            # Full ingest & Cohere Embed
            return self.ingest(api_key=api_key, force_demo=force_demo)

    def ingest(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        embed_model: str = DEFAULT_EMBED_MODEL,
    ) -> Dict[str, Any]:
        """Chunk all files in data/aldervane/, embed with Cohere Embed, and upsert into Qdrant."""
        t0 = time.perf_counter()
        self.chunks = load_and_chunk_corpus(self.data_dir)
        self.chunk_map = {c.chunk_id: c for c in self.chunks}
        self.corpus_hash = compute_corpus_hash(self.data_dir)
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

        # Persist to disk cache so CLI, FastAPI, and MCP server share the exact same index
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
            # Match query embedding mode to the indexed vector mode so vector spaces align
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
                collection_name=COLLECTION_NAME,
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
        for c in self.chunks:
            by_type[c.source_type] = by_type.get(c.source_type, 0) + 1
        return {
            "account_name": "Aldervane Therapeutics",
            "corpus_hash": self.corpus_hash,
            "chunk_count": len(self.chunks),
            "source_breakdown": by_type,
            "embed_model": self.embed_model,
            "embed_mode": self.embed_mode,
            "vector_store": "Qdrant (local embedded)",
            "last_ingested_at": self.last_ingested_at,
            "ingest_latency_ms": self.ingest_latency_ms,
        }
