# Cohere Account Wiki — Hybrid Support Architecture Demo

A multi-customer **Hybrid Support Architecture** and **Account Wiki** demo showing how Cohere supports enterprise AI deployments across **Connected**, **Sovereign (default)**, and **Air-Gapped** environments — plus a direct **Human Bypass** path from any tier.

- **One Embedded Support Agent codebase (`embedded_agent/`)** runs identically inside every customer's environment; only `deployments/<customer>/profile.yaml` changes.
- **Customer-controlled policy gate** enforces allowed/blocked data categories, automatic redaction before queueing, admin approval queues, append-only audit logs, and fail-closed air-gap isolation.
- **Two top-level modes in the web UI (`/`):**
  - **The Proposal (`#proposal`, default):** customer-agnostic executive overview with a sticky table of contents covering the problem, scope, Account Wiki operating loop diagram, hybrid support tier table, interactive platform architecture diagram with Simulate Flow toggle, Cohere RAG & MCP architecture, directional improvements, and a direct CTA into the demo.
  - **Demo Environment (`#demo/<customer>/<tab>`):** interactive 3-customer sandbox with customer switcher, visibility badges, KPI cards, compact API/Demo mode controls, and 8 tabs:
    1. **Ask the Account**
    2. **Wiki Pages (7)** — including each customer's own **Product Deployment Architecture** diagram under *Deployment & Architecture*
    3. **Deployment Brief**
    4. **Friction Digest**
    5. **Support Console**
    6. **Bundle Import**
    7. **Tier Comparison** (data-only side-by-side comparison of what Cohere can and cannot see)
    8. **MCP & Agent Access** (stdio MCP configuration and tool reference)

---

## Hybrid Support Architecture (Two Boundaries)

```mermaid
flowchart LR
    subgraph Customer["Customer Environment (VPC / On-Prem / Air-Gapped Enclave)"]
        UI["In-Product Support Chat UI"] --> Agent["Embedded Support Agent<br/>(Same codebase in every tier)"]
        Docs[("Versioned Doc Pack<br/>north-2.3 / 2.4 / 2.5 .tar")] --> Agent
        Logs[("Local Logs & Config<br/>application / connector / inference")] --> Agent
        LLM["Pluggable Model Backend<br/>Cohere API · Ollama · vLLM · Local RAG"] <--> Agent
        Agent --> Gate["Policy Gate & Redactor<br/>deployments/&lt;customer&gt;/profile.yaml"]
        Gate --> Queue["Admin Approval Queue<br/>Preview · Edit · Approve · Reject"]
        Queue --> Audit[("Append-Only Audit Log<br/>SHA-256 + Actor + Timestamp")]
        UI -. "Bypass (Any Tier)" .-> Bypass["Direct Human Support Case"]
    end

    subgraph Cohere["Cohere Environment"]
        Ingest["Tier-Aware Ingestion API<br/>/api/account-wiki/ingest-approved"]
        BundleAPI["Signed Bundle Import<br/>Ed25519 + SHA-256 Verification"]
        Wiki[("Cohere Account Wiki<br/>Embed + Qdrant + Rerank + Command")]
        Console["Support Engineer Console<br/>Cases + Visibility Badges + Context"]
        MCP["MCP Server<br/>ask_account · get_wiki_page · brief · digest"]
        Ingest --> Wiki
        BundleAPI --> Wiki
        Wiki --> Console
        Wiki --> MCP
    end

    Queue -- "Connected: Auto-sync<br/>Sovereign: Admin-approved only" --> Ingest
    Queue -. "Air-Gapped: Zero Network<br/>Export signed .bundle out-of-band" .-> BundleAPI
    Bypass --> Console
```

---

## Sharing Tiers & Mock Customers

| Feature | **Northgate Mutual** (`connected`) | **Aldervane Therapeutics** (`sovereign`, default) | **Halberd Defense Systems** (`air_gapped`) |
| --- | --- | --- | --- |
| **Deployment** | North 2.5 · Cohere Hosted Model Vault | North 2.4 · EU/US Private AWS VPC | North 2.3 · On-Prem SCIF Enclave |
| **Profile Config** | `deployments/northgate/profile.yaml` | `deployments/aldervane/profile.yaml` | `deployments/halberd/profile.yaml` |
| **Embedded Agent Port** | `http://127.0.0.1:8102` | `http://127.0.0.1:8101` | `http://127.0.0.1:8103` |
| **Model Backend** | Cohere API (`command-a-03-2025`) | Local Ollama (`command-r7b`) / Local RAG | Local Ollama (`command-r7b`) / Local RAG |
| **Data Reaching Cohere** | Usage, logs, tickets & escalations auto-sync | Only admin-approved, redacted escalations & summaries | **Zero network egress**; manual Ed25519 signed `.bundle` import only |
| **Stays Local** | Customer document contents | Raw logs, live telemetry, document contents | Everything unless ISSO exports a signed `.bundle` |
| **Version Drift Detection** | Latest (`2.5`) — no drift | Flags `2.4` vs `2.5` doc differences | Flags `2.3` vs `2.5` doc differences |
| **Human Bypass** | Enabled (opens case directly in Support Console) | Enabled (opens case directly in Support Console) | Enabled (opens case directly in Support Console) |

---

## Prerequisites

- **Python 3.11+** (tested with Python 3.12)
- **`make`** and **`git`**
- Optional: a **`COHERE_API_KEY`** for Live Cohere API mode (without a key, the demo runs deterministically in Demo / Local Grounded RAG mode with zero external API calls)
- Optional: **Ollama** or **vLLM** for running local open-weight models in Sovereign / Air-Gapped mode
- Optional: **Docker** & **Docker Compose** for containerized deployment

---

## Step-by-Step Setup & Run Directions

### 1. Clone the repository and configure environment variables

```bash
git clone https://github.com/robkruns/cohere-account-wiki.git
cd cohere-account-wiki
cp .env.example .env
```

Edit `.env` if you want to enable Live Cohere API mode (`COHERE_API_KEY=...`) or connect a local Ollama/vLLM daemon. Leaving `COHERE_API_KEY` blank runs the full demo cleanly in deterministic mode.

### 2. Run the full multi-service demo (`make demo`)

```bash
make demo
```

`make demo` automatically:
1. Creates `.venv` and installs all dependencies from `requirements.txt`
2. Builds the versioned doc packs (`docpacks/north-2.3.tar`, `2.4.tar`, `2.5.tar`)
3. Generates Halberd's pre-signed sample `.bundle` and builds all three customer Account Wikis in local Qdrant
4. Launches all **4 services** concurrently:
   - **Cohere Account Wiki + Support Console + Bundle Import:** `http://127.0.0.1:8001`
   - **Aldervane Embedded Agent (Sovereign):** `http://127.0.0.1:8101`
   - **Northgate Embedded Agent (Connected):** `http://127.0.0.1:8102`
   - **Halberd Embedded Agent (Air-Gapped):** `http://127.0.0.1:8103`

Press `Ctrl+C` to stop all 4 services cleanly. Set `NO_BROWSER=1 make demo` to skip auto-opening a browser tab.

### 3. Run an individual embedded agent (optional)

```bash
make agent-aldervane   # Sovereign  -> http://127.0.0.1:8101
make agent-northgate   # Connected  -> http://127.0.0.1:8102
make agent-halberd     # Air-Gapped -> http://127.0.0.1:8103
```

### 4. Run with Docker Compose (optional)

```bash
docker compose up --build
```

Every embedded-agent container runs the exact same image (`embedded_agent/Dockerfile`) with only `PROFILE_PATH` changed.

### 5. Run the MCP stdio server (optional)

```bash
make mcp
```

Exposes 4 tier-aware MCP tools (`ask_account`, `get_wiki_page`, `get_deployment_brief`, `get_friction_digest`) with an optional `customer` argument (`aldervane`, `northgate`, `halberd`).

### 6. Run the automated test suites

```bash
make test       # 10 unit & integration tests (backend, policy gate, crypto, MCP)
make test-ui    # Playwright headless Chromium UI & SVG bounding-box overflow tests + screenshots
```

`make test` runs all 10 backend tests across `tests/test_account_wiki.py` and `tests/test_hybrid_support.py`, including:
- **Air-gapped isolation proof** (monkeypatches `socket` and `httpx` to fail on any outbound network call)
- **Redaction, approval queue edit/reject/approve, and SHA-256 audit log tests**
- **Ed25519 signed `.bundle` export, verification, ingestion, and tamper rejection**
- **Connected / Sovereign / Air-gapped tier visibility & Bypass case creation**
- **Versioned doc-pack drift detection (`2.3` / `2.4` vs `2.5`)**
- **Existing Account Wiki Ask, 7 Wiki Pages, Deployment Brief, Friction Digest, and MCP stdio tests**

`make test-ui` runs `tests/test_ui_playwright.py` (requires `playwright` + Chromium installed in `.venv`) to verify default Proposal mode, all 7 Proposal sections, all 8 Demo tabs across all 3 customers, SVG text-in-box and viewBox bounds, and regenerates screenshots in `docs/screenshots/`.

---

## Local Model Setup (Ollama / vLLM)

Sovereign and Air-Gapped profiles default to local grounded RAG (deterministic, zero-dependency) so `make demo` works out of the box without a GPU. To route local answers through a live local model daemon:

### Option A: Ollama (local development / demo)

1. Install Ollama from [https://ollama.com](https://ollama.com) and start the daemon (`ollama serve`).
2. Pull a local model:
   ```bash
   ollama pull command-r7b        # CohereLabs/c4ai-command-r7b-12-2024 (CC-BY-NC-4.0 — non-commercial/demo)
   # or a lightweight Apache-2.0 model:
   ollama pull qwen2.5:3b
   ```
3. Enable daemon calls in `.env`:
   ```env
   EMBEDDED_USE_LOCAL_LLM=1
   OLLAMA_BASE_URL=http://127.0.0.1:11434
   LOCAL_OLLAMA_MODEL=command-r7b
   ```

> **Licensing note:** `CohereLabs/c4ai-command-r7b-12-2024` is released under **CC-BY-NC-4.0** (non-commercial research/demo). For commercial self-hosted / air-gapped production deployments, use an Apache-2.0 model such as `CohereLabs/North-Mini-Code-1.0` served via **vLLM** (OpenAI-compatible endpoint).

### Option B: vLLM (self-hosted / air-gapped production)

```bash
vllm serve CohereLabs/North-Mini-Code-1.0 --host 127.0.0.1 --port 8000
```

Then set `EMBEDDED_USE_LOCAL_LLM=1`, `VLLM_BASE_URL=http://127.0.0.1:8000/v1`, and `LOCAL_VLLM_MODEL=CohereLabs/North-Mini-Code-1.0` in `.env`. In Air-Gapped mode, the embedded agent blocks any non-loopback `base_url` to prevent accidental network egress.

---

## Two-Minute Demo Script

1. **0:00–0:35 — The Proposal (`http://127.0.0.1:8001` — loads on `#proposal`)**
   - Walk through **1. The problem** and **3. The concept** (the Account Wiki operating loop diagram).
   - Scroll to **4. Hybrid support**, click **Sovereign tier example** on the **Simulate Flow** toggle to highlight how the customer-controlled approval gate separates customer and Cohere boundaries, then scroll to **7. See it working** and click **Open Demo Environment (Aldervane · Sovereign) →**.

2. **0:35–1:05 — Account Wiki & Sovereign Support (`#demo/aldervane/ask` & `http://127.0.0.1:8101`)**
   - Show Aldervane's cited Account Wiki (**Tab 1: Ask**, **Tab 2: Wiki Pages → Deployment & Architecture** for Aldervane's own Dual-Region VPC diagram, and **Tab 7: Tier Comparison** to compare Connected / Sovereign / Air-Gapped visibility).
   - Open Aldervane's Embedded Agent (`:8101`), ask *"Why is SharePoint eTMF sync timing out?"*, inspect local citations and the **North 2.4 vs 2.5 drift notice**, then click **Draft Escalation** → **Approve & Send to Cohere** and view the SHA-256 audit entry.
   - Return to `http://127.0.0.1:8001` → **Tab 5: Support Console** to see the approved escalation arrive with `provenance: customer_approved`.

3. **1:05–1:40 — Air-Gapped Enclave & Signed Bundle (`http://127.0.0.1:8103` — Halberd)**
   - Ask *"Why are we seeing CUDA OOM in inference.log?"* — answered 100% locally from `north-2.3.tar` + local logs with a `2.3` vs `2.5` drift warning.
   - Draft an escalation and click **Export Signed `.bundle`** (network send is disabled and fail-closed).
   - Back on `http://127.0.0.1:8001` → **Tab 6: Bundle Import**, click **Import Halberd Sample Signed Bundle** to verify the Ed25519 signature and ingest it into Halberd's Account Wiki, then click **Test Tampered Bundle (Should Reject)** to prove cryptographic integrity enforcement.

4. **1:40–2:00 — Bypass to Human Support (Any Tier)**
   - From any Embedded Agent UI, click **Skip AI — Talk to Human Support** (or use **Tab 5: Support Console**), submit a case, and show it immediately in the Support Engineer Console alongside the customer's Account Wiki visibility badge.
