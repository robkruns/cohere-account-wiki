# Technical Win Summary & Presales-to-FDE Handoff — Aldervane Therapeutics

- **Author:** Elena Rostova (Principal Solutions Architect) & Marcus Vance (Enterprise AE)
- **Date:** 2026-09-30
- **Deal:** OPP-2026-0842 — $2.4M ARR ($7.2M TCV), 3-Year North for Pharma

## Executive Summary
Aldervane Therapeutics signed a 3-year **$2.4M ARR** agreement for **North for Pharma (North 2)** on **2026-09-30**. We displaced a DIY AWS Bedrock prototype (too slow to build ACL-aware connectors and GxP citations) and a SaaS enterprise search competitor (rejected by Tomas Becker due to US-hosted SaaS egress).

## Contractual Promises & Day-90 Success Criteria
These three commitments were explicitly written into the Executive Mutual Success Plan signed by **Dr. Priya Raman** and **Marcus Vance**:
1. **50% Reduction in Systematic Literature Review Time:** Reduce average R&D literature review cycle time from 18 hours to <= 9 hours using North 2 Literature Review agents grounded on PubMed + SharePoint.
2. **300 Weekly Active Users (WAU) by Day 90 (`2026-12-29`):** Target split is 140 R&D scientists, 110 Clinical Ops staff, and 50 Strategy/Portfolio analysts. Dr. Raman tied Year-2 expansion ($1.1M upsell to Manufacturing & Regulatory Affairs) to hitting this Day-90 adoption gate.
3. **Strict `eu-central` Data Residency:** EU clinical and R&D data never leaves Aldervane's `eu-central-1` AWS VPC. Tomas Becker requires a formal network egress audit sign-off before opening Clinical Ops production access in Basel and Munich.

## Agreed Production Architecture
- **Deployment:** Dual-region Customer Private VPC on AWS (`eu-central-1` Frankfurt for EU data plane; `us-east-1` Virginia for US data plane). No cross-region replication of EU documents or prompts.
- **Cohere Models:** `command-a-03-2025` (generation + native citations), `embed-v5.0-fast` (asymmetric `search_document` / `search_query` indexing), `rerank-v5.0-fast` (cross-encoder precision over biomedical passages).
- **Connectors:** SharePoint Online (US R&D + EU eTMF libraries), Slack Enterprise Grid, Jira Cloud — all with pre-retrieval ACL enforcement via Okta/Entra ID group sync.

## Known Technical Risks Handed Off to FDE (Devon Park)
- **PubMed Integration Gap:** Standard North connectors cover SharePoint/Slack/Jira, not incremental PubMed/PMC XML feeds. FDE will need to build a lightweight custom PubMed ingestion skill during Weeks 2–4.
- **Large Clinical Protocol PDFs:** Grace Okafor warned that Phase III protocol PDFs exceed 200 pages with multi-page dosing tables; naive fixed-size chunking splits inclusion/exclusion criteria mid-clause. FDE should build a protocol-section-aware chunker and test citation rendering performance on large PDFs.
- **EU SharePoint Scale:** Tomas Becker's EU eTMF SharePoint library has ~48,000 documents; monitor connector pagination and API throttling during initial crawl.
