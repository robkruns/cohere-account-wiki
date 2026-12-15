"""CLI batch job to ingest data/aldervane/ and build all 7 cited Account Wiki pages.

Usage:
    python -m app.account_wiki.build [--force] [--demo]
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from app.account_wiki.ingest import AccountWikiStore
from app.account_wiki.rag import AccountWikiRAG
from app.account_wiki.wiki_builder import AccountWikiBuilder
from app.cohere_service import CohereService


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
    parser = argparse.ArgumentParser(description="Ingest Aldervane corpus and build Account Wiki pages.")
    parser.add_argument("--force", action="store_true", help="Force full re-ingestion and wiki rebuild.")
    parser.add_argument("--demo", action="store_true", help="Build using deterministic Demo mode.")
    args = parser.parse_args()

    service = CohereService()
    store = AccountWikiStore(service=service)
    rag = AccountWikiRAG(store=store, service=service)
    builder = AccountWikiBuilder(store=store, rag=rag, service=service)

    wiki = builder.build_wiki(force_demo=args.demo, force_rebuild=args.force)
    stats = wiki["stats"]
    print(
        f"[Account Wiki] Ingested {stats['chunk_count']} chunks "
        f"(hash={stats['corpus_hash']}, mode={stats['embed_mode']}, model={stats['embed_model']}) "
        f"into {stats['vector_store']}."
    )
    print(
        f"[Account Wiki] Built {len(wiki['pages'])} cited wiki pages "
        f"(mode={wiki['mode']}, latency={wiki['build_latency_ms']} ms)."
    )


if __name__ == "__main__":
    main()
