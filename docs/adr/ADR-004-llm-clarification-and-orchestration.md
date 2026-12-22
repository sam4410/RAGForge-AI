# ADR-004: LLM Clarification Adapter & Orchestration Policy

- **Status:** Accepted
- **Date:** 2026-12-21
- **Decision Maker:** Product Owner (Manoj Sharma)

## Context

`RF-006` (`DISC-001E`) provides natural-language-to-draft extraction and focused clarification questions while strictly forbidding fabricated requirements and keeping deterministic engine logic independent of LLM SDKs.

## Decision

- Isolate all LLM interactions behind a domain-owned `ClarificationModelPort` Protocol.
- Implement verified **LangChain structured output** adapters in `RF-006` for **OpenAI** (`langchain-openai`) and **Google Gemini** (`langchain-google-genai`), recording exact official documentation URLs, package versions, and verification dates before writing integration code.
- Provide a deterministic offline fake adapter for all unit, adversarial, and CI tests; mark live provider tests with `@pytest.mark.live` (opt-in only).
- **Defer LangGraph** until a workflow genuinely requires stateful multi-step conditional orchestration (per `CLAUDE.md` simplicity rule).

## Consequences

- Deterministic discovery validation, risk scoring, constraint filtering, and candidate scoring have zero LLM SDK imports and remain 100% reproducible offline.
- Adding Anthropic, Azure OpenAI, Bedrock, or Ollama adapters later requires only implementing `ClarificationModelPort`.
