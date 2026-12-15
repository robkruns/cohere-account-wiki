# Account Wiki — DeepWiki for Customer Accounts

An AI-generated, inline-cited, always-current **Account Wiki** for one enterprise customer, powered end-to-end by **Cohere Embed (`embed-v5.0-fast`)**, **local Qdrant**, **Cohere Rerank (`rerank-v5.0-fast`)**, and **Cohere Command (`command-a-03-2025`)** — served via both a dark card-based **Web UI** and an **MCP server** for AI agents.

> **Synthetic Data Notice:** All customer, stakeholder, contract, ticket, Slack, usage, and transcript data in `data/aldervane/` is **100% synthetic**. **Aldervane Therapeutics** is a fictional biopharma customer with no real customer or employer data.

## Quick Start (One Command)

```bash
cp .env.example .env
# Optional: add COHERE_API_KEY=... in .env (works out of the box in Demo mode without a key)
make demo
```

Open `http://127.0.0.1:8001` in your browser (auto-opens on macOS/Linux).

| Command | What it does |
|---|---|
| `make demo` | Creates `.venv` if needed, ingests `data/aldervane/`, builds all 7 cited wiki pages, and launches the UI on port 8001 |
| `make build-wiki` | Forces full re-ingestion + wiki rebuild (`python -m app.account_wiki.build --force`) |
| `make mcp` | Starts the JSON-RPC 2.0 MCP stdio server (`python -m app.account_wiki.mcp_server`) |
| `make test` | Runs the pytest verification suite |

## Architecture

```mermaid
flowchart LR
    Sources["Synthetic Account Corpus\n(CRM, Presales, Slack, Jira,\nSupport, Calls, Usage, FDE Repo)"] --> Ingest["1. Ingest & Chunk\n(source_type, file, date, author)"]
    Ingest --> Embed["2. Cohere Embed\n(embed-v5.0-fast)"]
    Embed --> Store["3. Local Qdrant\n(in-memory + disk cache)"]
    Query["Human / Agent Query"] --> QEmbed["Cohere Embed\n(search_query)"] --> Store
    Store --> Rerank["4. Cohere Rerank\n(rerank-v5.0-fast)"]
    Rerank --> Command["5. Cohere Command\n(command-a-03-2025 + citations)"]
    Command --> UI["Web UI\n(7 Wiki Pages, Ask, Brief, Digest)"]
    Command --> MCP["MCP Stdio Server\n(ask_account, get_wiki_page,\nget_deployment_brief, get_friction_digest)"]
```

## Synthetic Customer Scenario: Aldervane Therapeutics

- **Profile:** ~4,000-employee biopharma (Boston HQ, Munich & Basel EU sites) · 3-year **North for Pharma** subscription signed `2026-09-30` · **$2.4M ARR** ($7.2M TCV)
- **Deployment:** Dual-region Customer Private AWS VPC (`eu-central-1` Frankfurt + `us-east-1` Virginia) running North 2 (`command-a-03-2025`, `embed-v5.0-fast`, `rerank-v5.0-fast`) with SharePoint, Slack, and Jira connectors
- **Day-75 Snapshot (`2026-12-14`):**
  - **210 / 300 WAU** (Medium renewal risk; Clinical Ops stalled at 52/110 WAU)
  - **Two open P2s:** `SUP-1041` / `ENG-4812` (SharePoint EU eTMF 900s sync timeout) & `SUP-1044` / `ENG-4839` (11–18s large-PDF citation freeze)
  - **Two custom FDE skills:** `pubmed_ingestion_skill.py` (`FDE-112`, driving 54% lit-review speedup) & `protocol_section_chunker.py` (`FDE-116`, lifting protocol citation precision from 71% to 94%) — requested by HelixBio ($1.9M ARR) & Vireon Pharma ($1.8M ARR) via `PROD-312` / `PROD-315`

## 2-Minute Demo Script

1. **Ask the Account (`0:00–0:45`):** Click all three pre-loaded questions (*EU data residency promise*, *Why adoption is behind target*, *Custom FDE work & reusability*). Click any `[n]` citation chip to open the **Citation Source Inspector** showing the exact file, date, author, chunk ID, and Rerank score.
2. **Generated Wiki Pages (`0:45–1:15`):** Open **Deployment & Architecture** (Mermaid dual-region EU/US VPC diagram with strict `eu-central-1` boundary) and **Adoption & Usage** (12-week SVG chart against the 300 WAU Day-90 target).
3. **Operational Artifacts (`1:15–1:45`):** Click **Deployment Brief** (one-click cited Presales-to-FDE handoff) and **Friction Digest** (40 Support + Jira tickets clustered by theme and ranked by ARR at risk for Product).
4. **Operating Loop & MCP (`1:45–2:00`):** Open **Operating Loop & MCP** to show how Presales, FDE, CS, and Support feed a shared Account Wiki that serves both humans and agents via MCP.

## MCP Server

Exposes four tools over JSON-RPC 2.0 stdio (`python -m app.account_wiki.mcp_server`):
- `ask_account(question)`
- `get_wiki_page(section)`
- `get_deployment_brief()`
- `get_friction_digest()`

Sample client config: [`docs/mcp-client-config.json`](docs/mcp-client-config.json).

## Screenshots

| Ask the Account & Inline Citations | 12-Week Adoption Chart | Operating Loop & MCP |
|---|---|---|
| ![Ask the Account](docs/screenshots/01-ask-account-citations.png) | ![Adoption Chart](docs/screenshots/04-wiki-adoption-chart.png) | ![Operating Loop](docs/screenshots/06-feedback-loop-mcp.png) |
