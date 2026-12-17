"""Retrieve (Qdrant + Cohere Rerank) and Generate (Cohere Command with inline citations)."""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.tiers import build_visibility_summary
from app.cohere_service import CohereService

DEFAULT_RERANK_MODEL = "rerank-v5.0-fast"
DEFAULT_CHAT_MODEL = "command-a-03-2025"

PRELOADED_QUESTIONS_BY_CUSTOMER: Dict[str, List[str]] = {
    "aldervane": [
        "What did we promise Aldervane on EU data residency?",
        "Why is adoption behind target?",
        "What custom work has the FDE built, and is it reusable?",
    ],
    "northgate": [
        "What is Northgate Mutual's current adoption trend on Model Vault?",
        "What is causing open ticket SUP-2018?",
        "What data flows automatically to Cohere under Northgate's Connected tier?",
    ],
    "halberd": [
        "What can Cohere see for Halberd Defense Systems in Air-gapped tier?",
        "Are there any imported signed escalation bundles for Halberd?",
        "What security criteria were verified for Halberd's SCIF enclave?",
    ],
}

PRELOADED_QUESTIONS: List[str] = PRELOADED_QUESTIONS_BY_CUSTOMER["aldervane"]

SYSTEM_PROMPT = (
    "You are the Account Wiki assistant for Aldervane Therapeutics ($2.4M ARR, North for Pharma). "
    "Answer strictly from the provided source documents. Be concise, executive-ready, and specific "
    "(include dates, ticket IDs, stakeholder names, and metrics when present). "
    "Cite supporting sources inline using bracketed numbers like [1], [2] corresponding to the "
    "document order provided, or rely on Cohere native citations."
)


def _inject_inline_markers(answer: str, native_citations: List[Dict[str, Any]], doc_index_by_id: Dict[str, int]) -> str:
    """If Command returned native citations without [1] markers in text, inject clickable [n] markers."""
    if re.search(r"\[\d+\]", answer):
        return answer
    if not native_citations:
        return answer

    # Insert markers from end to start so character offsets stay valid
    inserts: List[tuple[int, str]] = []
    for cit in native_citations:
        end = cit.get("end")
        if not isinstance(end, int) or end < 0 or end > len(answer):
            continue
        nums: List[int] = []
        for src in cit.get("sources") or []:
            sid = str(src.get("id") or "")
            if sid in doc_index_by_id:
                n = doc_index_by_id[sid]
                if n not in nums:
                    nums.append(n)
            elif sid.startswith("doc_"):
                try:
                    n = int(sid.split("_", 1)[1]) + 1
                    if n not in nums:
                        nums.append(n)
                except ValueError:
                    pass
        if nums:
            marker = "".join(f"[{n}]" for n in sorted(nums))
            inserts.append((end, f" {marker}"))

    # Deduplicate same position
    by_pos: Dict[int, str] = {}
    for pos, m in inserts:
        by_pos[pos] = by_pos.get(pos, "") + m
    out = answer
    for pos in sorted(by_pos.keys(), reverse=True):
        out = out[:pos] + by_pos[pos] + out[pos:]
    return out


def _demo_synthesize_answer(question: str, sources: List[Dict[str, Any]], customer_id: str = "aldervane") -> str:
    """Build a crisp, accurate, inline-cited answer from the top reranked chunks in Demo mode."""
    q = question.lower()

    def _ref(match_fn) -> str:
        for idx, s in enumerate(sources, start=1):
            if match_fn(s):
                return f" [{idx}]"
        return ""

    if customer_id == "aldervane" and "eu" in q and ("residency" in q or "data" in q or "promise" in q):
        r1 = _ref(lambda s: "presales" in s["source_type"] or "eu-central" in s["text"].lower())
        r2 = _ref(lambda s: "FDE-108" in s["chunk_id"] or "FDE-108" in s["text"])
        r3 = _ref(lambda s: "crm" in s["source_type"] or "call" in s["source_type"])
        return (
            f"We contractually promised Aldervane (in the Mutual Success Plan and Schedule C DPA) that **all EU clinical and R&D data never leaves the `eu-central` region (`eu-central-1` Frankfurt)**{r1}. "
            f"Specifically, North 2 (`command-a-03-2025`, `embed-v5.0-fast`, `rerank-v5.0-fast`) runs inside Aldervane's isolated private AWS VPC in `eu-central-1` with **zero cross-region routing, zero external telemetry egress, and zero model training on customer data**{r1}{r3}.\n\n"
            f"**Current status: On Track.** On October 28, 2026, Devon Park completed a 72-hour VPC Flow Logs & packet-capture egress audit (`FDE-108`) confirming zero bytes exited `eu-central-1`, formally signed off by Tomas Becker and Aldervane's EU DPO{r2}."
        )

    if customer_id == "aldervane" and (
        "adoption" in q
        or "wau" in q
        or ("behind" in q and ("target" in q or "300" in q))
        or (("300" in q or "day-90" in q or "day 90" in q) and "target" in q)
    ):
        r_usage = _ref(lambda s: s["source_type"] == "usage" or "210" in s["text"])
        r_sp = _ref(lambda s: "SUP-1041" in s["text"])
        r_pdf = _ref(lambda s: "SUP-1044" in s["text"])
        r_qbr = _ref(lambda s: s["source_type"] in ("call", "slack") and ("198" in s["text"] or "45" in s["text"]))
        return (
            f"As of Day 75 (2026-12-14), Aldervane is at **210 WAU vs the 300 WAU Day-90 target** (90 users short with 15 days left){r_usage}. "
            f"While R&D Literature Review (118/140) and Corporate Strategy (40/50) are strong, **Clinical Operations is stalled at 52/110 WAU** due to three specific blockers{r_usage}{r_qbr}:\n\n"
            f"1. **Open P2 `SUP-1041` / `ENG-4812` (SharePoint connector timeout):** Incremental sync times out at 900s on the 48,000-file EU eTMF library in `eu-central-1`, leaving ~19,000 clinical docs unindexed{r_sp}.\n"
            f"2. **Open P2 `SUP-1044` / `ENG-4839` (Slow PDF citation rendering):** Clicking inline citations on 200–260 page Phase III protocol PDFs freezes the browser for 11–18 seconds, causing coordinators to abandon the tool during site calls{r_pdf}.\n"
            f"3. **Delayed EU Entra ID SSO rollout (`FDE-120`):** Tomas Becker is holding back the remaining 45 Munich/Basel Clinical Ops licenses until both P2 fixes ship (ETAs: Dec 18 & Dec 20){r_qbr}."
        )

    if customer_id == "aldervane" and ("custom" in q or "fde" in q or "reusable" in q or "pubmed" in q or "chunker" in q):
        r_readme = _ref(lambda s: s["source_type"] == "fde_repo")
        r_pm = _ref(lambda s: "FDE-112" in s["text"] or "pubmed" in s["chunk_id"])
        r_ch = _ref(lambda s: "FDE-116" in s["text"] or "chunker" in s["chunk_id"])
        r_prod = _ref(lambda s: "PROD-312" in s["text"] or "HelixBio" in s["text"])
        return (
            f"FDE Lead Devon Park built **two custom pharma extensions** in `data/aldervane/fde_repo/`{r_readme}:\n\n"
            f"1. **Incremental PubMed / PMC Ingestion Skill (`FDE-112`, `pubmed_ingestion_skill.py`):** Fetches oncology/immunology abstracts & XML via MeSH queries into North 2 Libraries inside the private VPC — directly enabling the **54% literature review time reduction** (18.0h -> 8.2h){r_pm}.\n"
            f"2. **ICH E6(R2) Clinical Protocol-Section Chunker (`FDE-116`, `protocol_section_chunker.py`):** Preserves clinical protocol headings, inclusion/exclusion criteria, and dosing tables intact, lifting blinded protocol citation precision from **71% to 94%**{r_ch}.\n\n"
            f"**High Reusability:** Two other biopharma customers (**HelixBio**, $1.9M ARR, and **Vireon Pharma**, $1.8M ARR) have requested both components. FDE filed **`PROD-312` and `PROD-315`** to promote them into core **North for Pharma** (covering **$6.1M combined Pharma ARR**){r_prod}."
        )

    # General grounded fallback from top reranked chunks (respects tier provenance)
    bullets = []
    for idx, s in enumerate(sources[:4], start=1):
        snippet = " ".join(s["text"].split())[:220]
        prov = s.get("provenance", "cohere_internal")
        bullets.append(f"- **{s['title']}** ({s['date']}, `{prov}`): {snippet}... [{idx}]")
    return f"Based on the {customer_id.title()} Account Wiki sources:\n\n" + "\n".join(bullets)


class AccountWikiRAG:
    """End-to-end Cohere Embed -> Qdrant -> Cohere Rerank -> Cohere Command (cited) pipeline."""

    def __init__(self, store: AccountWikiStore, service: CohereService) -> None:
        self.store = store
        self.service = service

    def retrieve(
        self,
        question: str,
        top_k: int = 14,
        top_n: int = 6,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        rerank_model: str = DEFAULT_RERANK_MODEL,
    ) -> Dict[str, Any]:
        candidates = self.store.vector_search(
            query=question,
            top_k=top_k,
            api_key=api_key,
            force_demo=force_demo,
        )
        if not candidates:
            return {"candidates": [], "reranked": [], "rerank_mode": "demo"}

        try:
            rerank_res = self.service.rerank(
                query=question,
                documents=[f"{c['title']} ({c['date']}, {c['author']}): {c['text']}" for c in candidates],
                model=rerank_model,
                top_n=min(top_n, len(candidates)),
                enable_spans=True,
                api_key=api_key,
                force_demo=force_demo,
            )
        except Exception:
            # Graceful fallback (e.g., Cohere Trial key 10 req/min rate limit) so live demos never crash
            rerank_res = self.service.rerank(
                query=question,
                documents=[f"{c['title']} ({c['date']}, {c['author']}): {c['text']}" for c in candidates],
                model=rerank_model,
                top_n=min(top_n, len(candidates)),
                enable_spans=True,
                api_key=None,
                force_demo=True,
            )
        reranked: List[Dict[str, Any]] = []
        for item in rerank_res["results"]:
            idx = item["original_index"] if "original_index" in item else item["index"]
            src = dict(candidates[idx])
            src["rerank_score"] = item["relevance_score"]
            if item.get("relevant_spans"):
                src["relevant_spans"] = item["relevant_spans"]
            reranked.append(src)
        return {
            "candidates": candidates,
            "reranked": reranked,
            "rerank_mode": rerank_res.get("mode", "demo"),
            "rerank_latency_ms": rerank_res.get("latency_ms", 0.0),
        }

    def ask(
        self,
        question: str,
        top_k: int = 14,
        top_n: int = 6,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        rerank_model: str = DEFAULT_RERANK_MODEL,
        chat_model: str = DEFAULT_CHAT_MODEL,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        ret = self.retrieve(
            question=question,
            top_k=top_k,
            top_n=top_n,
            api_key=api_key,
            force_demo=force_demo,
            rerank_model=rerank_model,
        )
        sources = ret["reranked"]
        use_live = (not force_demo) and self.service.has_live_key(api_key)

        chat_docs = [
            {
                "id": s["chunk_id"],
                "title": f"{s['title']} ({s['file']}, {s['date']})",
                "text": s["text"],
            }
            for s in sources
        ]
        doc_index_by_id = {s["chunk_id"]: idx for idx, s in enumerate(sources, start=1)}

        if use_live:
            chat_res = self.service.chat(
                prompt=question,
                model=chat_model,
                system_prompt=SYSTEM_PROMPT,
                documents=chat_docs,
                temperature=0.15,
                max_tokens=700,
                api_key=api_key,
                force_demo=False,
            )
            answer = _inject_inline_markers(
                chat_res["answer"],
                chat_res.get("citations") or [],
                doc_index_by_id,
            )
            mode = chat_res.get("mode", "live")
            native_citations = chat_res.get("citations") or []
            usage = chat_res.get("usage") or {}
        else:
            answer = _demo_synthesize_answer(question, sources, customer_id=self.store.customer_id)
            mode = "demo"
            native_citations = []
            usage = {"input_tokens": sum(len(s["text"].split()) for s in sources), "output_tokens": len(answer.split())}

        # Build citation map for every numbered source [1..N]
        citations = []
        for idx, s in enumerate(sources, start=1):
            citations.append(
                {
                    "index": idx,
                    "chunk_id": s["chunk_id"],
                    "source_type": s["source_type"],
                    "file": s["file"],
                    "title": s["title"],
                    "date": s["date"],
                    "author": s["author"],
                    "tier": s.get("tier", self.store.tier),
                    "provenance": s.get("provenance", "cohere_internal"),
                    "vector_score": s.get("vector_score"),
                    "rerank_score": s.get("rerank_score"),
                    "excerpt": s["text"][:320],
                    "text": s["text"],
                }
            )

        visibility = (
            build_visibility_summary(self.store.profile, self.store.load_ingested_items())
            if self.store.profile
            else None
        )

        return {
            "customer_id": self.store.customer_id,
            "tier": self.store.tier,
            "visibility_badge": visibility["visibility_badge"] if visibility else "",
            "question": question,
            "answer": answer,
            "mode": mode,
            "models": {
                "embed": self.store.embed_model,
                "rerank": rerank_model,
                "chat": chat_model,
            },
            "citations": citations,
            "native_citations": native_citations,
            "usage": usage,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
