"""Cohere v2 API service wrapper with seamless Live API + Demo/Mock fallback."""

from __future__ import annotations

import hashlib
import math
import os
import re
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

import cohere
import numpy as np

# Concept clusters used in Demo mode so semantic similarity & reranking behave realistically
# even when two sentences share zero exact keywords (e.g., "air-gapped" <-> "behind firewall").
_CONCEPT_GROUPS: List[List[str]] = [
    ["vpc", "air-gapped", "airgapped", "firewall", "on-prem", "on-premises", "private", "enclave", "sovereign", "residency", "egress", "exfiltration", "compliance", "regulated", "gdpr", "bank", "defense", "government"],
    ["gpu", "h100", "b200", "moe", "mixture", "experts", "parameters", "218b", "25b", "active", "throughput", "latency", "quantization", "int8", "binary", "inference", "prefill", "tco", "cost", "margins", "token", "provisioned", "fixed"],
    ["embed", "embedding", "vector", "cosine", "similarity", "matryoshka", "dimension", "search_document", "search_query", "asymmetric", "hnsw", "ann", "index", "multimodal"],
    ["rerank", "cross-encoder", "bi-encoder", "precision", "calibrated", "relevant_spans", "context focus", "yaml", "ranking", "top_n", "candidates"],
    ["north", "agent", "agents", "library", "libraries", "sharepoint", "onedrive", "google drive", "slack", "salesforce", "acl", "permissions", "mcp", "skills", "eval", "evals", "autonomy", "compass", "versioning", "automations", "mini code", "parse", "transcribe"],
    ["model vault", "vault", "encrypted", "isolated", "dedicated", "tenant", "saas", "hybrid", "bedrock", "azure", "oci", "byom", "agnostic", "routing", "lock-in", "open-weight", "apache", "aleph alpha", "opentext", "aviator", "transatlantic"],
    ["command", "citation", "citations", "grounded", "grounding", "documents", "hallucination", "chat", "rag", "retrieval"],
    ["wifi", "wi-fi", "vpn", "wireguard", "printer", "vlan", "mfa", "laptop", "gaming", "frame", "tomato", "sauce", "garlic", "basil", "cook", "simmer"],
]

EMBED_MODELS = ["embed-v5.0-fast", "embed-v5.0-pro", "embed-v4.0", "embed-english-v3.0"]
RERANK_MODELS = ["rerank-v5.0-fast", "rerank-v5.0-pro", "rerank-v3.5"]
CHAT_MODELS = ["command-a-03-2025", "command-a-plus-05-2026", "command-r7b-12-2024"]

_DIM_SUPPORTED_EMBED_MODELS = {"embed-v5.0-fast", "embed-v5.0-pro", "embed-v4.0"}
_SPANS_SUPPORTED_RERANK_MODELS = {"rerank-v5.0-fast", "rerank-v5.0-pro"}


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z0-9][a-z0-9\-\.\+]*", text.lower())


def _cosine_matrix(vectors: List[List[float]]) -> List[List[float]]:
    if not vectors:
        return []
    arr = np.array(vectors, dtype=np.float64)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1.0, norms)
    normed = arr / norms
    sim = normed @ normed.T
    return [[round(float(v), 4) for v in row] for row in sim]


def _demo_embed_vector(text: str, dim: int = 1024, input_type: str = "search_document") -> List[float]:
    """Deterministic concept + hashed token vector so Demo embeddings reflect real semantic similarity."""
    vec = np.zeros(dim, dtype=np.float64)
    lower = text.lower()
    tokens = _tokenize(text)

    # 1. Concept-cluster features in first 64 dimensions (strong semantic signal)
    for g_idx, terms in enumerate(_CONCEPT_GROUPS):
        hits = sum(1.0 for term in terms if term in lower)
        if hits > 0:
            base = (g_idx * 6) % min(dim, 64)
            weight = math.log1p(hits) * 2.4
            vec[base] += weight
            if base + 1 < dim:
                vec[base + 1] += weight * 0.75
            if base + 2 < dim:
                vec[base + 2] += weight * 0.5

    # 2. Hashed token + bigram features across remaining dimensions
    for tok in tokens:
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
        idx = 64 + (h % max(1, dim - 64))
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx % dim] += sign * 0.9

    for i in range(len(tokens) - 1):
        bg = f"{tokens[i]}_{tokens[i + 1]}"
        h = int(hashlib.md5(bg.encode("utf-8")).hexdigest(), 16)
        idx = 64 + (h % max(1, dim - 64))
        vec[idx % dim] += 0.5

    # Subtle input_type offset to reflect asymmetric space
    if input_type == "search_query":
        vec[dim - 1] += 0.05

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    return [round(float(x), 6) for x in vec]


def _demo_rerank_score(query: str, doc: str) -> Tuple[float, List[Dict[str, Any]]]:
    """Cross-encoder-like heuristic scoring + span extraction for Demo mode."""
    q_lower = query.lower()
    d_lower = doc.lower()
    stop = {"the", "a", "an", "is", "are", "to", "of", "in", "for", "and", "or", "on", "with", "how", "what", "why", "do", "does", "be", "can", "by", "as", "it", "from", "that", "this", "over"}
    q_tokens = [t for t in _tokenize(query) if t not in stop and len(t) > 1]
    d_tokens = set(_tokenize(doc))

    if not q_tokens:
        return 0.1, []

    exact_hits = sum(1 for t in q_tokens if t in d_tokens)
    exact_ratio = exact_hits / len(q_tokens)

    # Concept group alignment
    q_groups = {i for i, terms in enumerate(_CONCEPT_GROUPS) if any(t in q_lower for t in terms)}
    d_groups = {i for i, terms in enumerate(_CONCEPT_GROUPS) if any(t in d_lower for t in terms)}
    group_overlap = len(q_groups & d_groups) / max(1, len(q_groups)) if q_groups else 0.0

    # Distractor penalty (e.g. gaming laptop or cooking or guest wifi when query is about enterprise AI)
    distractor_terms = ["gaming laptop", "frame rates", "tomato sauce", "guest wi-fi", "badge-release"]
    distractor_penalty = 0.45 if (any(dt in d_lower for dt in distractor_terms) and not any(dt in q_lower for dt in distractor_terms)) else 0.0

    # Bonus for quantitative / direct answer cues when query asks "how many" or "why"
    answer_bonus = 0.0
    if "how many" in q_lower and re.search(r"\b(\d+x?\s*(h100|b200|gpu|gpus|two|2)|218b|25b)\b", d_lower):
        answer_bonus = 0.25
    elif ("why" in q_lower or "bank" in q_lower or "regulated" in q_lower) and any(w in d_lower for w in ["firewall", "encrypted", "sovereign", "air-gapped", "zero data exfiltration"]):
        answer_bonus = 0.20

    raw = (0.55 * exact_ratio) + (0.35 * group_overlap) + answer_bonus - distractor_penalty
    score = max(0.01, min(0.99, round(1.0 / (1.0 + math.exp(-4.2 * (raw - 0.32))), 4)))

    # Extract best matching sentence as a simulated relevant_span
    spans: List[Dict[str, Any]] = []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", doc) if s.strip()]
    best_sent = ""
    best_hits = 0
    for s in sentences:
        s_toks = set(_tokenize(s))
        hits = sum(1 for t in q_tokens if t in s_toks)
        if hits > best_hits:
            best_hits = hits
            best_sent = s
    if best_sent and score >= 0.25:
        start = doc.find(best_sent)
        if start >= 0:
            spans.append({"start": start, "end": start + len(best_sent), "text": best_sent})

    return score, spans


def _demo_chat_response(
    prompt: str,
    documents: Optional[List[Dict[str, str]]] = None,
    system_prompt: Optional[str] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """Generate a grounded Demo answer with real character-offset citations."""
    if not documents:
        reply = (
            "[Demo Mode — no COHERE_API_KEY active]\n\n"
            f"You asked: \"{prompt}\"\n\n"
            "In Live mode, Cohere Command generates a full response here. "
            "Try attaching Documents (or running the RAG Pipeline tab) to see grounded generation "
            "with structured inline citations, or add your COHERE_API_KEY in the top bar to switch to Live API mode."
        )
        return reply, []

    # Score sentences across provided documents to build a grounded synthesis
    scored_facts: List[Tuple[float, str, str, str]] = []
    for idx, doc in enumerate(documents):
        doc_id = doc.get("id") or f"doc_{idx}"
        doc_title = doc.get("title") or doc_id
        doc_text = doc.get("text") or ""
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", doc_text) if len(s.strip()) > 20]
        for sent in sentences:
            sc, _ = _demo_rerank_score(prompt, sent)
            scored_facts.append((sc, doc_id, doc_title, sent))

    scored_facts.sort(key=lambda x: x[0], reverse=True)
    selected = [f for f in scored_facts[:3] if f[0] >= 0.18]

    if not selected:
        return (
            "Based on the provided documents, there is not enough grounded evidence to answer that question directly. "
            "(Demo Mode — add a COHERE_API_KEY to evaluate with live Cohere Command.)",
            [],
        )

    parts: List[str] = []
    citations: List[Dict[str, Any]] = []
    cursor = 0
    prefix = "Based on the retrieved sources:\n\n"
    parts.append(prefix)
    cursor += len(prefix)

    for i, (_sc, doc_id, doc_title, sent) in enumerate(selected):
        bullet = f"- {sent}"
        start = cursor + 2  # skip "- "
        end = start + len(sent)
        citations.append(
            {
                "start": start,
                "end": end,
                "text": sent,
                "sources": [{"id": doc_id, "title": doc_title}],
            }
        )
        parts.append(bullet + ("\n" if i < len(selected) - 1 else ""))
        cursor += len(bullet) + (1 if i < len(selected) - 1 else 0)

    return "".join(parts), citations


class CohereService:
    """Unified wrapper around Cohere v2 SDK with Demo mode fallback."""

    def resolve_api_key(self, override_key: Optional[str] = None) -> Optional[str]:
        if override_key and override_key.strip():
            return override_key.strip()
        env_key = os.environ.get("COHERE_API_KEY", "").strip()
        return env_key or None

    def has_live_key(self, override_key: Optional[str] = None) -> bool:
        return bool(self.resolve_api_key(override_key))

    def get_status(self, override_key: Optional[str] = None) -> Dict[str, Any]:
        key = self.resolve_api_key(override_key)
        return {
            "has_api_key": bool(key),
            "mode": "live" if key else "demo",
            "models": {
                "embed": EMBED_MODELS,
                "rerank": RERANK_MODELS,
                "chat": CHAT_MODELS,
            },
        }

    def embed(
        self,
        texts: List[str],
        model: str = "embed-v5.0-fast",
        input_type: str = "search_document",
        output_dimension: Optional[int] = 1024,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        key = None if force_demo else self.resolve_api_key(api_key)

        request_payload: Dict[str, Any] = {
            "model": model,
            "texts": texts,
            "input_type": input_type,
            "embedding_types": ["float"],
        }
        if output_dimension and model in _DIM_SUPPORTED_EMBED_MODELS:
            request_payload["output_dimension"] = output_dimension

        if key:
            co = cohere.ClientV2(api_key=key)
            resp = co.embed(**request_payload)
            vectors = resp.embeddings.float_ or []
            mode = "live"
            raw_meta = resp.meta.model_dump() if getattr(resp, "meta", None) else {}
        else:
            dim = output_dimension or 1024
            vectors = [_demo_embed_vector(t, dim=dim, input_type=input_type) for t in texts]
            mode = "demo"
            raw_meta = {"note": "Demo mode simulated embeddings (set COHERE_API_KEY for live Embed v2 API)"}

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        sim_matrix = _cosine_matrix(vectors)
        dim_actual = len(vectors[0]) if vectors else 0

        return {
            "mode": mode,
            "model": model,
            "input_type": input_type,
            "dimensions": dim_actual,
            "count": len(vectors),
            "latency_ms": latency_ms,
            "similarity_matrix": sim_matrix,
            "vector_previews": [v[:8] for v in vectors],
            "vectors": vectors,
            "request_payload": request_payload,
            "meta": raw_meta,
        }

    def rerank(
        self,
        query: str,
        documents: List[str],
        model: str = "rerank-v5.0-fast",
        top_n: Optional[int] = 3,
        enable_spans: bool = True,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        key = None if force_demo else self.resolve_api_key(api_key)
        effective_top_n = min(top_n or len(documents), len(documents)) if documents else 0

        request_payload: Dict[str, Any] = {
            "model": model,
            "query": query,
            "documents": documents,
            "top_n": effective_top_n,
        }

        results: List[Dict[str, Any]] = []
        raw_meta: Dict[str, Any] = {}

        if key:
            co = cohere.ClientV2(api_key=key)
            call_kwargs = dict(request_payload)
            if enable_spans and model in _SPANS_SUPPORTED_RERANK_MODELS:
                call_kwargs["relevant_spans"] = {"mode": "enabled", "threshold": 0.1, "max_spans": 2}
            try:
                resp = co.rerank(**call_kwargs)
                request_payload = call_kwargs
            except Exception:
                # Fallback without relevant_spans if model/tier rejects it
                call_kwargs.pop("relevant_spans", None)
                resp = co.rerank(**call_kwargs)
                request_payload = call_kwargs

            for new_rank, item in enumerate(resp.results):
                orig_idx = item.index
                doc_text = documents[orig_idx]
                spans_out: List[Dict[str, Any]] = []
                raw_spans = getattr(item, "relevant_spans", None) or []
                for sp in raw_spans:
                    s_start = getattr(sp, "start", None)
                    s_end = getattr(sp, "end", None)
                    if s_start is not None and s_end is not None:
                        spans_out.append({"start": s_start, "end": s_end, "text": doc_text[s_start:s_end]})
                results.append(
                    {
                        "new_rank": new_rank + 1,
                        "original_index": orig_idx,
                        "original_rank": orig_idx + 1,
                        "rank_delta": orig_idx - new_rank,
                        "relevance_score": round(float(item.relevance_score), 4),
                        "text": doc_text,
                        "relevant_spans": spans_out,
                    }
                )
            mode = "live"
            raw_meta = resp.meta.model_dump() if getattr(resp, "meta", None) else {}
        else:
            scored = []
            for idx, doc_text in enumerate(documents):
                sc, spans = _demo_rerank_score(query, doc_text)
                scored.append((sc, idx, doc_text, spans))
            scored.sort(key=lambda x: x[0], reverse=True)
            for new_rank, (sc, orig_idx, doc_text, spans) in enumerate(scored[:effective_top_n]):
                results.append(
                    {
                        "new_rank": new_rank + 1,
                        "original_index": orig_idx,
                        "original_rank": orig_idx + 1,
                        "rank_delta": orig_idx - new_rank,
                        "relevance_score": sc,
                        "text": doc_text,
                        "relevant_spans": spans if enable_spans else [],
                    }
                )
            mode = "demo"
            raw_meta = {"note": "Demo mode cross-encoder simulation (set COHERE_API_KEY for live Rerank v2 API)"}

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "mode": mode,
            "model": model,
            "query": query,
            "latency_ms": latency_ms,
            "results": results,
            "request_payload": request_payload,
            "meta": raw_meta,
        }

    def chat(
        self,
        prompt: str,
        model: str = "command-a-03-2025",
        system_prompt: Optional[str] = None,
        documents: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 600,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        key = None if force_demo else self.resolve_api_key(api_key)

        messages: List[Dict[str, str]] = []
        if system_prompt and system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        messages.append({"role": "user", "content": prompt})

        formatted_docs: Optional[List[Dict[str, Any]]] = None
        if documents:
            formatted_docs = [
                {
                    "id": d.get("id") or f"doc_{i}",
                    "data": {
                        "title": d.get("title") or d.get("id") or f"Document {i + 1}",
                        "snippet": d.get("text") or "",
                    },
                }
                for i, d in enumerate(documents)
                if (d.get("text") or "").strip()
            ]

        request_payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if formatted_docs:
            request_payload["documents"] = formatted_docs

        if key:
            co = cohere.ClientV2(api_key=key)
            resp = co.chat(**request_payload)
            content_blocks = getattr(resp.message, "content", None) or []
            answer_text = "".join(
                getattr(block, "text", "") for block in content_blocks if getattr(block, "type", "text") == "text"
            )
            citations_out: List[Dict[str, Any]] = []
            raw_citations = getattr(resp.message, "citations", None) or []
            doc_title_map = {d["id"]: d["data"]["title"] for d in (formatted_docs or [])}
            for cit in raw_citations:
                sources_list = []
                for src in getattr(cit, "sources", None) or []:
                    src_id = getattr(src, "id", "")
                    sources_list.append({"id": src_id, "title": doc_title_map.get(src_id, src_id)})
                citations_out.append(
                    {
                        "start": getattr(cit, "start", 0),
                        "end": getattr(cit, "end", 0),
                        "text": getattr(cit, "text", ""),
                        "sources": sources_list,
                    }
                )
            usage = resp.usage.model_dump() if getattr(resp, "usage", None) else {}
            mode = "live"
        else:
            answer_text, citations_out = _demo_chat_response(prompt, documents, system_prompt)
            usage = {
                "note": "Demo mode estimated tokens",
                "tokens": {
                    "input_tokens": len(prompt.split()) * 2 + sum(len((d.get("text") or "").split()) for d in (documents or [])),
                    "output_tokens": len(answer_text.split()) * 2,
                },
            }
            mode = "demo"

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "mode": mode,
            "model": model,
            "answer": answer_text,
            "citations": citations_out,
            "usage": usage,
            "latency_ms": latency_ms,
            "request_payload": request_payload,
        }

    def chat_stream(
        self,
        prompt: str,
        model: str = "command-a-03-2025",
        system_prompt: Optional[str] = None,
        documents: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 600,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> Iterator[Dict[str, Any]]:
        """Stream Command v2 tokens and measure real Time-to-First-Token (TTFT) in live mode."""
        t0 = time.perf_counter()
        key = None if force_demo else self.resolve_api_key(api_key)

        messages: List[Dict[str, str]] = []
        if system_prompt and system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        messages.append({"role": "user", "content": prompt})

        formatted_docs: Optional[List[Dict[str, Any]]] = None
        if documents:
            formatted_docs = [
                {
                    "id": d.get("id") or f"doc_{i}",
                    "data": {
                        "title": d.get("title") or d.get("id") or f"Document {i + 1}",
                        "snippet": d.get("text") or "",
                    },
                }
                for i, d in enumerate(documents)
                if (d.get("text") or "").strip()
            ]

        request_payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if formatted_docs:
            request_payload["documents"] = formatted_docs

        if key:
            co = cohere.ClientV2(api_key=key)
            doc_title_map = {d["id"]: d["data"]["title"] for d in (formatted_docs or [])}
            chunks: List[str] = []
            citations_out: List[Dict[str, Any]] = []
            usage: Dict[str, Any] = {}
            ttft_ms: Optional[float] = None

            for event in co.chat_stream(**request_payload):
                ev_type = getattr(event, "type", "")
                if ev_type == "content-delta":
                    delta = getattr(event, "delta", None)
                    msg = getattr(delta, "message", None)
                    content = getattr(msg, "content", None)
                    text = getattr(content, "text", None) or ""
                    if text:
                        if ttft_ms is None:
                            ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
                        chunks.append(text)
                        yield {
                            "type": "token",
                            "text": text,
                            "ttft_ms": ttft_ms,
                            "ttft_is_estimated": False,
                        }
                elif ev_type == "citation-start":
                    delta = getattr(event, "delta", None)
                    msg = getattr(delta, "message", None)
                    cit = getattr(msg, "citations", None)
                    if cit is not None:
                        sources_list = []
                        for src in getattr(cit, "sources", None) or []:
                            src_id = getattr(src, "id", "")
                            sources_list.append({"id": src_id, "title": doc_title_map.get(src_id, src_id)})
                        citations_out.append(
                            {
                                "start": getattr(cit, "start", 0),
                                "end": getattr(cit, "end", 0),
                                "text": getattr(cit, "text", ""),
                                "sources": sources_list,
                            }
                        )
                elif ev_type == "message-end":
                    delta = getattr(event, "delta", None)
                    ev_usage = getattr(delta, "usage", None)
                    if ev_usage is not None and hasattr(ev_usage, "model_dump"):
                        usage = ev_usage.model_dump()

            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            if ttft_ms is None:
                ttft_ms = latency_ms
            yield {
                "type": "done",
                "result": {
                    "mode": "live",
                    "model": model,
                    "answer": "".join(chunks),
                    "citations": citations_out,
                    "usage": usage,
                    "latency_ms": latency_ms,
                    "ttft_ms": ttft_ms,
                    "ttft_is_estimated": False,
                    "request_payload": request_payload,
                },
            }
            return

        # Demo mode: stream simulated word chunks so UI streaming works without an API key
        answer_text, citations_out = _demo_chat_response(prompt, documents, system_prompt)
        words = answer_text.split(" ")
        ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
        for idx, word in enumerate(words):
            piece = word if idx == 0 else " " + word
            yield {
                "type": "token",
                "text": piece,
                "ttft_ms": ttft_ms,
                "ttft_is_estimated": True,
            }
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        usage = {
            "note": "Demo mode estimated tokens",
            "tokens": {
                "input_tokens": len(prompt.split()) * 2 + sum(len((d.get("text") or "").split()) for d in (documents or [])),
                "output_tokens": len(answer_text.split()) * 2,
            },
        }
        yield {
            "type": "done",
            "result": {
                "mode": "demo",
                "model": model,
                "answer": answer_text,
                "citations": citations_out,
                "usage": usage,
                "latency_ms": latency_ms,
                "ttft_ms": ttft_ms,
                "ttft_is_estimated": True,
                "request_payload": request_payload,
            },
        }
