# Aldervane Therapeutics — Custom FDE Assets (`aldervane-north-skills`)

- **Owner:** Devon Park (FDE Lead, Cohere)
- **Customer:** Aldervane Therapeutics (`OPP-2026-0842`, North for Pharma — Private VPC)
- **Last Updated:** 2026-12-11

## Overview
During Weeks 2–6 of the Aldervane deployment, Forward Deployed Engineering built two domain-specific extensions to unlock R&D and Clinical Operations workflows inside Aldervane's private VPCs (`eu-central-1` and `us-east-1`):

| Asset | Jira Ticket | Purpose | Reuse Signal |
|---|---|---|---|
| `pubmed_ingestion_skill.py` | `FDE-112` | Incremental PubMed / PMC XML fetcher + MeSH metadata tagger for North 2 Libraries | **High** — Requested by 2 other pharma accounts (**HelixBio**, **Vireon Pharma**) |
| `protocol_section_chunker.py` | `FDE-116` | ICH E6(R2)-aware clinical protocol PDF chunker preserving Inclusion/Exclusion criteria & dosing tables | **High** — Requested by 2 other pharma accounts (**HelixBio**, **Vireon Pharma**) |

## Productization Recommendation (Field -> Product Loop)
Both components are currently maintained as customer-specific FDE repositories. Because **3 biopharma accounts** (Aldervane, HelixBio, Vireon Pharma — representing ~$6.1M combined ARR) need identical PubMed XML ingestion and ICH E6(R2) clinical protocol chunking, FDE has filed `PROD-312` and `PROD-315` to promote both into the native **North for Pharma** connector & Compass parser catalog in Q1 2027.
