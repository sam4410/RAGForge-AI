# ADR-004: LLM Clarification Adapter & Orchestration Policy

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

`RF-006` (`DISC-001E`) provides natural-language-to-draft extraction and focused clarification questions while strictly forbidding fabricated requirements and keeping deterministic engine logic independent of LLM SDKs.

## Decision

- Isolate all LLM interactions behind a domain-owned `ClarificationModelPort` Protocol.
- Align all LangChain v1.x package floors, partner classes, and official documentation URLs (`https://docs.langchain.com/`) with `C:\Users\ManojSharma\AI Learning Materials\Langchain Ecosystem Guides\LangChain_Ecosystem_Comprehensive_Training_Handbook.docx` (December 2026 baseline):
  - `langchain-core>=1.8.5,<2.0.0` (verified live: `1.9.7`)
  - `langchain-openai>=1.8.8,<2.0.0` (verified live: `1.8.11`)
  - `langchain-google-genai>=4.5.4,<5.0.0` (verified live: `4.6.1`)
- Strictly forbid legacy pre-v1 APIs (`langchain_classic`, `LLMChain`, `RetrievalQA`, `AgentExecutor`, `langgraph.prebuilt.create_react_agent`) via automated CI/unit checks.
- Provide a deterministic offline fake adapter for all unit, adversarial, and CI tests; mark live provider tests with `@pytest.mark.live` (opt-in only).
- **Defer LangGraph** (`langgraph>=1.3.0,<2.0.0`) until a workflow genuinely requires stateful multi-step conditional orchestration (per `CLAUDE.md` simplicity rule).

## Consequences

- Deterministic discovery validation, risk scoring, constraint filtering, and candidate scoring have zero LLM SDK imports and remain 100% reproducible offline.
- Adding Anthropic, Azure OpenAI, Bedrock, or Ollama adapters later requires only implementing `ClarificationModelPort`.
