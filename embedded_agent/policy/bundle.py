"""Ed25519 signed .bundle creation and verification for Air-gapped exports.

Signing keys are generated at runtime into `.account_wiki_data/keys/<customer>/`
(gitignored) so no private keys are ever committed to the repository.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from embedded_agent.config import DeploymentProfile, REPO_ROOT

DEFAULT_KEYS_ROOT = REPO_ROOT / ".account_wiki_data" / "keys"
DEFAULT_PUBLIC_KEYS_ROOT = REPO_ROOT / ".account_wiki_data" / "public_keys"
DEFAULT_EXPORTS_ROOT = REPO_ROOT / ".account_wiki_data" / "exports"
DEFAULT_SAMPLE_BUNDLES_ROOT = REPO_ROOT / ".account_wiki_data" / "sample_bundles"
_SAFE_CUSTOMER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _safe_customer_key_dir(customer_id: str, keys_root: Path) -> Path:
    if not _SAFE_CUSTOMER_ID_RE.match(customer_id):
        raise ValueError(f"Invalid customer_id for key lookup: {customer_id!r}")
    root_resolved = keys_root.resolve()
    cdir = (root_resolved / customer_id).resolve()
    if root_resolved not in cdir.parents:
        raise ValueError(f"Customer key directory escapes keys_root: {customer_id!r}")
    return cdir


def ensure_customer_keypair(
    customer_id: str,
    keys_root: Path = DEFAULT_KEYS_ROOT,
    public_keys_root: Path | None = None,
) -> Tuple[Path, Path]:
    """Ensure a runtime Ed25519 keypair exists for customer_id (never committed to git)."""
    cdir = _safe_customer_key_dir(customer_id, keys_root)
    cdir.mkdir(parents=True, exist_ok=True)
    priv_path = cdir / "private.pem"
    pub_path = cdir / "public.pem"
    if not priv_path.exists() or not pub_path.exists():
        priv = Ed25519PrivateKey.generate()
        pub = priv.public_key()
        priv_bytes = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        fd = os.open(priv_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, priv_bytes)
        finally:
            os.close(fd)
        os.chmod(priv_path, 0o600)
        pub_bytes = pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        pub_path.write_bytes(pub_bytes)
    else:
        pub_bytes = pub_path.read_bytes()

    # Publish ONLY public.pem (never private.pem) to the shared public-keys directory
    pub_root = public_keys_root if public_keys_root is not None else (
        DEFAULT_PUBLIC_KEYS_ROOT if keys_root.resolve() == DEFAULT_KEYS_ROOT.resolve() else None
    )
    if pub_root is not None:
        pdir = _safe_customer_key_dir(customer_id, pub_root)
        pdir.mkdir(parents=True, exist_ok=True)
        shared_pub = pdir / "public.pem"
        if not shared_pub.exists() or shared_pub.read_bytes() != pub_bytes:
            shared_pub.write_bytes(pub_bytes)

    return priv_path, pub_path


def _canonical_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def create_signed_bundle(
    profile: DeploymentProfile,
    escalation: Dict[str, Any],
    actor: str | None = None,
    keys_root: Path = DEFAULT_KEYS_ROOT,
) -> Dict[str, Any]:
    """Create an Ed25519-signed .bundle dictionary for offline manual transfer."""
    priv_path, _pub_path = ensure_customer_keypair(profile.customer_id, keys_root=keys_root)
    priv = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
    assert isinstance(priv, Ed25519PrivateKey)

    payload = {
        "schema_version": "2.0",
        "bundle_id": escalation.get("item_id") or f"BND-{profile.customer_id.upper()}-{int(time.time())}",
        "customer_id": profile.customer_id,
        "customer_name": profile.customer_name,
        "tier": profile.tier,
        "north_version": profile.north_version,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "exported_by": actor or profile.approver_role,
        "escalation": escalation,
    }
    raw = _canonical_bytes(payload)
    sig = priv.sign(raw)
    return {
        "format": "cohere-airgapped-bundle",
        "algorithm": "ed25519",
        "key_id": profile.signing.key_id,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "signature_b64": base64.b64encode(sig).decode("ascii"),
        "payload": payload,
    }


def verify_signed_bundle(
    bundle_data: Dict[str, Any] | bytes | str,
    keys_root: Path = DEFAULT_KEYS_ROOT,
    public_keys_root: Path | None = None,
) -> Tuple[bool, Dict[str, Any], str]:
    """Verify Ed25519 signature and SHA-256 digest of a .bundle before Cohere ingestion."""
    try:
        if isinstance(bundle_data, (bytes, bytearray)):
            parsed = json.loads(bundle_data.decode("utf-8"))
        elif isinstance(bundle_data, str):
            parsed = json.loads(bundle_data)
        else:
            parsed = dict(bundle_data)
    except Exception as exc:
        return False, {}, f"Invalid bundle JSON: {exc}"

    if parsed.get("format") != "cohere-airgapped-bundle":
        return False, {}, "Unsupported bundle format header."

    payload = parsed.get("payload")
    if not isinstance(payload, dict) or not payload.get("customer_id"):
        return False, {}, "Bundle payload missing customer_id."

    customer_id = str(payload["customer_id"])
    pub_root = public_keys_root if public_keys_root is not None else (
        DEFAULT_PUBLIC_KEYS_ROOT if keys_root.resolve() == DEFAULT_KEYS_ROOT.resolve() else None
    )
    pub_path: Path | None = None
    try:
        if pub_root is not None:
            cand = _safe_customer_key_dir(customer_id, pub_root) / "public.pem"
            if cand.exists():
                pub_path = cand
        if pub_path is None:
            cand = _safe_customer_key_dir(customer_id, keys_root) / "public.pem"
            if cand.exists():
                pub_path = cand
    except ValueError as exc:
        return False, {}, str(exc)
    if pub_path is None:
        return False, {}, f"No registered public key for customer '{customer_id}'."

    raw = _canonical_bytes(payload)
    computed_sha = hashlib.sha256(raw).hexdigest()
    if parsed.get("sha256") != computed_sha:
        return False, {}, "SHA-256 integrity mismatch: bundle payload was modified after signing."

    try:
        sig = base64.b64decode(str(parsed.get("signature_b64") or ""))
        pub = serialization.load_pem_public_key(pub_path.read_bytes())
        assert isinstance(pub, Ed25519PublicKey)
        pub.verify(sig, raw)
    except (InvalidSignature, Exception):
        return False, {}, "Ed25519 cryptographic signature verification failed."

    return True, payload, "Verified Ed25519 signature and SHA-256 digest."


def ensure_halberd_sample_bundle(
    profile: DeploymentProfile,
    keys_root: Path = DEFAULT_KEYS_ROOT,
    exports_root: Path = DEFAULT_SAMPLE_BUNDLES_ROOT,
) -> Path:
    """Create Halberd's pre-exported signed escalation bundle on disk if missing or stale."""
    exports_root.mkdir(parents=True, exist_ok=True)
    bundle_path = exports_root / "halberd-escalation-2026-12-12.bundle"
    if bundle_path.exists():
        ok, _, _ = verify_signed_bundle(bundle_path.read_bytes(), keys_root=keys_root)
        if ok:
            return bundle_path

    escalation = {
        "item_id": "ESC-HDS-001",
        "category": "escalations",
        "title": "Local vLLM GPU KV-cache OOM on 128k-token technical spec PDFs (North 2.3)",
        "summary": (
            "Air-gapped enclave running North 2.3 on 2x A100 80GB nodes hits CUDA out-of-memory "
            "during 128k-token specification prefill when rerank-v5.0-fast batch=24 shares the GPU. "
            "Requesting official North 2.5 offline upgrade media with dynamic chunked prefill."
        ),
        "severity": "P2",
        "north_version": profile.north_version,
        "config_summary": {
            "tier": profile.tier,
            "north_version": profile.north_version,
            "model_backend": profile.model_backend.model_id,
            "max_num_seqs": 16,
            "max_model_len": 65536,
            "rerank_max_batch": 24,
        },
        "redacted_log_excerpts": [
            "2026-12-11T14:42:15Z WARN  [vllm-worker] host=[REDACTED_HOST] ip=[REDACTED_IP] model=command-r7b max_num_seqs=16 max_model_len=65536 gpu_mem_used=78.9GiB/80GiB",
            "2026-12-11T14:42:18Z ERROR [vllm-worker] host=[REDACTED_HOST] error=\"CUDA out of memory: KV-cache exhausted during 128k spec prefill while rerank-v5.0-fast batch=24 active on shared GPU\"",
            "2026-12-11T14:42:19Z ERROR [north-api] host=[REDACTED_HOST] user=[REDACTED_EMAIL] doc=\"[REDACTED_DOCUMENT_CONTENT]\" msg=\"Query failed with 503: local vLLM worker crashed with CUDA out of memory\"",
        ],
        "redaction_report": {
            "total_redactions": 5,
            "counts_by_category": {
                "hostnames": 3,
                "ip_addresses": 1,
                "emails": 1,
                "document_contents": 1,
            },
        },
    }
    signed = create_signed_bundle(
        profile=profile,
        escalation=escalation,
        actor=profile.approver_role,
        keys_root=keys_root,
    )
    bundle_path.write_text(json.dumps(signed, indent=2), encoding="utf-8")
    return bundle_path
