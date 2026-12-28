---
name: langsmith-observability-and-evals
description: >-
  Opt-in LangSmith v0.16+ tracing (LANGSMITH_TRACING=true), PII-safe trace redaction, versioned
  golden evaluation datasets, and layered RAG evaluators (retrieval, groundedness, citations,
  abstention, ACL security) aligned with RAGForge's EvaluationPlan.
---

# LangSmith Observability & Layered RAG Evaluation (Dec 2026 Baseline)

## 1. Opt-In, Redacted Tracing (`langsmith>=0.16.8`)
- Tracing MUST remain **strictly opt-in** (disabled by default in offline/sensitive workspaces).
- Use the modern environment variables:
  - `LANGSMITH_TRACING=true` (replaces deprecated `LANGCHAIN_TRACING_V2`)
  - `LANGSMITH_API_KEY=...` (never committed; stored in `.env` or secret manager)
  - `LANGSMITH_PROJECT=<project-name>`
- For air-gapped or strict on-premises deployments (`F4=on_premises_only`), route observability to self-hosted **Langfuse** or OpenTelemetry instead of external SaaS.
- Attach `hide_inputs` / `hide_outputs` or custom PII/secret redactors (`anonymizer`) on `Client` / `@traceable` so raw secrets and regulated PII never leave the trust boundary.

## 2. Layered RAG Evaluation (Matching RAGForge `EvaluationPlan`)
Never collapse RAG quality into a single opaque score. Evaluate each layer separately on a versioned golden dataset (`>=30–50` representative + unanswerable + adversarial queries):
1. **Retrieval Layer:** `Recall@10`, `MRR`, `NDCG@10` (deterministic against labeled chunk/doc IDs).
2. **Context Layer:** `Context Precision@5`, `Context Relevance`.
3. **Generation Layer:** `Faithfulness / Groundedness` (every claim supported by retrieved context).
4. **Citations Layer:** `Citation Attribution Accuracy` (cited doc/page exists and supports the exact claim).
5. **Operations & Safety Layer:** `Abstention Accuracy` on unanswerable queries, `ACL Leakage Rate == 0.0`, indirect prompt-injection resistance.
6. **Performance & Economics Layer:** Measured `P95 Latency (ms)` per stage and measured `$/1k queries`.

## 3. Automated Regression Gates
- Run `langsmith.evaluate(...)` (with `openevals` / deterministic custom evaluators) in CI on every prompt, chunking, retriever, or model change.
- Always compare advanced candidates (Hybrid+Rerank, CRAG, Graph+Vector) against the **simple baseline** on the exact same frozen dataset version before promoting complexity.
