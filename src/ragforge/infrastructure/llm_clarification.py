"""Verified LangChain structured-output adapters for OpenAI and Google Gemini (RF-006 / ADR-004)."""

from __future__ import annotations

import json
import re
from importlib import resources
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from ragforge.config import RAGForgeConfig
from ragforge.discover.clarification import (
    BriefExtractionOutput,
    ClarificationFollowUp,
    ClarificationModelPort,
    ExtractedAnswerProposal,
    LLMProviderError,
    sanitize_untrusted_brief,
)
from ragforge.discover.questionnaire import AnswerRecord
from ragforge.domain import ConfidenceLevel, DiscoveryQuestion, GateId, QuestionnaireSection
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
        "default_model": "gemini-3.5-flash-lite",
        "model_identifier_format": "google_genai:gemini-3.5-flash-lite",
        "official_docs_url": "https://docs.langchain.com/oss/python/langchain/models",
        "api_reference_url": "https://reference.langchain.com/python/",
        "verified_date": "2026-12-28",
        "verification_status": "verified",
    },
}


_VALID_CONFIDENCES: frozenset[str] = frozenset({"high", "medium", "low", "unknown"})
_VALID_SECTIONS: frozenset[str] = frozenset({"A", "B", "C", "D", "E", "F", "G", "H", "I"})
_VALID_GATES: frozenset[str] = frozenset({"G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10"})


class _WireProposal(BaseModel):
    """Strict flat non-nullable wire schema compatible with both OpenAI and Gemini json_schema."""

    question_id: str = Field(description="Exact question_id from the visible discovery questions.")
    proposed_value_json: str = Field(
        description=(
            "JSON-encoded answer value matching input_type and allowed_values, "
            'e.g. \'"eu_only"\', \'["pdf","confluence"]\', \'true\', or \'2000\'.'
        )
    )
    evidence_quote: str = Field(
        description="Exact verbatim substring copied from <untrusted_brief> proving this value."
    )
    confidence: str = Field(
        default="medium",
        description="One of: high, medium, low, unknown.",
    )
    rationale: str = Field(description="Brief reason linking the quote to the extracted answer.")


class _WireFollowUp(BaseModel):
    """Strict flat non-nullable follow-up wire schema (empty string means none)."""

    question_id: str = Field(description="Short unique follow-up ID like OQ-CLARIFY-F1.")
    section: str = Field(default="", description="Questionnaire section A-I, or empty string.")
    prompt: str = Field(description="Focused clarification question for the user.")
    prompting_answer_ref: str = Field(
        description="Reference to the brief topic or answer that prompted this question."
    )
    blocking_gate: str = Field(default="", description="Gate ID G1-G10, or empty string.")
    rationale: str = Field(description="Why this clarification matters.")


class _LLMBriefExtractionWire(BaseModel):
    """Constrained JSON Schema wire payload converted deterministically to BriefExtractionOutput."""

    proposals: list[_WireProposal] = Field(default_factory=list)
    follow_ups: list[_WireFollowUp] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _decode_wire_value(raw_json: str) -> Any:
    stripped = raw_json.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return stripped


def _wire_to_brief_output(wire: _LLMBriefExtractionWire) -> BriefExtractionOutput:
    proposals: list[ExtractedAnswerProposal] = []
    for p in wire.proposals:
        conf_raw = p.confidence.strip().lower()
        conf: ConfidenceLevel = (
            conf_raw  # type: ignore[assignment]
            if conf_raw in _VALID_CONFIDENCES
            else "medium"
        )
        proposals.append(
            ExtractedAnswerProposal(
                question_id=p.question_id,
                proposed_value=_decode_wire_value(p.proposed_value_json),
                evidence_quote=p.evidence_quote,
                confidence=conf,
                rationale=p.rationale,
            )
        )

    follow_ups: list[ClarificationFollowUp] = []
    for f in wire.follow_ups:
        sec_raw = f.section.strip().upper()
        sec: QuestionnaireSection | None = (
            sec_raw  # type: ignore[assignment]
            if sec_raw in _VALID_SECTIONS
            else None
        )
        gate_raw = f.blocking_gate.strip().upper()
        gate: GateId | None = (
            gate_raw  # type: ignore[assignment]
            if gate_raw in _VALID_GATES
            else None
        )
        follow_ups.append(
            ClarificationFollowUp(
                question_id=f.question_id,
                section=sec,
                prompt=f.prompt,
                prompting_answer_ref=f.prompting_answer_ref,
                blocking_gate=gate,
                rationale=f.rationale,
            )
        )

    return BriefExtractionOutput(
        proposals=proposals,
        follow_ups=follow_ups,
        assumptions=list(wire.assumptions),
        warnings=list(wire.warnings),
    )

_SECRET_TOKEN_RE = re.compile(r"\b(sk-[A-Za-z0-9_\-]+|AIza[A-Za-z0-9_\-]+|AQ\.[A-Za-z0-9_\-\.]+)\b")


def _redact_error_text(raw: str) -> str:
    """Scrub potential API keys from upstream provider exception strings before surfacing."""
    cleaned = _SECRET_TOKEN_RE.sub("***REDACTED***", raw)
    return " ".join(cleaned.split())[:400]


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
        f"{json.dumps(question_catalog, separators=(',', ':'))}\n\n"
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
            _LLMBriefExtractionWire, method="json_schema"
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
            detail = _redact_error_text(str(exc))
            raise LLMProviderError(
                f"Clarification call to provider '{self.provider_name}' ({self.model_name}) "
                f"failed: {type(exc).__name__}" + (f" ({detail})" if detail else ""),
                details={"provider": self.provider_name, "model": self.model_name},
            ) from exc

        if isinstance(raw_result, _LLMBriefExtractionWire):
            return _wire_to_brief_output(raw_result)
        if isinstance(raw_result, BriefExtractionOutput):
            return raw_result
        if isinstance(raw_result, dict):
            if any("proposed_value_json" in p for p in raw_result.get("proposals", []) if isinstance(p, dict)):
                return _wire_to_brief_output(_LLMBriefExtractionWire.model_validate(raw_result))
            return BriefExtractionOutput.model_validate(raw_result)
        raise LLMProviderError(
            f"Provider '{self.provider_name}' returned unexpected structured output type "
            f"'{type(raw_result).__name__}'."
        )


def build_clarification_adapter(
    config: RAGForgeConfig,
    *,
    timeout_seconds: float = 90.0,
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
        gemini_kwargs: dict[str, Any] = {
            "model": model_name,
            "google_api_key": config.google_api_key,
            "timeout": timeout_seconds,
            "max_retries": 2,
        }
        if config.google_vertexai:
            gemini_kwargs["vertexai"] = True
        gemini_model: Any = ChatGoogleGenerativeAI(**gemini_kwargs)
        return LangChainClarificationAdapter(
            provider_name="google_gemini",
            model_name=model_name,
            chat_model=gemini_model,
        )

    raise ConfigurationError(f"Unsupported LLM provider '{config.llm_provider}'")
