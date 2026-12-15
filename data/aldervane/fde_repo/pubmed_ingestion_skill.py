"""Custom North 2 Skill: Incremental PubMed / PMC Ingestion (FDE-112).

Built by: Devon Park (Cohere FDE Lead) for Aldervane Therapeutics (2026-10-18).
Reuse signal: Identical skill requested by HelixBio and Vireon Pharma (PROD-312).

Fetches incremental PubMed abstracts and open-access PMC full-text XML matching
Aldervane's oncology & immunology MeSH queries, normalizes author/DOI/MeSH
metadata, and indexes chunks into North 2 Libraries via Cohere Embed v5.0.
Runs inside the customer's private VPC with outbound allowlist restricted to
eutils.ncbi.nlm.nih.gov (read-only public biomedical literature).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class PubMedArticle:
    pmid: str
    title: str
    abstract: str
    mesh_terms: List[str]
    published_date: str
    journal: str


def build_mesh_query(therapeutic_areas: List[str], since_date: str) -> str:
    """Construct an NCBI E-utilities date-bounded MeSH query."""
    joined = " OR ".join(f'"{area}"[MeSH Terms]' for area in therapeutic_areas)
    return f"({joined}) AND ({since_date}[PDAT] : 3000[PDAT])"


def normalize_for_north_library(article: PubMedArticle, region: str = "eu-central-1") -> Dict[str, object]:
    """Format a PubMed article with structured metadata for Cohere Embed + North 2 ACLs."""
    return {
        "doc_id": f"pubmed-{article.pmid}",
        "title": article.title,
        "text": f"{article.title}\n\nJournal: {article.journal} ({article.published_date})\n"
        f"MeSH: {', '.join(article.mesh_terms)}\n\n{article.abstract}",
        "metadata": {
            "source": "pubmed",
            "pmid": article.pmid,
            "mesh_terms": article.mesh_terms,
            "published_date": article.published_date,
            "vpc_region": region,
            "acl_groups": ["rd-oncology", "rd-immunology", "strategy"],
        },
    }
