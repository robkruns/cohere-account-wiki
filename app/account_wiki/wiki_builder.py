"""Batch Wiki Builder, Deployment Brief Generator, and Friction Digest for Aldervane Therapeutics."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.account_wiki.ingest import AccountWikiStore, DEFAULT_CACHE_DIR, DEFAULT_DATA_DIR
from app.account_wiki.rag import AccountWikiRAG, DEFAULT_CHAT_MODEL
from app.account_wiki.tiers import MERMAID_HYBRID_ARCHITECTURE_DIAGRAM, build_visibility_summary
from app.cohere_service import CohereService

WIKI_SECTIONS: List[Dict[str, str]] = [
    {
        "id": "overview",
        "title": "Overview",
        "subtitle": "Who they are, why they bought, ARR, renewal date, and account health",
        "query": "Aldervane Therapeutics company overview ARR deal signed renewal date health renewal risk use cases",
    },
    {
        "id": "promises",
        "title": "Promises & Success Criteria",
        "subtitle": "Each contractual promise with On Track / At Risk status and verified evidence",
        "query": "Aldervane contractual promises success criteria 50% literature review 300 WAU EU data residency eu-central",
    },
    {
        "id": "deployment",
        "title": "Deployment & Architecture",
        "subtitle": "Dual-region Private VPC diagram, North 2 models, connectors, and custom FDE skills",
        "query": "Aldervane private VPC eu-central-1 us-east-1 North 2 Command Embed Rerank SharePoint Slack Jira PubMed skill chunker",
    },
    {
        "id": "people",
        "title": "People & Stakeholders",
        "subtitle": "Customer and Cohere stakeholders, roles, locations, and current sentiment",
        "query": "Aldervane stakeholders Dr. Priya Raman Tomas Becker Grace Okafor Marcus Vance Elena Rostova Devon Park Hannah Lin Ravi Patel",
    },
    {
        "id": "adoption",
        "title": "Adoption & Usage",
        "subtitle": "Weekly active user (WAU) trajectory against the account Day-90 target and breakdown by use case",
        "query": "Aldervane weekly active users WAU 210 target 300 literature review protocol QA competitive briefs tokens agent runs",
    },
    {
        "id": "issues",
        "title": "Open Issues & Risks",
        "subtitle": "Open P2 tickets, QBR sentiment, and renewal/expansion risk drivers",
        "query": "Aldervane open P2 tickets SUP-1041 SUP-1044 ENG-4812 ENG-4839 SharePoint timeout PDF citation slow renewal risk QBR sentiment",
    },
    {
        "id": "learnings",
        "title": "Field Learnings (Product Loop)",
        "subtitle": "Custom FDE skills and recurring biopharma patterns feeding the North for Pharma roadmap",
        "query": "Aldervane custom FDE PubMed ingestion skill FDE-112 protocol section chunker FDE-116 HelixBio Vireon Pharma PROD-312 reusable",
    },
]

MERMAID_PIPELINE_DIAGRAM = """flowchart LR
    subgraph Sources["Tier-Allowed Account Corpus"]
        S1["CRM & Presales"]
        S2["Slack & Calls"]
        S3["Jira & Support Tickets"]
        S4["Usage & Logs (Policy-Gated)"]
        S5["FDE Skills & Approved Bundles"]
    end

    Sources --> Ingest["1. Ingest & Chunk\\n(tier, provenance, file, date)"]
    Ingest --> Embed["2. Cohere Embed\\n(embed-v5.0-fast)"]
    Embed --> Store[("3. Per-Customer Qdrant\\nVector Collections")]
    Query["Human / Agent Query"] --> EmbedQ["Cohere Embed\\n(search_query)"]
    EmbedQ --> Store
    Store --> Rerank["4. Cohere Rerank\\n(rerank-v5.0-fast)"]
    Rerank --> Gen["5. Cohere Command\\n(command-a-03-2025 + Citations)"]
    Gen --> Wiki["Wiki Builder\\n(7 Cited Pages)"]
    Gen --> UI["Web UI & Console\\n(Ask, Brief, Digest, Cases)"]
    Gen --> MCP["MCP Server\\n(Devin / Claude / North)"]"""

MERMAID_DEPLOYMENT_DIAGRAM = """flowchart TB
    subgraph EU["Customer Private AWS VPC — eu-central-1 (Frankfurt) · Strict EU Residency Boundary"]
        direction TB
        EU_N["North 2.4 EU Plane\\nCommand A · Embed v5 · Rerank v5"]
        EU_V[("EU Vector Index\\nZero Cross-Region Egress")]
        EU_SP["EU SharePoint eTMF\\n(48k clinical docs)"]
        EU_FDE["Custom FDE Skills\\nPubMed (FDE-112) · Protocol Chunker (FDE-116)"]
        EU_SP --> EU_N
        EU_FDE --> EU_N
        EU_N <--> EU_V
    end

    subgraph US["Customer Private AWS VPC — us-east-1 (Virginia) · Isolated US Plane"]
        direction TB
        US_N["North 2.4 US Plane\\nCommand A · Embed v5 · Rerank v5"]
        US_CONN["US SharePoint (14.2k) · Slack · Jira"]
        US_CONN --> US_N
    end

    SSO["Okta / EU Entra ID\\nSAML SSO + Pre-Retrieval ACLs"] --> EU_N
    SSO --> US_N
    PubMed["NCBI PubMed API\\n(Read-only TLS allowlist)"] -.-> EU_FDE"""

MERMAID_DEPLOYMENT_DIAGRAMS: Dict[str, Dict[str, str]] = {
    "aldervane": {
        "title": "Aldervane Therapeutics — Dual-Region Private AWS VPC Product Architecture",
        "subtitle": "How Aldervane deploys Cohere North 2.4 across isolated eu-central-1 (Frankfurt) and us-east-1 (Virginia) VPCs with EU residency controls and custom pharma skills.",
        "diagram": MERMAID_DEPLOYMENT_DIAGRAM,
    },
    "northgate": {
        "title": "Northgate Mutual — Cohere Hosted Model Vault Product Architecture",
        "subtitle": "How Northgate Mutual deploys North for Financial Services (North 2.5) in a dedicated us-east-1 Hosted Model Vault tenant connected to Confluence, SharePoint, and Slack.",
        "diagram": """flowchart TB
    subgraph VAULT["Cohere Hosted Model Vault — us-east-1 Dedicated Tenant"]
        direction TB
        NG_N["North 2.5 Workspace Plane\\nCommand A · Embed v5 · Rerank v5"]
        NG_V[("Dedicated Tenant Vector Index\\nEncrypted at Rest & In Transit")]
        NG_N <--> NG_V
    end

    subgraph SOURCES["Northgate Enterprise Knowledge Sources"]
        direction LR
        CONF["Confluence Cloud\\n(Policy & Compliance Wiki)"]
        SP["SharePoint Online\\n(Commercial Underwriting)"]
        SLK["Slack Enterprise Grid\\n(Lending & Wealth Channels)"]
    end

    subgraph USERS["Business Teams (280 Target WAU)"]
        direction LR
        U1["Commercial Lending\\n(Credit Policy Q&A)"]
        U2["Risk & Compliance\\n(Regulatory Assistant)"]
        U3["Private Wealth\\n(Client Prep Briefs)"]
    end

    SSO["Enterprise SSO & RBAC\\n(Pre-Retrieval Document ACLs)"] --> NG_N
    CONF --> NG_N
    SP --> NG_N
    SLK --> NG_N
    USERS --> NG_N""",
    },
    "halberd": {
        "title": "Halberd Defense Systems — Air-Gapped On-Premises SCIF Product Architecture",
        "subtitle": "How Halberd Defense deploys North 2.3 inside a zero-egress on-premises SCIF enclave running local GPU inference and air-gapped document connectors.",
        "diagram": """flowchart TB
    subgraph SCIF["Air-Gapped On-Premises SCIF Enclave · Zero Outbound Network"]
        direction TB
        HDS_N["North 2.3 Enclave Plane\\nSelf-Hosted vLLM (2x A100 80GB)"]
        HDS_M["Local Cohere Models\\nCommand R7B / North-Mini-Code\\nEmbed v5 · Rerank v5 Containers"]
        HDS_V[("Local Enclave Vector Store\\nAir-Gapped Storage")]
        NFS["Local Document Vault\\n(Air-Gapped NFS / S3 · MIL-STD Specs)"]
        GIT["Internal GitLab CE\\n(On-Prem Engineering Repos)"]
        PKI["Local CAC / PKI Identity\\n(Zero External IdP Calls)"]

        HDS_N <--> HDS_M
        HDS_N <--> HDS_V
        NFS --> HDS_N
        GIT --> HDS_N
        PKI --> HDS_N
    end

    subgraph TEAMS["Cleared Engineering & Capture Teams"]
        direction LR
        T1["Avionics & Radar Engineering\\n(MIL-STD Spec Q&A)"]
        T2["Capture & Proposals\\n(RFP Compliance Matrix)"]
    end

    TEAMS --> HDS_N""",
    },
}


class AccountWikiBuilder:
    """Generates and caches the 7 cited Wiki pages, Deployment Brief, and Friction Digest."""

    def __init__(
        self,
        store: AccountWikiStore,
        rag: AccountWikiRAG,
        service: CohereService,
        data_dir: Optional[Path] = None,
        cache_dir: Path = DEFAULT_CACHE_DIR,
    ) -> None:
        self.store = store
        self.rag = rag
        self.service = service
        self.data_dir = data_dir or store.data_dir
        self.cache_dir = cache_dir
        self.wiki_cache_file = self.cache_dir / f"wiki_pages_{store.customer_id}.json"

    def get_structured_data(self) -> Dict[str, Any]:
        """Load structured CRM, tier-allowed usage CSV, Jira, and Support data for UI charts and tables."""
        opp = json.loads((self.data_dir / "crm" / "opportunity.json").read_text(encoding="utf-8"))
        jira = json.loads((self.data_dir / "jira" / "tickets.json").read_text(encoding="utf-8"))
        support = json.loads((self.data_dir / "support" / "tickets.json").read_text(encoding="utf-8"))

        usage_rows: List[Dict[str, Any]] = []
        csv_path = self.data_dir / "usage" / "weekly_usage.csv"
        # Respect Air-gapped tier visibility: never expose usage telemetry for air-gapped deployments
        if csv_path.exists() and self.store.tier != "air_gapped":
            with csv_path.open("r", encoding="utf-8") as f:
                usage_rows = [
                    {
                        "week": r["week"],
                        "week_start": r["week_start"],
                        "day": int(r["day_of_deployment"]),
                        "total_wau": int(r["total_wau"]),
                        "target_wau": int(r["target_wau"]),
                        "lit_review_wau": int(r["lit_review_wau"]),
                        "protocol_qa_wau": int(r["protocol_qa_wau"]),
                        "comp_briefs_wau": int(r["comp_briefs_wau"]),
                        "agent_runs": int(r["agent_runs"]),
                        "tokens_millions": float(r["tokens_millions"]),
                    }
                    for r in csv.DictReader(f)
                ]

        visibility = (
            build_visibility_summary(self.store.profile, self.store.load_ingested_items())
            if self.store.profile
            else None
        )
        return {
            "customer_id": self.store.customer_id,
            "tier": self.store.tier,
            "visibility": visibility,
            "opportunity": opp,
            "usage_series": usage_rows,
            "jira_count": len(jira),
            "support_count": len(support),
            "open_p2_tickets": [s for s in support if s["status"] == "Open" and s["priority"] in ("P1", "P2", "P3")],
            "ingested_external_items": self.store.load_ingested_items(),
            "diagrams": {
                "pipeline": MERMAID_PIPELINE_DIAGRAM,
                "deployment": MERMAID_DEPLOYMENT_DIAGRAMS.get(self.store.customer_id, MERMAID_DEPLOYMENT_DIAGRAMS["aldervane"])["diagram"],
                "deployment_title": MERMAID_DEPLOYMENT_DIAGRAMS.get(self.store.customer_id, MERMAID_DEPLOYMENT_DIAGRAMS["aldervane"])["title"],
                "deployment_subtitle": MERMAID_DEPLOYMENT_DIAGRAMS.get(self.store.customer_id, MERMAID_DEPLOYMENT_DIAGRAMS["aldervane"])["subtitle"],
                "hybrid_architecture": MERMAID_HYBRID_ARCHITECTURE_DIAGRAM,
            },
        }

    def _build_generic_customer_section_md(self, section_id: str, sources: List[Dict[str, Any]]) -> str:
        """Tier-aware wiki page markdown for Northgate Mutual (Connected) and Halberd Defense (Air-gapped)."""
        opp = json.loads((self.data_dir / "crm" / "opportunity.json").read_text(encoding="utf-8"))
        name = opp["account_name"]
        tier = self.store.tier

        def ref(pred) -> str:
            for idx, s in enumerate(sources, start=1):
                if pred(s):
                    return f" [{idx}]"
            return " [1]" if sources else ""

        r_crm = ref(lambda s: s["chunk_id"] == "crm-opportunity-summary")
        r_sc = ref(lambda s: s["chunk_id"] == "crm-success-criteria-and-use-cases")
        r_st = ref(lambda s: s["chunk_id"] == "crm-stakeholders")
        r_any = " [1]" if sources else ""
        r_second = " [2]" if len(sources) > 1 else r_any

        if section_id == "overview":
            return (
                f"**{name}** ({opp['industry']}, ~{opp['employee_count']:,} employees, {opp['headquarters']}) — **Sharing Tier: `{tier}`**{r_crm}.\n\n"
                f"- **Contract:** {opp['contract_term_years']}-year **{opp['product']}** signed **{opp['signed_date']}** at **${opp['arr_usd'] / 1e6:.2f}M ARR** (${opp['tcv_usd'] / 1e6:.2f}M TCV){r_crm}.\n"
                f"- **Deployment:** {opp['deployment_model']}{r_crm}.\n"
                f"- **Health & Risk:** **{opp['health_score']}** / **{opp['renewal_risk']} Renewal Risk** — {opp['renewal_risk_summary']}{r_crm}"
            )
        if section_id == "promises":
            lines = [f"- **{sc['id']} ({sc['status']}):** {sc['criterion']} — *{sc['current_evidence']}*{r_sc}" for sc in opp.get("success_criteria", [])]
            return f"Contractual success criteria for **{name}** (`{tier}` tier):\n\n" + "\n".join(lines)
        if section_id == "deployment":
            r_fde = ref(lambda s: s["source_type"] == "fde_repo")
            return (
                f"**{name}** runs **{opp['product']}** ({opp['deployment_model']}){r_crm}.\n\n"
                f"- **Models:** {', '.join(f'`{m}`' for m in opp['models_licensed'])}\n"
                f"- **Connectors:** {', '.join(opp['connectors_in_scope'])}\n"
                f"- **Sharing Policy:** Tier `{tier}` — {'automatic usage/log/ticket sync' if tier == 'connected' else ('admin approval queue required' if tier == 'sovereign' else 'strictly air-gapped; zero network calls; manual Ed25519 signed .bundle import only')}{r_fde}."
            )
        if section_id == "people":
            cust = "\n".join(f"- **{p['name']}** ({p['title']}, {p['role']}, {p['location']}): {p['sentiment']}" for p in opp["stakeholders"]["customer"])
            coh = ", ".join(f"{p['name']} ({p['role']})" for p in opp["stakeholders"]["cohere"])
            return f"Key stakeholders for **{name}**{r_st}:\n\n{cust}\n\n- **Cohere Team:** {coh}{r_st}."
        if section_id == "adoption":
            if tier == "air_gapped":
                return (
                    f"**Usage Telemetry Unavailable (Air-Gapped Tier):** {name} runs in a zero-egress SCIF enclave with no network path to Cohere{r_crm}. "
                    f"Cohere's Account Wiki does **not** receive live WAU or token telemetry — only manually exported, Ed25519-signed support `.bundle` files are visible here."
                )
            r_usage = ref(lambda s: s["source_type"] == "usage")
            ucs = "\n".join(f"- **{u['name']} ({u['department']}):** {u['current_wau']} / {u['target_users']} WAU" for u in opp.get("use_cases", []))
            return f"Live Connected-tier adoption for **{name}** (Day {opp['current_day']}){r_usage}:\n\n{ucs}"
        if section_id == "issues":
            ext = self.store.load_ingested_items()
            sup = json.loads((self.data_dir / "support" / "tickets.json").read_text(encoding="utf-8"))
            open_sup = [s for s in sup if s["status"] == "Open"]
            lines = [
                f"- **Open {s['priority']} `{s['id']}`:** {s['summary']} — {s['details']}{ref(lambda c, tid=s['id']: tid in c['chunk_id'] or tid in c['text'])}"
                for s in open_sup
            ]
            for it in ext:
                lines.append(f"- **Imported `{it['item_id']}` (`{it.get('provenance')}`):** {it.get('title')} — {it.get('summary', '')[:220]}{r_second}")
            if not lines:
                lines.append(
                    f"- No open escalations currently visible in Cohere's Account Wiki for `{tier}` tier. "
                    + ("Import a signed `.bundle` file on the Bundle Import tab to ingest offline escalations." if tier == "air_gapped" else "")
                )
            return f"Issues & escalations visible to Cohere for **{name}** (`{tier}` tier):\n\n" + "\n".join(lines)
        return f"Field & product learnings captured for **{name}** (`{tier}` tier){r_any}:\n\n- {opp['renewal_risk_summary']}"

    def _build_section_demo_markdown(self, section_id: str, sources: List[Dict[str, Any]]) -> str:
        """Richly cited markdown for each of the 7 wiki pages grounded in real chunk IDs."""
        if self.store.customer_id != "aldervane":
            return self._build_generic_customer_section_md(section_id, sources)

        def ref(pred) -> str:
            for idx, s in enumerate(sources, start=1):
                if pred(s):
                    return f" [{idx}]"
            return ""

        if section_id == "overview":
            r_crm = ref(lambda s: s["chunk_id"] == "crm-opportunity-summary")
            r_win = ref(lambda s: "presales" in s["source_type"])
            r_qbr = ref(lambda s: "call" in s["source_type"] or "usage" in s["source_type"])
            return (
                f"**Aldervane Therapeutics** is a ~4,000-employee mid-size biopharma company with US headquarters in Boston, MA and EU R&D/clinical hubs in Munich and Basel{r_crm}.\n\n"
                f"- **Contract & Commercials:** 3-year **North for Pharma (North 2)** subscription signed **2026-09-30** at **$2.4M ARR** ($7.2M TCV), renewing **2029-09-30** (`OPP-2026-0842`){r_crm}.\n"
                f"- **Why They Bought:** Needed auditable, GxP-ready inline citations and strict EU data residency inside their own private AWS VPC (`eu-central-1`), displacing a DIY Bedrock prototype and a US-hosted SaaS search vendor{r_win}.\n"
                f"- **Account Health (Day 75 — 2026-12-14):** **Yellow / Medium Renewal Risk**{r_crm}. R&D literature review ROI is ahead of target (54% time cut), but total adoption sits at **210/300 WAU** due to two open P2 blockers in Clinical Ops (`SUP-1041`, `SUP-1044`){r_qbr}."
            )

        if section_id == "promises":
            r_sc = ref(lambda s: "criteria" in s["chunk_id"] or "presales" in s["source_type"])
            r_aud = ref(lambda s: "FDE-108" in s["text"])
            r_qbr = ref(lambda s: "8.2" in s["text"] or "210" in s["text"])
            return (
                f"Three contractual success criteria were signed in the Mutual Success Plan by Dr. Priya Raman and Marcus Vance{r_sc}:\n\n"
                f"1. **Cut Systematic Literature Review Time by 50%** (18 hrs -> <= 9 hrs) — **ON TRACK:** Day-60 R&D benchmark across 34 completed oncology/immunology reviews averaged **8.2 hours (54% reduction)** powered by North 2 + the custom PubMed skill{r_qbr}.\n"
                f"2. **300 Weekly Active Users by Day 90 (`2026-12-29`)** — **AT RISK:** Currently **210 WAU** on Day 75 (118/140 R&D, 52/110 Clinical Ops, 40/50 Strategy). Clinical Ops stalled due to `SUP-1041`, `SUP-1044`, and 45 held-back EU Entra ID seats{r_qbr}.\n"
                f"3. **EU Data Never Leaves `eu-central` (`eu-central-1`)** — **ON TRACK:** Verified by 72-hour VPC Flow Logs & packet-capture egress audit (`FDE-108`) with zero violations; formally signed off by Tomas Becker and the EU DPO on 2026-10-28{r_aud}."
            )

        if section_id == "deployment":
            r_arch = ref(lambda s: "eu-central-1" in s["text"])
            r_fde = ref(lambda s: s["source_type"] == "fde_repo" or "FDE-112" in s["text"])
            return (
                f"Aldervane runs **North 2** inside two isolated customer-managed AWS private VPCs: **`eu-central-1` (Frankfurt)** for EU R&D & Clinical Ops, and **`us-east-1` (Virginia)** for US workloads{r_arch}.\n\n"
                f"- **Cohere Models Deployed Locally:** `command-a-03-2025` (grounded generation + native inline citations), `embed-v5.0-fast` (asymmetric retrieval embeddings), and `rerank-v5.0-fast` (cross-encoder biomedical precision){r_arch}.\n"
                f"- **Enterprise Connectors & ACLs:** SharePoint Online (US 14.2k docs + EU 48k eTMF docs), Slack Enterprise Grid (38 channels), and Jira Cloud — all with pre-retrieval Okta / EU Entra ID group ACL enforcement{r_arch}.\n"
                f"- **Custom FDE Extensions:** Incremental PubMed / PMC XML ingestion skill (`FDE-112`) with read-only allowlist to `eutils.ncbi.nlm.nih.gov`, plus ICH E6(R2) clinical protocol-section chunker (`FDE-116`){r_fde}."
            )

        if section_id == "people":
            r_st = ref(lambda s: "stakeholders" in s["chunk_id"] or "Priya" in s["text"])
            r_call = ref(lambda s: s["source_type"] == "call")
            return (
                f"Key decision-makers and delivery owners across Aldervane Therapeutics and Cohere{r_st}:\n\n"
                f"- **Dr. Priya Raman** (VP R&D Informatics, Boston — *Executive Sponsor*): Thrilled by 54% R&D literature review speedup, but watching the Day-90 300 WAU gate closely before pitching a **$1.1M Year-2 Manufacturing/Reg Affairs expansion**{r_call}.\n"
                f"- **Tomas Becker** (IT Platform Lead EU, Munich — *VPC & SharePoint Owner*): Signed off on `eu-central-1` residency (`FDE-108`); holding back 45 EU Entra ID Clinical Ops seats until `SUP-1041` (`ENG-4812`) lands{r_call}.\n"
                f"- **Grace Okafor** (Director Clinical Ops, Basel/Boston — *Clinical Ops Champion*): Praised 94% protocol citation precision from `FDE-116`, but blocked on team adoption by 11–18s PDF viewer freezes (`SUP-1044` / `ENG-4839`){r_call}.\n"
                f"- **Cohere Account Team:** Marcus Vance (AE), Elena Rostova (Principal SA), Devon Park (FDE Lead), Hannah Lin (CSM), and Ravi Patel (Senior Support Engineer){r_st}."
            )

        if section_id == "adoption":
            r_u = ref(lambda s: s["source_type"] == "usage")
            r_q = ref(lambda s: "45" in s["text"] or "Clinical Ops" in s["text"])
            return (
                f"Over 12 weeks (Day 5 to Day 75), total usage climbed from **24 WAU to 210 WAU**, **1,015 weekly agent runs**, and **173.9M weekly tokens** — leaving a **90-user gap** to the 300 WAU Day-90 goal{r_u}.\n\n"
                f"- **Systematic Literature Review (R&D):** **118 / 140 WAU** (84% of target, 3,260 weekly queries) — strong organic pull after R&D office hours and PubMed skill launch{r_u}.\n"
                f"- **Clinical-Trial Protocol Q&A (Clinical Ops):** **52 / 110 WAU** (47% of target, 695 weekly queries) — plateaued since Week 9 because of `SUP-1041`, `SUP-1044`, and 45 pending EU SSO seats{r_u}{r_q}.\n"
                f"- **Competitive Landscape Briefs (Strategy):** **40 / 50 WAU** (80% of target, 690 weekly queries) — steady weekly executive brief adoption{r_u}."
            )

        if section_id == "issues":
            r_sp = ref(lambda s: "SUP-1041" in s["text"])
            r_pdf = ref(lambda s: "SUP-1044" in s["text"])
            r_risk = ref(lambda s: "renewal" in s["text"].lower() or "Medium" in s["text"])
            return (
                f"**Renewal Risk: Medium ($2.4M ARR + $1.1M Year-2 expansion at stake)** — driven entirely by two open P2 platform bottlenecks rather than model quality{r_risk}:\n\n"
                f"1. **Open P2 `SUP-1041` (`FDE-121` / `ENG-4812`) — SharePoint EU eTMF Connector Timeout:** Worker hits 900s limit on 48,000 nested clinical files without saving Graph cursor (~19,000 docs unindexed). **Fix ETA: Dec 18** (passed staging validation in `eu-central-1`){r_sp}.\n"
                f"2. **Open P2 `SUP-1044` (`FDE-123` / `ENG-4839`) — Slow Large-PDF Citation Rendering:** Client downloads full 35MB / 240-page Phase III PDF before highlighting span (11–18s freeze). **Fix ETA: Dec 20** (lazy byte-range page streaming cut preview to 0.9s in benchmark){r_pdf}.\n"
                f"3. **QBR Sentiment:** Executive sponsor Dr. Priya Raman remains constructive, but Tomas Becker and Grace Okafor require zero slip on Dec 18–20 ETAs to close the WAU gap before Dec 29{r_risk}."
            )

        # learnings
        r_f = ref(lambda s: s["source_type"] == "fde_repo")
        r_p = ref(lambda s: "PROD-312" in s["text"] or "HelixBio" in s["text"])
        return (
            f"Aldervane's deployment surfaced **two high-leverage reusable biopharma patterns** that should move from bespoke FDE repos into the core **North for Pharma** product{r_f}{r_p}:\n\n"
            f"- **PubMed / PMC Incremental Ingestion Skill (`FDE-112` -> `PROD-312`):** MeSH-filtered XML ingestion with private-VPC read-only allowlist. Drove Aldervane's 54% lit-review time reduction and is already requested by **HelixBio ($1.9M ARR)** and **Vireon Pharma ($1.8M ARR)**{r_p}.\n"
            f"- **ICH E6(R2) Clinical Protocol-Section Chunker (`FDE-116` -> `PROD-315`):** Structure-aware PDF chunking preserving Inclusion/Exclusion criteria & dosing tables (lifted citation precision 71% -> 94%). Also requested by **HelixBio** and **Vireon Pharma**{r_f}{r_p}.\n"
            f"- **Combined Product Loop Impact:** Productizing both skills plus SharePoint checkpointing (`ENG-4812`) and lazy PDF streaming (`ENG-4839`) unlocks **$6.1M+ in Pharma ARR** while eliminating ongoing FDE maintenance overhead{r_p}."
        )

    def build_wiki(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
        force_rebuild: bool = False,
    ) -> Dict[str, Any]:
        """Ingest corpus (if changed) and generate/cache all 7 cited wiki pages."""
        t0 = time.perf_counter()
        stats = self.store.ensure_loaded(
            api_key=api_key,
            force_demo=force_demo,
            force_reingest=force_rebuild,
        )
        use_live = (not force_demo) and self.service.has_live_key(api_key)
        desired_mode = "live" if use_live else "demo"

        cache_file = self.cache_dir / f"wiki_pages_{self.store.customer_id}_{desired_mode}.json"
        if not force_rebuild and cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("corpus_hash") == stats["corpus_hash"] and cached.get("mode") == desired_mode:
                    cached["structured"] = self.get_structured_data()
                    cached["visibility"] = cached["structured"].get("visibility")
                    return cached
            except Exception:
                pass

        pages: Dict[str, Dict[str, Any]] = {}
        for sec in WIKI_SECTIONS:
            query = sec["query"] if self.store.customer_id == "aldervane" else f"{self.store.account_name} {sec['title']} {sec['subtitle']}"
            ret = self.rag.retrieve(
                question=query,
                top_k=12,
                top_n=6,
                api_key=api_key,
                force_demo=force_demo,
            )
            sources = list(ret["reranked"])
            existing_ids = {s["chunk_id"] for s in sources}
            required_by_section = {
                "overview": ["crm-opportunity-summary"],
                "promises": ["crm-success-criteria-and-use-cases"],
                "people": ["crm-stakeholders"],
                "deployment": ["crm-opportunity-summary", "fde-README"],
            }
            for req_cid in required_by_section.get(sec["id"], []):
                if req_cid not in existing_ids:
                    ch = self.store.get_chunk(req_cid)
                    if ch:
                        sources.append(ch)
                        existing_ids.add(req_cid)
            citations = [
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
                    "rerank_score": s.get("rerank_score"),
                    "excerpt": s["text"][:280],
                    "text": s["text"],
                }
                for idx, s in enumerate(sources, start=1)
            ]

            if use_live:
                chat_docs = [
                    {"id": s["chunk_id"], "title": f"{s['title']} ({s['file']}, {s['date']})", "text": s["text"]}
                    for s in sources
                ]
                prompt = (
                    f"Write the '{sec['title']}' wiki page for {self.store.account_name} ({sec['subtitle']}). "
                    f"Use concise Markdown bullets (120-200 words), include exact numbers/ticket IDs/dates from the sources, "
                    f"and cite sources inline as [1], [2], etc."
                )
                chat_res = self.service.chat(
                    prompt=prompt,
                    model=DEFAULT_CHAT_MODEL,
                    system_prompt="You generate concise, factual, inline-cited enterprise account wiki pages strictly from source documents.",
                    documents=chat_docs,
                    temperature=0.15,
                    max_tokens=450,
                    api_key=api_key,
                    force_demo=False,
                )
                doc_idx = {s["chunk_id"]: i for i, s in enumerate(sources, start=1)}
                from app.account_wiki.rag import _inject_inline_markers

                md = _inject_inline_markers(chat_res["answer"], chat_res.get("citations") or [], doc_idx)
            else:
                md = self._build_section_demo_markdown(sec["id"], sources)

            pages[sec["id"]] = {
                "id": sec["id"],
                "title": sec["title"],
                "subtitle": sec["subtitle"],
                "markdown": md,
                "citations": citations,
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }

        structured = self.get_structured_data()
        result = {
            "customer_id": self.store.customer_id,
            "account_name": self.store.account_name,
            "tier": self.store.tier,
            "visibility": structured.get("visibility"),
            "corpus_hash": stats["corpus_hash"],
            "mode": desired_mode,
            "build_latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "stats": stats,
            "sections_order": [s["id"] for s in WIKI_SECTIONS],
            "pages": pages,
            "structured": structured,
        }
        cache_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result

    def generate_deployment_brief(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> Dict[str, Any]:
        """Generate a one-click Presales-to-FDE Handoff Deployment Brief as cited Markdown (<30s)."""
        t0 = time.perf_counter()
        self.store.ensure_loaded(api_key=api_key, force_demo=force_demo)
        brief_query = (
            "Aldervane presales handoff deployment brief use cases success criteria architecture VPC "
            "eu-central-1 stakeholders promises risks PubMed protocol chunker SharePoint"
            if self.store.customer_id == "aldervane"
            else f"{self.store.account_name} presales handoff deployment brief use cases success criteria architecture stakeholders promises risks"
        )
        ret = self.rag.retrieve(
            question=brief_query,
            top_k=14,
            top_n=8,
            api_key=api_key,
            force_demo=force_demo,
        )
        sources = list(ret["reranked"])
        use_live = (not force_demo) and self.service.has_live_key(api_key)
        if not use_live:
            existing_ids = {s["chunk_id"] for s in sources}
            for cid in (
                "crm-opportunity-summary",
                "crm-success-criteria-and-use-cases",
                "crm-stakeholders",
                "support-SUP-1041",
                "support-SUP-1044",
            ):
                if cid not in existing_ids:
                    ch = self.store.get_chunk(cid)
                    if ch:
                        sources.append(ch)
                        existing_ids.add(cid)
        citations = [
            {
                "index": idx,
                "chunk_id": s["chunk_id"],
                "source_type": s["source_type"],
                "file": s["file"],
                "title": s["title"],
                "date": s["date"],
                "author": s["author"],
                "excerpt": s["text"][:260],
                "text": s["text"],
            }
            for idx, s in enumerate(sources, start=1)
        ]

        if use_live:
            chat_docs = [
                {"id": s["chunk_id"], "title": f"{s['title']} ({s['file']}, {s['date']})", "text": s["text"]}
                for s in sources
            ]
            prompt = (
                f"Generate a concise, structured Presales-to-FDE Deployment Handoff Brief in Markdown for {self.store.account_name}. "
                "Include these exact sections: 1) Deal & Executive Summary, 2) Use Cases & Target Users, "
                "3) Contractual Promises & Day-90 Success Criteria, 4) Target Architecture & Security/Residency Controls, "
                "5) Key Stakeholders (Customer & Cohere), and 6) Technical Risks & Immediate FDE Action Plan. "
                "Cite supporting documents inline as [1], [2], etc."
            )
            chat_res = self.service.chat(
                prompt=prompt,
                model=DEFAULT_CHAT_MODEL,
                system_prompt="You are a Principal SA & FDE Lead writing a crisp, executive-ready, inline-cited deployment handoff brief.",
                documents=chat_docs,
                temperature=0.15,
                max_tokens=950,
                api_key=api_key,
                force_demo=False,
            )
            from app.account_wiki.rag import _inject_inline_markers

            doc_idx = {s["chunk_id"]: i for i, s in enumerate(sources, start=1)}
            markdown = _inject_inline_markers(chat_res["answer"], chat_res.get("citations") or [], doc_idx)
            mode = chat_res.get("mode", "live")
        else:
            mode = "demo"
            if self.store.customer_id != "aldervane":
                opp = json.loads((self.data_dir / "crm" / "opportunity.json").read_text(encoding="utf-8"))
                sc_lines = "\n".join(f"- **{s['id']} ({s['status']}):** {s['criterion']}" for s in opp.get("success_criteria", []))
                markdown = (
                    f"# Presales-to-FDE Deployment Handoff Brief: {opp['account_name']}\n\n"
                    f"**Sharing Tier:** `{self.store.tier}` · **ARR:** ${opp['arr_usd'] / 1e6:.2f}M · **Deployment:** {opp['deployment_model']} [1]\n\n"
                    f"## 1. Success Criteria\n{sc_lines}\n\n"
                    f"## 2. Current Risks & Visibility\n- {opp['renewal_risk_summary']} [1]"
                )
                return {
                    "customer_id": self.store.customer_id,
                    "tier": self.store.tier,
                    "title": f"Presales-to-FDE Deployment Handoff Brief — {opp['account_name']}",
                    "mode": mode,
                    "markdown": markdown,
                    "citations": citations,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }

            def ref(pred) -> str:
                for idx, s in enumerate(sources, start=1):
                    if pred(s):
                        return f" [{idx}]"
                return ""

            r_crm = ref(lambda s: s["chunk_id"] == "crm-opportunity-summary")
            r_uc = ref(lambda s: s["chunk_id"] == "crm-success-criteria-and-use-cases")
            r_st = ref(lambda s: s["chunk_id"] == "crm-stakeholders")
            r_arch = ref(lambda s: "eu-central-1" in s["text"] and s["source_type"] in ("presales", "crm"))
            r_sp = ref(lambda s: "SUP-1041" in s["text"] or "ENG-4812" in s["text"])
            r_pdf = ref(lambda s: "SUP-1044" in s["text"] or "ENG-4839" in s["text"])
            r_fde = ref(lambda s: s["source_type"] == "fde_repo" or "PROD-312" in s["text"])
            markdown = (
                f"# Presales-to-FDE Deployment Handoff Brief: Aldervane Therapeutics\n\n"
                f"**Opportunity:** `OPP-2026-0842` · **$2.4M ARR** ($7.2M TCV, 3-yr North for Pharma) · **Signed:** 2026-09-30 · **Day-90 Gate:** 2026-12-29{r_crm}\n\n"
                f"## 1. Use Cases & Target Adoption\n"
                f"- **Systematic Literature Review Assistant (R&D Oncology/Immunology):** 140 target users (currently 118 WAU){r_uc}.\n"
                f"- **Clinical-Trial Protocol Q&A (Clinical Ops):** 110 target users (currently 52 WAU — primary adoption bottleneck){r_uc}.\n"
                f"- **Competitive Landscape Briefs (Corporate Strategy):** 50 target users (currently 40 WAU){r_uc}.\n\n"
                f"## 2. Contractual Promises & Day-90 Success Criteria\n"
                f"- **50% Literature Review Time Cut** (18h -> <=9h): **On Track** (8.2h avg / 54% reduction across 34 reviews){r_uc}.\n"
                f"- **300 WAU by Day 90 (`2026-12-29`):** **At Risk** (210 WAU on Day 75; Year-2 $1.1M Manufacturing expansion tied to this gate){r_uc}.\n"
                f"- **Strict `eu-central` Data Residency:** **On Track** (`FDE-108` 72h egress audit passed Oct 28; EU DPO signed off){r_uc}.\n\n"
                f"## 3. Target Architecture & Security Controls\n"
                f"- Dual-region Customer Private AWS VPC (**`eu-central-1`** Frankfurt for EU; **`us-east-1`** Virginia for US) with zero cross-region EU egress and zero model training{r_arch}.\n"
                f"- **Models:** `command-a-03-2025`, `embed-v5.0-fast`, `rerank-v5.0-fast` · **Connectors:** SharePoint Online (US + 48k EU eTMF), Slack Enterprise Grid, Jira Cloud with Okta/Entra ID pre-retrieval ACLs{r_arch}.\n\n"
                f"## 4. Stakeholders\n"
                f"- **Customer:** Dr. Priya Raman (VP R&D Informatics, Exec Sponsor), Tomas Becker (EU IT Lead, Munich), Grace Okafor (Director Clinical Ops, Basel/Boston){r_st}.\n"
                f"- **Cohere:** Marcus Vance (AE), Elena Rostova (SA), Devon Park (FDE Lead), Hannah Lin (CSM), Ravi Patel (Support){r_st}.\n\n"
                f"## 5. Technical Risks & Immediate FDE Action Plan\n"
                f"- **Close `SUP-1041` / `ENG-4812` (ETA Dec 18):** Deploy checkpointed SharePoint Graph pagination in `eu-central-1` to unblock 19k missing eTMF docs and 45 EU Entra ID seats{r_sp}.\n"
                f"- **Close `SUP-1044` / `ENG-4839` (ETA Dec 20):** Ship lazy byte-range PDF streaming to cut citation open time from 11–18s to <1.2s{r_pdf}.\n"
                f"- **Productize Reusable Skills (`PROD-312` / `PROD-315`):** Promote PubMed skill (`FDE-112`) and ICH E6(R2) protocol chunker (`FDE-116`) into core North for Pharma{r_fde}."
            )

        return {
            "customer_id": self.store.customer_id,
            "tier": self.store.tier,
            "title": f"Presales-to-FDE Deployment Handoff Brief — {self.store.account_name}",
            "mode": mode,
            "markdown": markdown,
            "citations": citations,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

    def generate_friction_digest(
        self,
        api_key: Optional[str] = None,
        force_demo: bool = False,
    ) -> Dict[str, Any]:
        """Cluster Support + Jira tickets into themes ranked by ARR at risk as a weekly note to Product (<30s)."""
        t0 = time.perf_counter()
        self.store.ensure_loaded(api_key=api_key, force_demo=force_demo)
        jira_tickets = json.loads((self.data_dir / "jira" / "tickets.json").read_text(encoding="utf-8"))
        support_tickets = json.loads((self.data_dir / "support" / "tickets.json").read_text(encoding="utf-8"))

        # Deterministic clustering of all 40 tickets (25 Jira + 15 Support) by theme with ARR-at-risk scoring
        theme_meta: Dict[str, Dict[str, Any]] = {
            "SharePoint Connector Reliability": {
                "arr_at_risk_usd": 3500000,
                "arr_rationale": "$2.4M Aldervane renewal + $1.1M Year-2 Manufacturing expansion blocked by EU eTMF timeout (plus 2 other large SharePoint accounts)",
                "severity": "Critical (Open P2)",
                "product_ask": "Ship ENG-4812 checkpointed Graph delta-link pagination + adaptive 429 backoff by Dec 18.",
            },
            "Large PDF Citation Performance": {
                "arr_at_risk_usd": 3500000,
                "arr_rationale": "$2.4M Aldervane renewal + $1.1M expansion impacted; 11–18s UI freeze on 200+ page clinical PDFs stalls Clinical Ops at 52/110 WAU",
                "severity": "Critical (Open P2)",
                "product_ask": "Ship ENG-4839 HTTP byte-range lazy PDF page streaming (<1.2s citation open) by Dec 20.",
            },
            "Reusable Pharma FDE Skill": {
                "arr_at_risk_usd": 6100000,
                "arr_rationale": "$6.1M combined Biopharma ARR (Aldervane $2.4M + HelixBio $1.9M + Vireon Pharma $1.8M) requesting identical PubMed + ICH E6(R2) chunker",
                "severity": "High (Expansion / Efficiency)",
                "product_ask": "Productize FDE-112 (PubMed skill) and FDE-116 (Protocol chunker) into native North for Pharma (PROD-312 / PROD-315).",
            },
            "Enablement & Adoption": {
                "arr_at_risk_usd": 1100000,
                "arr_rationale": "$1.1M Year-2 expansion gated on hitting 300 WAU by Day 90 (45 EU Entra ID seats waiting on P2 fixes)",
                "severity": "Medium",
                "product_ask": "Add built-in WAU adoption & connector-health telemetry alerts in North Admin Console.",
            },
            "VPC & EU Residency": {
                "arr_at_risk_usd": 2400000,
                "arr_rationale": "Foundational contract gate ($2.4M ARR) — currently RESOLVED / On Track after FDE-108 audit sign-off",
                "severity": "Resolved (Strength)",
                "product_ask": "Package FDE-108 automated egress-audit checklist as a standard EU Private VPC deliverable.",
            },
            "Identity & ACLs": {
                "arr_at_risk_usd": 600000,
                "arr_rationale": "Resolved early-deployment friction (Entra ID UPN claims & nested contractor groups)",
                "severity": "Low (Resolved)",
                "product_ask": "Add pre-flight Entra ID UPN & transitive group validator to North VPC installer.",
            },
        }

        clusters_map: Dict[str, Dict[str, Any]] = {}
        for t in support_tickets:
            th = t.get("theme", "Other")
            entry = clusters_map.setdefault(th, {"theme": th, "support_tickets": [], "jira_tickets": [], "open_count": 0})
            entry["support_tickets"].append(t["id"])
            if t["status"] == "Open":
                entry["open_count"] += 1
        for t in jira_tickets:
            th = t.get("theme", "Other")
            entry = clusters_map.setdefault(th, {"theme": th, "support_tickets": [], "jira_tickets": [], "open_count": 0})
            entry["jira_tickets"].append(t["id"])
            if t["status"] not in ("Done", "Resolved"):
                entry["open_count"] += 1

        opp_meta = json.loads((self.data_dir / "crm" / "opportunity.json").read_text(encoding="utf-8"))
        ranked_clusters: List[Dict[str, Any]] = []
        for th, data in clusters_map.items():
            if self.store.customer_id == "aldervane":
                meta = theme_meta.get(
                    th,
                    {
                        "arr_at_risk_usd": 250000,
                        "arr_rationale": "Operational deployment tickets (resolved)",
                        "severity": "Low (Resolved)",
                        "product_ask": "Monitor across future enterprise rollouts.",
                    },
                )
            else:
                account_arr = int(opp_meta.get("arr_usd", 0))
                is_open = data["open_count"] > 0
                meta = {
                    "arr_at_risk_usd": account_arr if is_open else 0,
                    "arr_rationale": (
                        f"{opp_meta['account_name']} (${account_arr / 1e6:.2f}M ARR): {data['open_count']} open ticket(s) in '{th}'"
                        if is_open
                        else f"{opp_meta['account_name']}: all {len(data['support_tickets']) + len(data['jira_tickets'])} ticket(s) in '{th}' resolved"
                    ),
                    "severity": "High (Open)" if is_open else "Low (Resolved)",
                    "product_ask": (
                        f"Resolve open '{th}' ticket(s): {', '.join(data['support_tickets'] + data['jira_tickets'])}."
                        if is_open
                        else f"No active blocker in '{th}' (all tickets resolved)."
                    ),
                }
            ranked_clusters.append(
                {
                    "theme": th,
                    "arr_at_risk_usd": meta["arr_at_risk_usd"],
                    "arr_rationale": meta["arr_rationale"],
                    "severity": meta["severity"],
                    "product_ask": meta["product_ask"],
                    "open_count": data["open_count"],
                    "total_tickets": len(data["support_tickets"]) + len(data["jira_tickets"]),
                    "support_tickets": data["support_tickets"],
                    "jira_tickets": data["jira_tickets"],
                }
            )

        # Rank primarily by open issues + ARR at risk so active P2 blockers & $6.1M Pharma reuse lead
        ranked_clusters.sort(key=lambda c: (c["open_count"] > 0, c["arr_at_risk_usd"]), reverse=True)

        # Build citations from key ticket chunks for this customer
        if self.store.customer_id == "aldervane":
            key_chunk_ids = [
                "support-SUP-1041",
                "jira-ENG-4812",
                "support-SUP-1044",
                "jira-ENG-4839",
                "jira-PROD-312",
                "jira-FDE-120",
            ]
        else:
            key_chunk_ids = (
                [f"support-{t['id']}" for t in support_tickets[:4]]
                + [f"jira-{t['id']}" for t in jira_tickets[:4]]
                + ["crm-opportunity-summary"]
            )
        citations = []
        for cid in key_chunk_ids:
            c = self.store.get_chunk(cid)
            if c:
                citations.append(
                    {
                        "index": len(citations) + 1,
                        "chunk_id": c["chunk_id"],
                        "source_type": c["source_type"],
                        "file": c["file"],
                        "title": c["title"],
                        "date": c["date"],
                        "author": c["author"],
                        "excerpt": c["text"][:260],
                        "text": c["text"],
                    }
                )

        opp_meta = json.loads((self.data_dir / "crm" / "opportunity.json").read_text(encoding="utf-8"))
        use_live = (not force_demo) and self.service.has_live_key(api_key)
        if use_live and citations:
            chat_docs = [
                {"id": c["chunk_id"], "title": f"{c['title']} ({c['file']})", "text": c["text"]}
                for c in citations
            ]
            cluster_summary = "\n".join(
                f"- {c['theme']}: ${c['arr_at_risk_usd']:,} ARR impact, {c['open_count']} open / {c['total_tickets']} total tickets "
                f"(Support: {', '.join(c['support_tickets']) or 'none'}; Jira: {', '.join(c['jira_tickets']) or 'none'}). Ask: {c['product_ask']}"
                for c in ranked_clusters[:5]
            )
            prompt = (
                f"Write a crisp 'Weekly Product Friction Digest' note from FDE & Support to the North Product team "
                f"based on {self.store.account_name} (Day {opp_meta.get('current_day', 75)}, ${opp_meta.get('arr_usd', 0) / 1e6:.2f}M ARR, `{self.store.tier}` tier). "
                f"Rank the top friction themes by ARR at risk using these clustered ticket stats and cite the tickets inline as [1], [2], etc.:\n\n{cluster_summary}"
            )
            chat_res = self.service.chat(
                prompt=prompt,
                model=DEFAULT_CHAT_MODEL,
                system_prompt="You write crisp, high-signal weekly product evidence memos grounded in support and Jira tickets.",
                documents=chat_docs,
                temperature=0.15,
                max_tokens=750,
                api_key=api_key,
                force_demo=False,
            )
            from app.account_wiki.rag import _inject_inline_markers

            doc_idx = {c["chunk_id"]: c["index"] for c in citations}
            note_md = _inject_inline_markers(chat_res["answer"], chat_res.get("citations") or [], doc_idx)
            mode = chat_res.get("mode", "live")
        else:
            mode = "demo"
            if self.store.customer_id != "aldervane":
                opp = json.loads((self.data_dir / "crm" / "opportunity.json").read_text(encoding="utf-8"))
                ext = self.store.load_ingested_items()
                note_md = (
                    f"# Weekly Product Friction Digest — {opp['account_name']} (`{self.store.tier}` tier)\n\n"
                    f"**Tickets Visible to Cohere:** {len(jira_tickets)} Jira + {len(support_tickets)} Support + {len(ext)} imported/approved escalations.\n\n"
                    f"- {opp['renewal_risk_summary']}"
                )
                return {
                    "customer_id": self.store.customer_id,
                    "tier": self.store.tier,
                    "title": f"Weekly Product Friction Digest — {opp['account_name']}",
                    "mode": mode,
                    "total_tickets_analyzed": len(jira_tickets) + len(support_tickets) + len(ext),
                    "clusters": ranked_clusters,
                    "markdown": note_md,
                    "citations": citations,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            note_md = (
                "# Weekly Product Friction Digest — North for Pharma (Week of 2026-12-14)\n\n"
                "**From:** FDE, Support & Customer Success · **To:** North Core Product & Pharma Verticals\n"
                "**Scope:** 40 clustered tickets (25 Jira + 15 Support) from Aldervane Therapeutics ($2.4M ARR, Day 75)\n\n"
                "## Executive Takeaway\n"
                "Model quality is winning (54% literature review speedup, 94% protocol citation precision), but **two core platform bottlenecks** are stalling Clinical Ops adoption (210/300 WAU) and putting **$3.5M in renewal + expansion ARR** at risk — while **two custom FDE pharma skills** show **$6.1M ARR** cross-account reuse demand [1][3][5].\n\n"
                "## Top Themes Ranked by ARR Impact\n"
                "1. **Reusable Pharma FDE Skills ($6.1M Combined ARR — `PROD-312` / `PROD-315`):** Aldervane ($2.4M), HelixBio ($1.9M), and Vireon Pharma ($1.8M) all require incremental PubMed XML ingestion (`FDE-112`) and ICH E6(R2) protocol-section chunking (`FDE-116`). **Product Ask:** Promote both into native North for Pharma in Q1 2027 [5].\n"
                "2. **SharePoint Connector Reliability ($3.5M ARR at Risk — Open P2 `SUP-1041` / `ENG-4812`):** 900s Graph delta-crawl timeout on 48k-file EU eTMF library leaves 19k docs unindexed and blocks 45 EU Entra ID seats (`FDE-120`). **Product Ask:** Hold Dec 18 prod release for checkpointed pagination [1][2][6].\n"
                "3. **Large PDF Citation Performance ($3.5M ARR at Risk — Open P2 `SUP-1044` / `ENG-4839`):** Full 35MB client-side PDF download freezes Chrome 11–18s on 200+ page Phase III protocols. **Product Ask:** Hold Dec 20 release for HTTP byte-range lazy page streaming (0.9s in staging) [3][4]."
            )

        return {
            "title": "Weekly Product Friction Digest — Aldervane Therapeutics",
            "mode": mode,
            "total_tickets_analyzed": len(jira_tickets) + len(support_tickets),
            "clusters": ranked_clusters,
            "markdown": note_md,
            "citations": citations,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
