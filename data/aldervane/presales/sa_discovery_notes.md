# Presales SA Discovery Notes — Aldervane Therapeutics

- **Author:** Elena Rostova (Principal Solutions Architect)
- **Date:** 2026-06-24
- **Opportunity:** OPP-2026-0842 ($2.4M ARR, 3-Year North for Pharma)

## Customer Context
Aldervane Therapeutics (~4,000 employees across Boston, Munich, and Basel) is advancing six oncology and immunology assets through Phase II and Phase III trials. Their R&D Informatics team led by **Dr. Priya Raman** evaluated three enterprise AI platforms (Cohere North for Pharma, a hyperscaler DIY Bedrock stack, and an SaaS enterprise search vendor) after scientists complained that literature synthesis and clinical protocol cross-checks consumed up to two full workdays per review.

## Core Pain Points Identified
1. **R&D Literature Synthesis Bottleneck:** Oncology and immunology scientists spend an average of **18 hours per systematic literature review** across PubMed, internal SharePoint assay reports, and Slack threads. Existing keyword search misses mechanistic synonyms and fails to cite exact passages.
2. **Clinical-Trial Protocol Complexity:** **Grace Okafor's** Clinical Operations team manages 200+ page Phase II/III protocols with frequent amendments. Coordinators need instant, auditable answers on inclusion/exclusion criteria, dosing schedules, and adverse-event reporting windows — with clickable citations to the exact protocol clause for GxP inspection readiness.
3. **Corporate Strategy Competitive Briefs:** Strategy analysts manually compile competitor pipeline updates from SharePoint decks, Jira portfolio trackers, and Slack intel channels.

## Non-Negotiable Security & EU Data Residency Requirements
**Tomas Becker** (IT Platform Lead, EU — Munich) made clear that Aldervane's German Works Council and EU Data Protection Officer (DPO) will veto any SaaS solution that routes EU clinical or R&D documents through US inference endpoints:
- **Hard requirement:** All EU user data, embeddings, rerank calls, and Command inference MUST execute inside Aldervane's private AWS VPC in **`eu-central-1` (Frankfurt)**. EU data may **never leave the `eu-central` region** — not for telemetry, not for model fine-tuning, and not for fallback routing.
- **US workspace:** US R&D and Strategy workloads run in Aldervane's `us-east-1` private VPC with strict tenant/region isolation from `eu-central-1`.
- **Zero data retention / zero training:** Contractually committed in Schedule C (Data Processing Addendum).
- **Document-level ACLs:** SharePoint, Slack, and Jira permissions must be enforced pre-retrieval so blinded clinical-trial folders remain inaccessible to unauthorized staff.

## Technical Fit & Why Cohere Won Discovery
- Private VPC deployment of **North 2** with **Command (`command-a-03-2025`)**, **Embed (`embed-v5.0-fast`)**, and **Rerank (`rerank-v5.0-fast`)** directly inside Aldervane's AWS accounts.
- Native inline citations in Command satisfy Clinical Ops GxP auditability requirements without brittle prompt hacks.
- Rerank dramatically outperformed vector-only retrieval on dense biomedical terminology during the June PoC (+24% Precision@5 on blinded protocol queries).
