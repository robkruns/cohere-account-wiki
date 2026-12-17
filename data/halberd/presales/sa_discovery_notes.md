# SA Discovery Notes — Halberd Defense Systems

**Date:** 2026-06-10 · **Author:** Elena Rostova (SA)

## Security & Air-Gap Mandate
Halberd Defense Systems operates classified SCIF engineering networks with physically no internet route to Cohere Cloud.
- **Tier:** `air_gapped` (`deployments/halberd/profile.yaml`), running **North 2.3** offline doc pack and local GPU inference.
- **Zero Telemetry:** Cohere cannot receive usage metrics, live logs, or automated ticket feeds.
- **Support Workflow:** The embedded support agent answers locally from `docpacks/north-2.3.tar` + enclave logs. When an issue requires Cohere engineering, the ISSO exports an Ed25519-signed, redacted `.bundle` file via approved media for manual import into Cohere's Account Wiki.
