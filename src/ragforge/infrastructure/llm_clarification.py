"""Verified LangChain structured-output adapters for OpenAI and Google Gemini (RF-006 / ADR-004)."""

from __future__ import annotations

import json
from importlib import resources
from typing import Any, Literal, Protocol

from ragforge.config import RAGForgeConfig
from ragforge.discover.clarification import (
    BriefExtractionOutput,
    ClarificationModelPort,
    LLMProviderError,
    sanitize_untrusted_brief,
)
from ragforge.discover.questionnaire import AnswerRecord
from ragforge.domain import DiscoveryQuestion
from ragforge.errors import ConfigurationError

# Official documentation & package verification ledger (aligned with
# LangChain_Ecosystem_Comprehensive_Training_Handbook.docx — December 2026 baseline
# and verified live on Python 3.13.5).
VERIFIED_ADAPTER_METADATA: dict[str, dict[str, str]] = {
    "openai": {
        "package": "langchain-openai",
        "handbook_baseline_version": "1.8.8",
        "verified_version": "1.8.11",
        "langchain_core_baseline": "1.8.5",
        "langchain_core_verified": "1.9.7",
        "default_model": "gpt-4o-mini",
        "model_identifier_format": "openai:gpt-4o-mini",
        "official_docs_url": "https://docs.langchain.com/oss/python/langchain/models",
        "api_reference_url": "https://reference.langchain.com/python/",
        "verified_date": "2026-12-28",
        "verification_status": "verified",
    },
    "google_gemini": {
        "package": "langchain-google-genai",
        "handbook_baseline_version": "4.5.4",
        "verified_version": "4.6.1",
        "langchain_core_baseline": "1.8.5",
        "langchain_core_verified": "1.9.7",
        "default_model": "gemini-2.5-flash",
        "model_identifier_format": "google_genai:gemini-2.5-flash",
        "official_docs_url": "https://docs.langchain.com/oss/python/langchain/models",
        "api_reference_url": "https://reference.langchain.com/python/",
        "verified_date": "2026-12-28",
        "verification_status": "verified",
    },
}


class _StructuredRunnable(Protocol):
    def invoke(self, input: Any, /, *args: Any, **kwargs: Any) -> Any: ...


class _SupportsStructuredOutput(Protocol):
    def with_structured_output(
        self,
        schema: Any,
        *,
        method: Literal["json_schema"] = "json_schema",
    ) -> _StructuredRunnable: ...


def load_clarification_system_prompt() -> str:
    """Load the versioned clarification system prompt kept separate from engine logic."""
    prompt_file = resources.files("ragforge.infrastructure.prompts").joinpath("clarification_v1.md")
    return prompt_file.read_text(encoding="utf-8").strip()


def build_clarification_messages(
    *,
    sanitized_brief: str,
    visible_questions: list[DiscoveryQuestion],
    existing_answers: dict[str, AnswerRecord],
) -> list[Any]:
    """Build separated System + Human messages with an explicit `<untrusted_brief>` data fence."""
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
    except ImportError as exc:
        raise ConfigurationError(
            "Optional LangChain dependencies are not installed. "
            "Install them with `uv sync --extra llm`."
        ) from exc

    question_catalog = [
        {
            "question_id": q.question_id,
            "section": q.section,
            "input_type": q.input_type,
            "allowed_values": q.allowed_values,
            "required": q.required,
            "prompt": q.prompt,
        }
        for q in visible_questions
    ]
    confirmed_ids = sorted(
        qid for qid, rec in existing_answers.items() if rec.status == "confirmed"
    )

    human_payload = (
        "Visible discovery questions (JSON):\n"
        f"{json.dumps(question_catalog, indent=2)}\n\n"
        f"Already confirmed question IDs (DO NOT overwrite): {json.dumps(confirmed_ids)}\n\n"
        "<untrusted_brief>\n"
        f"{sanitized_brief}\n"
        "</untrusted_brief>"
    )
    return [
        SystemMessage(content=load_clarification_system_prompt()),
        HumanMessage(content=human_payload),
    ]


class LangChainClarificationAdapter:
    """Structured-output LangChain adapter implementing `ClarificationModelPort`."""

    def __init__(
        self,
        *,
        provider_name: str,
        model_name: str,
        chat_model: _SupportsStructuredOutput,
    ) -> None:
        self.provider_name = provider_name
        self.model_name = model_name
        self._structured = chat_model.with_structured_output(
            BriefExtractionOutput, method="json_schema"
        )

    def extract_and_clarify(
        self,
        *,
        brief_text: str,
        visible_questions: list[DiscoveryQuestion],
        existing_answers: dict[str, AnswerRecord],
    ) -> BriefExtractionOutput:
        sanitized, _ = sanitize_untrusted_brief(brief_text)
        messages = build_clarification_messages(
            sanitized_brief=sanitized,
            visible_questions=visible_questions,
            existing_answers=existing_answers,
        )
        try:
            raw_result = self._structured.invoke(messages)
        except Exception as exc:
            raise LLMProviderError(
                f"Clarification call to provider '{self.provider_name}' ({self.model_name}) "
                f"failed: {type(exc).__name__}",
                details={"provider": self.provider_name, "model": self.model_name},
            ) from exc

        if isinstance(raw_result, BriefExtractionOutput):
            return raw_result
        if isinstance(raw_result, dict):
            return BriefExtractionOutput.model_validate(raw_result)
        raise LLMProviderError(
            f"Provider '{self.provider_name}' returned unexpected structured output type "
            f"'{type(raw_result).__name__}'."
        )


def build_clarification_adapter(
    config: RAGForgeConfig,
    *,
    timeout_seconds: float = 30.0,
) -> ClarificationModelPort:
    """Instantiate the verified OpenAI or Google Gemini LangChain adapter from typed config."""
    if config.llm_provider == "none":
        raise ConfigurationError(
            "RAGFORGE_LLM_PROVIDER is set to 'none'. Configure 'openai' or 'google_gemini' "
            "or pass an explicit offline adapter for local dry-runs."
        )

    if config.llm_provider == "openai":
        if config.openai_api_key is None or not config.openai_api_key.get_secret_value().strip():
            raise ConfigurationError(
                "RAGFORGE_OPENAI_API_KEY must be set when RAGFORGE_LLM_PROVIDER='openai'."
            )
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:
            raise ConfigurationError(
                "langchain-openai is not installed. Run `uv sync --extra llm`."
            ) from exc

        model_name = config.llm_model or VERIFIED_ADAPTER_METADATA["openai"]["default_model"]
        openai_model: Any = ChatOpenAI(
            model=model_name,
            temperature=0.0,
            api_key=config.openai_api_key,
            timeout=timeout_seconds,
            max_retries=2,
        )
        return LangChainClarificationAdapter(
            provider_name="openai",
            model_name=model_name,
            chat_model=openai_model,
        )

    if config.llm_provider == "google_gemini":
        if config.google_api_key is None or not config.google_api_key.get_secret_value().strip():
            raise ConfigurationError(
                "RAGFORGE_GOOGLE_API_KEY must be set when RAGFORGE_LLM_PROVIDER='google_gemini'."
            )
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise ConfigurationError(
                "langchain-google-genai is not installed. Run `uv sync --extra llm`."
            ) from exc

        model_name = config.llm_model or VERIFIED_ADAPTER_METADATA["google_gemini"]["default_model"]
        gemini_model: Any = ChatGoogleGenerativeAI(
            model=model_name,
            temperature=0.0,
            google_api_key=config.google_api_key,
            timeout=timeout_seconds,
            max_retries=2,
        )
        return LangChainClarificationAdapter(
            provider_name="google_gemini",
            model_name=model_name,
            chat_model=gemini_model,
        )

    raise ConfigurationError(f"Unsupported LLM provider '{config.llm_provider}'")
