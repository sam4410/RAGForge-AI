---
name: langgraph-stateful-rag
description: >-
  Production LangGraph v1.3+ stateful RAG orchestration: deciding LCEL vs create_agent vs
  StateGraph, implementing Corrective RAG (CRAG), Adaptive Router RAG, Graph+Vector Multi-Hop,
  HITL interrupt()/Command(resume=...) approvals, checkpointers, and RetryPolicy.
---

# LangGraph v1.x Stateful RAG Orchestration (Dec 2026 Baseline)

## Architectural Selection Rule (Never Over-Engineer)
1. **Use `langchain-core` LCEL (`|`):** Linear retrieve -> rerank -> generate pipelines (simplest, lowest latency).
2. **Use `langchain.agents.create_agent`:** Standard ReAct tool-calling with built-in v1 middleware (PII, retry, HITL, summarization).
3. **Use `langgraph` (`StateGraph`, `>=1.3.0`):** Cyclic grading loops (CRAG / Self-RAG), multi-source conditional routers, parallel `Send()` map-reduce, multi-hop graph+vector traversal, durable checkpoints, or human-in-the-loop `interrupt()` workflows.

## Production RAG Graph Patterns
1. **Corrective RAG (CRAG) Cyclic Loop:**
   - Nodes: `retrieve` -> `grade_documents` (structured boolean relevance per chunk) -> conditional edge:
     - If sufficient grounded chunks -> `generate_with_citations`
     - Else if `rewrite_count < max_rewrites` (cap at 1–2!) -> `rewrite_query` -> `retrieve`
     - Else -> `abstain_safely` (never loop infinitely or fabricate!)
2. **Adaptive / Federated Router RAG:**
   - Classify query route (`vector_policy`, `sql_readonly`, `code_repo`, `graph_multihop`) via structured output; dispatch via conditional edges or parallel `Send(...)` fan-out; merge & rerank before grounded synthesis.
3. **Human-in-the-Loop (`R3`/`R4` Consequential Workflows):**
   - Compile graph with a persistent checkpointer (`PostgresSaver` in prod, `MemorySaver` in tests).
   - Call `interrupt(review_payload)` before releasing high-risk advice or executing consequential actions; resume cleanly with `Command(resume=approved_decision)`.
4. **Reliability & Loop Prevention:**
   - Always enforce bounded recursion (`recursion_limit` + explicit `step_count` in typed `TypedDict`/`Pydantic` state).
   - Attach `RetryPolicy(max_attempts=3)` on external retriever/LLM nodes and isolate transient provider errors from graph state corruption.
