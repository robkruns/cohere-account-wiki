# SA Discovery Notes — Northgate Mutual

**Date:** 2026-07-18 · **Author:** Nadia Haddad (SA)

## Customer Context
Northgate Mutual is a $18B-asset fictional regional bank headquartered in Minneapolis (~2,800 employees). They evaluated Cohere Hosted **Model Vault** (`us-east-1` dedicated tenant) to avoid managing their own GPU infrastructure while still keeping tenant isolation and zero training on bank data.

## Sharing Tier Decision: Connected
Northgate Mutual opted into the **Connected** support tier (`deployments/northgate/profile.yaml`):
- Automatic streaming of anonymized usage metrics, connector health logs, and support tickets into Cohere's Account Wiki.
- Document contents and account routing numbers remain redacted at the policy gate.
- Any user can also use the **Bypass** button to reach a Cohere Support Engineer directly.
