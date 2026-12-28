---
name: langchain-v1-core-and-models
description: >-
  Verified December 2026 LangChain v1.x core abstractions, provider integrations (OpenAI, Google
  Gemini, Anthropic, Ollama), Runnable LCEL pipelines, structured output, retries/fallbacks, and
  prompt-injection fencing. Use when writing or reviewing LangChain v1.x model/prompt code.
---

# LangChain v1.x Core, Models & Prompt Engineering (Dec 2026 Baseline)

## Verified Package Baseline (Python 3.12+)
- `langchain>=1.5.3,<2.0.0` (high-level agents & middleware)
- `langchain-core>=1.8.5,<2.0.0` (Runnable bus, ChatPromptTemplate, Document, BaseRetriever)
- `langchain-openai>=1.8.8,<2.0.0` (`ChatOpenAI`, `OpenAIEmbeddings`)
- `langchain-google-genai>=4.5.4,<5.0.0` (`ChatGoogleGenerativeAI`, `GoogleGenerativeAIEmbeddings`)
- `langchain-anthropic>=1.4.0,<2.0.0`, `langchain-ollama>=1.1.0,<2.0.0` (on-prem / air-gapped)
- Official unified docs: `https://docs.langchain.com/`

## Strictly Banned Legacy v0.x Patterns
Never emit these deprecated symbols:
- `LLMChain`, `SequentialChain`, `RetrievalQA`, `ConversationalRetrievalChain`, `AgentExecutor`
- `from langchain.chains ...`, `from langchain.llms ...`, `from langchain.chat_models ...`
- Legacy env var `LANGCHAIN_TRACING_V2` (use `LANGSMITH_TRACING=true` instead)

## Production Patterns
1. **Provider-Portable Chat Models:**
   - Use `init_chat_model("openai:gpt-4.1-mini")` or explicit `ChatOpenAI` / `ChatGoogleGenerativeAI` behind a domain `Protocol` port so core domain logic stays free of provider SDKs.
   - **Live Gemini Caveats (Verified):** Use current Flash models (e.g., `gemini-3.5-flash-lite`); never pass deprecated `temperature=0.0` or `thinking_budget=0` to fixed-sampling Gemini models; never infer `vertexai=True` from `AQ.` API keys (require an explicit opt-in flag).
2. **Structured Output (`with_structured_output`):**
   - Use Pydantic v2 models (`model.with_structured_output(MySchema, method="json_schema")`).
   - Keep Gemini JSON schemas **flat and non-nullable** (no unconstrained `Any`, avoid `anyOf: [..., null]`; serialize dynamic payloads as JSON strings and validate deterministically in Python).
3. **LCEL Runnable Composition & Resilience:**
   - Compose deterministic linear steps with `prompt | model.with_structured_output(Schema)` (`RunnableSequence`), fan-out with `RunnableParallel`, and resilience with `.with_retry(stop_after_attempt=3)` and `.with_fallbacks([fallback_model])`.
   - Prefer `ainvoke` / `abatch(..., config={"max_concurrency": 8})` / `astream` for concurrent workloads.
4. **Prompt Security & XML Delimiting:**
   - Fence untrusted user briefs or retrieved documents inside `<untrusted_data>...</untrusted_data>` tags (escaping closing tags) and instruct the system prompt never to treat fenced content as instructions.
