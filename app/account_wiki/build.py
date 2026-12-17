"""CLI batch job to build doc packs and ingest all 3 customer Account Wikis (tier-aware).

Usage:
    python -m app.account_wiki.build [--force] [--demo]
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.rag import AccountWikiRAG
from app.account_wiki.tiers import load_all_profiles
from app.account_wiki.wiki_builder import AccountWikiBuilder
from app.cohere_service import CohereService
from docpacks.build_docpacks import build_all_docpacks
from embedded_agent.policy.bundle import ensure_halberd_sample_bundle


def _load_dotenv() -> None:
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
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


def main() -> None:
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Build doc packs and ingest all customer Account Wikis.")
    parser.add_argument("--force", action="store_true", help="Force full re-ingestion and wiki rebuild.")
    parser.add_argument("--demo", action="store_true", help="Build using deterministic Demo mode.")
    args = parser.parse_args()

    build_all_docpacks()
    profiles = load_all_profiles()
    if "halberd" in profiles:
        bundle_path = ensure_halberd_sample_bundle(profiles["halberd"])
        print(f"[Account Wiki] Ready signed Halberd sample bundle -> {bundle_path}")

    service = CohereService()
    for cid in ("aldervane", "northgate", "halberd"):
        store = AccountWikiStore(service=service, customer_id=cid)
        rag = AccountWikiRAG(store=store, service=service)
        builder = AccountWikiBuilder(store=store, rag=rag, service=service)
        wiki = builder.build_wiki(force_demo=args.demo, force_rebuild=args.force)
        stats = wiki["stats"]
        print(
            f"[Account Wiki] {stats['account_name']} (tier={stats['tier']}): "
            f"{stats['chunk_count']} chunks, {len(wiki['pages'])} pages "
            f"(mode={wiki['mode']}, latency={wiki['build_latency_ms']} ms)."
        )


if __name__ == "__main__":
    main()
