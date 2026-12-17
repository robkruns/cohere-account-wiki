"""Build versioned North product doc packs (docpacks/north-<version>.tar).

Generates deterministic tar archives for North 2.3, 2.4, and 2.5 with explicit
per-topic version differences so embedded support agents answer from the customer's
installed version and flag when the latest docs (2.5) would change the answer.

Usage:
    python -m docpacks.build_docpacks
"""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path
from typing import Dict

DOCPACKS_DIR = Path(__file__).resolve().parent
LATEST_VERSION = "2.5"

DOCS_BY_VERSION: Dict[str, Dict[str, str]] = {
    "2.3": {
        "manifest.json": json.dumps(
            {
                "product": "Cohere North",
                "version": "2.3",
                "released": "2026-04-15",
                "latest_version": LATEST_VERSION,
                "topics": {
                    "sharepoint_connector": {"revision": "2.3.0", "summary": "Fixed 600s Graph sync timeout; no cursor checkpointing."},
                    "pdf_citation_viewer": {"revision": "2.3.0", "summary": "Full client-side PDF download before citation span highlight."},
                    "gpu_inference_vllm": {"revision": "2.3.0", "summary": "Static max_num_seqs=16, max_model_len=65536; manual KV-cache sizing required for 128k PDFs."},
                    "confluence_connector": {"revision": "2.3.0", "summary": "Polling-only Confluence sync every 15 minutes; no webhook listener."},
                    "air_gapped_bundles": {"revision": "2.3.0", "summary": "Manual Ed25519 signed .bundle export via CLI or Embedded Agent UI."},
                },
            },
            indent=2,
        ),
        "sharepoint_connector.md": (
            "# SharePoint Online Connector (North 2.3)\n\n"
            "## Sync Architecture & Timeouts\n"
            "- Incremental sync runs a single Microsoft Graph delta query with a hard timeout of **600 seconds** (`SHAREPOINT_SYNC_TIMEOUT_SEC=600`).\n"
            "- Libraries exceeding 25,000 files may hit the 600s timeout; split libraries into smaller site collections.\n"
            "- Delta cursor checkpointing is **not supported** in North 2.3; a timed-out job restarts from the previous full checkpoint.\n"
            "- Rate limits (HTTP 429) use fixed 30s retries up to 3 attempts.\n"
        ),
        "pdf_citation_viewer.md": (
            "# PDF Citation Viewer (North 2.3)\n\n"
            "## Rendering Behavior\n"
            "- Clicking an inline citation `[n]` fetches the full PDF blob into the browser before scrolling to the cited span.\n"
            "- Files over 20 MB or 150 pages may cause 10-20s UI stalls in Chromium-based browsers.\n"
            "- Workaround in North 2.3: pre-split PDFs into sections under 15 MB during ingestion.\n"
        ),
        "gpu_inference_vllm.md": (
            "# Local GPU & vLLM Inference Tuning (North 2.3)\n\n"
            "## KV-Cache & Context Window Limits\n"
            "- Default vLLM runtime in North 2.3 uses static batching (`max_num_seqs=16`, `gpu_memory_utilization=0.85`).\n"
            "- Long technical documents (>64k tokens) can trigger `CUDA out of memory` / KV-cache exhaustion when `rerank` and generation share one GPU.\n"
            "- Workaround in North 2.3: cap `max_model_len=32768`, reduce `max_num_seqs=4`, and pin `rerank` batch size to `8` (`RERANK_MAX_BATCH=8`).\n"
            "- Dynamic chunked prefill is **not available** in North 2.3.\n"
        ),
        "confluence_connector.md": (
            "# Confluence Connector (North 2.3)\n\n"
            "## Sync Mode\n"
            "- Uses scheduled 15-minute REST polling against Confluence Data Center / Cloud.\n"
            "- Webhook push sync and automatic OAuth token refresh jitter are not available in 2.3.\n"
        ),
        "air_gapped_bundles.md": (
            "# Air-Gapped Support Bundles (North 2.3)\n\n"
            "## Offline Export & Verification\n"
            "- Air-gapped deployments run with `tier: air_gapped` and strictly zero outbound network calls.\n"
            "- Admins export redacted escalations as Ed25519-signed `.bundle` files for out-of-band transfer (e.g., approved media) to Cohere Support.\n"
            "- Cohere verifies the Ed25519 signature against the customer's registered public key before ingesting into the Account Wiki.\n"
        ),
    },
    "2.4": {
        "manifest.json": json.dumps(
            {
                "product": "Cohere North",
                "version": "2.4",
                "released": "2026-08-20",
                "latest_version": LATEST_VERSION,
                "topics": {
                    "sharepoint_connector": {"revision": "2.4.0", "summary": "Hard 900s sync timeout without Graph delta-link checkpointing (fixed in 2.5 via ENG-4812)."},
                    "pdf_citation_viewer": {"revision": "2.4.0", "summary": "Full client-side PDF download causes 11-18s freezes on 200+ page PDFs (lazy byte-range streaming added in 2.5 via ENG-4839)."},
                    "gpu_inference_vllm": {"revision": "2.4.0", "summary": "Added prefix caching; dynamic chunked prefill still requires North 2.5."},
                    "confluence_connector": {"revision": "2.4.0", "summary": "Added webhook sync; OAuth token refresh contention under burst webhooks fixed in 2.5."},
                    "air_gapped_bundles": {"revision": "2.4.0", "summary": "Manual Ed25519 signed .bundle export with structured redaction summary."},
                },
            },
            indent=2,
        ),
        "sharepoint_connector.md": (
            "# SharePoint Online Connector (North 2.4)\n\n"
            "## Sync Architecture & Timeouts\n"
            "- Incremental sync timeout was raised to **900 seconds** (`SHAREPOINT_SYNC_TIMEOUT_SEC=900`).\n"
            "- Known limitation in North 2.4: the SharePoint worker does **not** persist intermediate Microsoft Graph `@odata.nextLink` / delta cursors mid-crawl.\n"
            "- On libraries with >35,000 nested files (such as EU eTMF clinical repositories), the worker can hit `TimeoutError: 900s exceeded` and leave trailing folders unindexed.\n"
            "- Workaround in North 2.4: partition sync scopes by top-level subfolder or increase `SHAREPOINT_SYNC_TIMEOUT_SEC` up to `1800` as a temporary mitigation while awaiting checkpointed pagination (`ENG-4812`).\n"
        ),
        "pdf_citation_viewer.md": (
            "# PDF Citation Viewer (North 2.4)\n\n"
            "## Rendering Behavior\n"
            "- Inline citation previews still download the full PDF file to the browser before rendering the highlighted page.\n"
            "- Large Phase III clinical protocols (200-260 pages, 30-40 MB) can freeze the UI for 11-18 seconds.\n"
            "- Lazy HTTP byte-range page streaming (`ENG-4839`) is not included in North 2.4.\n"
        ),
        "gpu_inference_vllm.md": (
            "# Local GPU & vLLM Inference Tuning (North 2.4)\n\n"
            "## KV-Cache & Context Window Limits\n"
            "- Enables automatic prefix caching (`enable_prefix_caching=true`).\n"
            "- For 128k context windows on single-node H100/A100 enclaves, set `RERANK_MAX_BATCH=16` to avoid KV-cache contention.\n"
        ),
        "confluence_connector.md": (
            "# Confluence Connector (North 2.4)\n\n"
            "## Webhook Sync\n"
            "- Supports near-real-time webhook events from Confluence Cloud.\n"
            "- Under high burst traffic (>50 webhooks/min), concurrent OAuth token refreshes can trigger HTTP 429 from Atlassian Auth.\n"
        ),
        "air_gapped_bundles.md": (
            "# Air-Gapped Support Bundles (North 2.4)\n\n"
            "## Offline Export & Verification\n"
            "- Produces Ed25519-signed `.bundle` archives containing redacted context, North version, config summary, and redaction audit counts.\n"
            "- Fail-closed network guard blocks all outbound sockets when `tier: air_gapped`.\n"
        ),
    },
    "2.5": {
        "manifest.json": json.dumps(
            {
                "product": "Cohere North",
                "version": "2.5",
                "released": "2026-12-10",
                "latest_version": LATEST_VERSION,
                "topics": {
                    "sharepoint_connector": {"revision": "2.5.0", "summary": "Checkpointed Graph delta-link pagination (ENG-4812) + adaptive 429 backoff; eliminates 900s sync timeouts."},
                    "pdf_citation_viewer": {"revision": "2.5.0", "summary": "Lazy HTTP byte-range PDF page streaming (ENG-4839) reduces citation preview latency from 11-18s to <1.2s."},
                    "gpu_inference_vllm": {"revision": "2.5.0", "summary": "Dynamic chunked prefill + isolated Rerank memory pool prevents KV-cache OOM on 128k documents."},
                    "confluence_connector": {"revision": "2.5.0", "summary": "Single-flight OAuth token refresh mutex + webhook burst queue eliminates 429 refresh spikes."},
                    "air_gapped_bundles": {"revision": "2.5.0", "summary": "Ed25519 signed .bundle export with schema v2 and automatic Account Wiki provenance tagging."},
                },
            },
            indent=2,
        ),
        "sharepoint_connector.md": (
            "# SharePoint Online Connector (North 2.5 — Latest)\n\n"
            "## Checkpointed Pagination & Adaptive Backoff (ENG-4812)\n"
            "- North 2.5 introduces **checkpointed Microsoft Graph delta-link pagination** (`checkpoint_delta_cursor: true`, enabled by default).\n"
            "- Cursor state is persisted every 500 items so 50,000+ file libraries resume cleanly across worker cycles with zero 900s timeout data loss.\n"
            "- Includes adaptive `Retry-After` backoff for Microsoft Graph HTTP 429 throttling.\n"
        ),
        "pdf_citation_viewer.md": (
            "# PDF Citation Viewer (North 2.5 — Latest)\n\n"
            "## Lazy HTTP Byte-Range Streaming (ENG-4839)\n"
            "- Citation clicks now stream only the target page range via HTTP `Range` requests (`PDF_LAZY_STREAMING=true`).\n"
            "- Benchmarks on 35 MB / 240-page clinical PDFs cut citation preview time from **11-18s down to 0.9s**.\n"
        ),
        "gpu_inference_vllm.md": (
            "# Local GPU & vLLM Inference Tuning (North 2.5 — Latest)\n\n"
            "## Dynamic Chunked Prefill & Isolated Rerank Pool\n"
            "- Enables `enable_chunked_prefill=true` and separates the Rerank batch memory pool from the generation KV cache.\n"
            "- Eliminates `CUDA out of memory` errors on 128k-token technical specifications even on 2x A100/H100 air-gapped nodes.\n"
        ),
        "confluence_connector.md": (
            "# Confluence Connector (North 2.5 — Latest)\n\n"
            "## Single-Flight OAuth Refresh & Webhook Queue\n"
            "- Introduces `CONFLUENCE_OAUTH_SINGLEFLIGHT=true` (mutex around token refresh) and `CONFLUENCE_WEBHOOK_BATCH_MS=2000`.\n"
            "- Resolves HTTP 429 token refresh storms during bulk Confluence space edits (e.g., quarterly policy updates).\n"
            "- If upgrading from 2.4 or seeing `SUP-2018`-style 429 bursts, verify `CONFLUENCE_OAUTH_SINGLEFLIGHT=true` is enabled in Model Vault connector config.\n"
        ),
        "air_gapped_bundles.md": (
            "# Air-Gapped Support Bundles (North 2.5 — Latest)\n\n"
            "## Offline Export & Verification\n"
            "- Supports Ed25519 signed `.bundle` schema v2 with full provenance metadata, redaction audit report, and fail-closed air-gap enforcement.\n"
        ),
    },
}


def build_all_docpacks(output_dir: Path = DOCPACKS_DIR) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    built: Dict[str, Path] = {}
    for version, files in DOCS_BY_VERSION.items():
        tar_path = output_dir / f"north-{version}.tar"
        with tarfile.open(tar_path, "w") as tf:
            for filename in sorted(files.keys()):
                raw = files[filename].encode("utf-8")
                info = tarfile.TarInfo(name=f"north-{version}/{filename}")
                info.size = len(raw)
                info.mtime = 1765756800  # deterministic timestamp (2025-12-15)
                tf.addfile(info, io.BytesIO(raw))
        built[version] = tar_path
    return built


if __name__ == "__main__":
    paths = build_all_docpacks()
    for ver, p in sorted(paths.items()):
        print(f"[DocPacks] Built North {ver} -> {p}")
