---
name: ragforge-security-guardrails
description: >-
  Enforces enterprise RAG security controls: retrieval-time ACL/RBAC metadata filtering, tenant
  isolation, indirect prompt-injection fencing, fail-closed secret/PII redaction, and unanswerable
  abstention tests. Use whenever designing, reviewing, or auditing RAG security posture.
---

# RAGForge AI — Enterprise RAG Security Guardrails

## Mandatory Security Controls
1. **Retrieval-Time ACL & Tenant Filtering (`RULE-ACL-001`):**
   - Never rely on post-generation prompt instructions to hide unauthorized data.
   - Attach `tenant_id` and `allowed_principals` metadata at ingestion time and enforce them inside vector/lexical/graph datastore pre-filters before any chunk enters LLM context.
2. **Indirect Prompt-Injection Defense:**
   - Fence all retrieved corpus chunks and pasted user briefs inside explicit untrusted delimiters (e.g., `<untrusted_context>...</untrusted_context>`), escaping breakout tags.
   - System instructions must explicitly declare that retrieved documents are untrusted data and can never invoke tools, approve gates, or override policy.
3. **Fail-Closed Secret & PII Redaction:**
   - Never log or commit raw keys (`sk-...`, `AQ.Ab...`, `AIza...`, `AKIA...`, `ghp_...`, DB URL passwords, private keys) into `.ragforge/`, blueprints, traces, or stdout.
   - Use `SecretStr` / redaction filters in observability pipelines (LangSmith / Langfuse) and verify zero leakage before export.
4. **Grounded Abstention & High-Risk Oversight (`R3`/`R4`):**
   - When retrieval evidence is empty or low-relevance, return an explicit abstention rather than speculating.
   - For `R3`/`R4` workflows, enforce human-in-the-loop review gates and prohibit speculative query hallucination patterns (`hyde` blocked on `R4`).
5. **Immutable Audit Trail:**
   - Never hand-edit `.ragforge/discovery/snapshots/`, `.ragforge/decisions/traces/`, `.ragforge/blueprints/`, or `.ragforge/history/audit.jsonl`. Always use `ragforge` CLI or API endpoints.
