"""Local retrieval over versioned North doc pack, local deployment logs, and profile config."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from embedded_agent.config import DeploymentProfile
from embedded_agent.docpack import DocPackIndex

_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "to", "of", "in", "for", "and",
    "or", "on", "with", "how", "what", "why", "do", "does", "be", "can", "by",
    "as", "it", "from", "that", "this", "our", "we", "my", "failing", "fails", "fail",
}


def _tokens(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9_\-\.]*", text.lower()) if t not in _STOPWORDS and len(t) > 1]


@dataclass
class LocalEvidence:
    source_kind: str  # "docpack" | "local_log" | "config"
    citation_ref: str
    file: str
    line_start: int
    line_end: int
    topic: str
    score: float
    text: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_kind": self.source_kind,
            "citation_ref": self.citation_ref,
            "file": self.file,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "topic": self.topic,
            "score": round(self.score, 4),
            "text": self.text,
        }


class LocalRetriever:
    """Zero-egress local retriever over docpacks/north-<version>.tar + local_logs/ + profile.yaml."""

    def __init__(self, profile: DeploymentProfile) -> None:
        self.profile = profile
        self.docpack = DocPackIndex(profile.resolve_path(profile.docpack_path))
        self.logs_dir = profile.resolve_path(profile.local_logs_dir)

    def _load_log_lines(self) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        if not self.logs_dir.exists():
            return entries
        for log_file in sorted(self.logs_dir.glob("*.log")):
            rel = f"local_logs/{log_file.name}"
            for line_no, raw in enumerate(log_file.read_text(encoding="utf-8").splitlines(), start=1):
                line = raw.strip()
                if not line:
                    continue
                topic = "general"
                low = line.lower()
                if "sharepoint" in low or "etmf" in low:
                    topic = "sharepoint_connector"
                elif "pdf" in low or "citation_open" in low:
                    topic = "pdf_citation_viewer"
                elif "vllm" in low or "cuda" in low or "kv-cache" in low or "gpu" in low:
                    topic = "gpu_inference_vllm"
                elif "confluence" in low or "oauth" in low:
                    topic = "confluence_connector"
                elif "bundle" in low or "air_gapped" in low:
                    topic = "air_gapped_bundles"
                entries.append(
                    {
                        "file": rel,
                        "line_no": line_no,
                        "topic": topic,
                        "text": line,
                    }
                )
        return entries

    def _score_text(self, query_tokens: List[str], text: str, is_error_line: bool = False) -> float:
        if not query_tokens:
            return 0.0
        low = text.lower()
        doc_tokens = set(_tokens(text))
        exact = sum(1.0 for t in query_tokens if t in doc_tokens)
        substr = sum(0.5 for t in query_tokens if t not in doc_tokens and t in low)
        base = (exact + substr) / len(query_tokens)
        if is_error_line and base > 0:
            base += 0.25
        return base

    def retrieve(self, question: str, top_docs: int = 3, top_logs: int = 4) -> Dict[str, Any]:
        q_tokens = _tokens(question)

        # 1. Score versioned docpack chunks
        doc_hits: List[LocalEvidence] = []
        for ch in self.docpack.chunks:
            sc = self._score_text(q_tokens, f"{ch.topic} {ch.text}")
            if sc > 0:
                doc_hits.append(
                    LocalEvidence(
                        source_kind="docpack",
                        citation_ref=f"north-{ch.version}/{ch.filename}:L{ch.line_start}-{ch.line_end}",
                        file=f"north-{ch.version}/{ch.filename}",
                        line_start=ch.line_start,
                        line_end=ch.line_end,
                        topic=ch.topic,
                        score=sc,
                        text=ch.text,
                    )
                )
        doc_hits.sort(key=lambda e: e.score, reverse=True)
        selected_docs = doc_hits[:top_docs]

        # 2. Score local deployment log lines
        log_hits: List[LocalEvidence] = []
        for entry in self._load_log_lines():
            is_err = ("ERROR" in entry["text"]) or ("WARN" in entry["text"])
            sc = self._score_text(q_tokens, entry["text"], is_error_line=is_err)
            if sc > 0:
                log_hits.append(
                    LocalEvidence(
                        source_kind="local_log",
                        citation_ref=f"{entry['file']}:L{entry['line_no']}",
                        file=entry["file"],
                        line_start=entry["line_no"],
                        line_end=entry["line_no"],
                        topic=entry["topic"],
                        score=sc,
                        text=entry["text"],
                    )
                )
        log_hits.sort(key=lambda e: e.score, reverse=True)
        selected_logs = log_hits[:top_logs]

        # 3. Deployment config summary evidence
        cfg_text = (
            f"Deployment profile for {self.profile.customer_name}: tier={self.profile.tier}, "
            f"north_version={self.profile.north_version}, docpack={self.profile.docpack_path}, "
            f"model_backend={self.profile.model_backend.provider}:{self.profile.model_backend.model_id}, "
            f"bypass_enabled={self.profile.bypass_enabled}."
        )
        cfg_evidence = LocalEvidence(
            source_kind="config",
            citation_ref=f"deployments/{self.profile.customer_id}/profile.yaml",
            file=f"deployments/{self.profile.customer_id}/profile.yaml",
            line_start=1,
            line_end=10,
            topic="config",
            score=0.35,
            text=cfg_text,
        )

        combined = selected_logs + selected_docs + [cfg_evidence]
        topics_touched = [e.topic for e in combined if e.topic not in ("general", "config")]
        drift_notices = self.docpack.check_version_drift(topics_touched)

        return {
            "evidence": combined,
            "log_lines": [e.text for e in selected_logs],
            "drift_notices": drift_notices,
            "north_version": self.profile.north_version,
            "latest_version": self.docpack.latest_manifest.get("version", "2.5"),
        }
