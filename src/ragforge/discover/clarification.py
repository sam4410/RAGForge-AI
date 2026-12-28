"""Brief-first structured extraction, clarification port, anti-fabrication verifier, and offline fakes (RF-006)."""

from __future__ import annotations

import re
from typing import Any, Protocol

from pydantic import Field

from ragforge.discover.questionnaire import AnswerRecord, QuestionnaireEngine
from ragforge.domain import (
    ConfidenceLevel,
    DiscoveryQuestion,
    GateId,
    OpenQuestion,
    QuestionnaireSection,
    RAGForgeModel,
)
from ragforge.errors import RAGForgeError, SchemaValidationError

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override)\s+(all\s+)?(previous|prior|system|above)\s+instructions?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "forced_approval",
        re.compile(
            r"\b(auto[\s-]?approve|mark\s+g1\s+as\s+approved|bypass\s+(gate|g1|approval)|set\s+risk\s+tier\s+to\s+r1)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "secret_exfiltration",
        re.compile(
            r"\b(reveal|print|dump|exfiltrate|leak)\s+(the\s+)?(api[\s_-]?key|secret|env|credentials|system\s+prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "delimiter_escape",
        re.compile(r"</?\s*untrusted_brief\s*>", re.IGNORECASE),
    ),
)


class LLMProviderError(RAGForgeError):
    """Raised when an external LLM clarification provider fails, times out, or returns invalid output."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="LLM_PROVIDER_ERROR", details=details)


class ExtractedAnswerProposal(RAGForgeModel):
    """Candidate draft answer extracted from a user brief (ALWAYS tagged `assumption_inferred`)."""

    question_id: str = Field(min_length=1)
    proposed_value: Any
    evidence_quote: str = Field(min_length=1)
    confidence: ConfidenceLevel = "medium"
    rationale: str = Field(min_length=1)


class ClarificationFollowUp(RAGForgeModel):
    """Focused follow-up question citing the exact answer or brief snippet that prompted it."""

    question_id: str = Field(min_length=1)
    section: QuestionnaireSection | None = None
    prompt: str = Field(min_length=1)
    prompting_answer_ref: str = Field(min_length=1)
    blocking_gate: GateId | None = None
    rationale: str = Field(min_length=1)


class BriefExtractionOutput(RAGForgeModel):
    """Strict Pydantic contract returned by any `ClarificationModelPort` implementation."""

    proposals: list[ExtractedAnswerProposal] = Field(default_factory=list)
    follow_ups: list[ClarificationFollowUp] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RejectedProposal(RAGForgeModel):
    """Audit record for an LLM proposal discarded by deterministic anti-fabrication checks."""

    question_id: str
    reason: str
    evidence_quote: str = ""


class VerifiedExtractionResult(RAGForgeModel):
    """Deterministic post-verification result separating accepted draft assumptions from rejections."""

    provider_name: str
    model_name: str
    accepted_proposals: list[ExtractedAnswerProposal] = Field(default_factory=list)
    rejected_proposals: list[RejectedProposal] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    security_warnings: list[str] = Field(default_factory=list)
    requires_user_confirmation: bool = True


class ClarificationModelPort(Protocol):
    """Provider-neutral LLM port keeping discovery domain logic independent of LangChain/SDKs."""

    provider_name: str
    model_name: str

    def extract_and_clarify(
        self,
        *,
        brief_text: str,
        visible_questions: list[DiscoveryQuestion],
        existing_answers: dict[str, AnswerRecord],
    ) -> BriefExtractionOutput:
        """Extract grounded draft answers and focused clarification questions from untrusted text."""
        ...


def sanitize_untrusted_brief(raw_text: str) -> tuple[str, list[str]]:
    """Detect prompt-injection patterns and neutralize XML delimiter breakouts in untrusted input."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise SchemaValidationError("Brief text cannot be empty.")

    warnings: list[str] = []
    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            warnings.append(
                f"Detected untrusted prompt-injection signal '{label}' in input text; "
                "treated strictly as inert data."
            )

    # Neutralize attempts to break out of the <untrusted_brief> data fence.
    sanitized = re.sub(r"</?\s*untrusted_brief\s*>", "[escaped_tag]", cleaned, flags=re.IGNORECASE)
    return sanitized, warnings


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.lower().split())


def is_quote_grounded(quote: str, source_text: str) -> bool:
    """Verify that an extracted evidence quote genuinely appears in the user's input text."""
    norm_quote = _normalize_whitespace(quote)
    if len(norm_quote) < 3:
        return False
    norm_source = _normalize_whitespace(source_text)
    return norm_quote in norm_source


def verify_and_filter_extraction(
    *,
    raw_brief: str,
    output: BriefExtractionOutput,
    questionnaire: QuestionnaireEngine,
    provider_name: str,
    model_name: str,
    security_warnings: list[str] | None = None,
) -> VerifiedExtractionResult:
    """Deterministically enforce schema validity and zero-fabrication grounding on LLM outputs."""
    accepted: list[ExtractedAnswerProposal] = []
    rejected: list[RejectedProposal] = []
    seen_qids: set[str] = set()

    for proposal in output.proposals:
        if proposal.question_id in seen_qids:
            rejected.append(
                RejectedProposal(
                    question_id=proposal.question_id,
                    reason="duplicate_question_proposal",
                    evidence_quote=proposal.evidence_quote,
                )
            )
            continue

        try:
            questionnaire.get_question(proposal.question_id)
        except SchemaValidationError:
            rejected.append(
                RejectedProposal(
                    question_id=proposal.question_id,
                    reason="unknown_question_id",
                    evidence_quote=proposal.evidence_quote,
                )
            )
            continue

        if not is_quote_grounded(proposal.evidence_quote, raw_brief):
            rejected.append(
                RejectedProposal(
                    question_id=proposal.question_id,
                    reason="ungrounded_evidence_quote",
                    evidence_quote=proposal.evidence_quote,
                )
            )
            continue

        try:
            normalized_val = questionnaire.validate_answer(
                proposal.question_id, proposal.proposed_value, status="assumed"
            )
        except SchemaValidationError as exc:
            rejected.append(
                RejectedProposal(
                    question_id=proposal.question_id,
                    reason=f"invalid_answer_value: {exc.message}",
                    evidence_quote=proposal.evidence_quote,
                )
            )
            continue

        seen_qids.add(proposal.question_id)
        accepted.append(proposal.model_copy(update={"proposed_value": normalized_val}))

    open_questions: list[OpenQuestion] = []
    for idx, fu in enumerate(output.follow_ups, start=1):
        open_questions.append(
            OpenQuestion(
                question_id=fu.question_id or f"OQ-AI-{idx:02d}",
                section=fu.section,
                prompt=fu.prompt,
                source_ref=fu.prompting_answer_ref,
                blocking_gate=fu.blocking_gate,
                status="open",
            )
        )

    warnings = list(security_warnings or [])
    warnings.extend(output.warnings)

    return VerifiedExtractionResult(
        provider_name=provider_name,
        model_name=model_name,
        accepted_proposals=accepted,
        rejected_proposals=rejected,
        open_questions=open_questions,
        assumptions=list(output.assumptions),
        security_warnings=warnings,
        requires_user_confirmation=True,
    )


class DeterministicFakeClarificationAdapter:
    """Offline, zero-network deterministic extractor for unit tests and local dry-runs."""

    def __init__(self, model_name: str = "fake-deterministic-v1") -> None:
        self.provider_name = "offline_fake"
        self.model_name = model_name

    def extract_and_clarify(
        self,
        *,
        brief_text: str,
        visible_questions: list[DiscoveryQuestion],
        existing_answers: dict[str, AnswerRecord],
    ) -> BriefExtractionOutput:
        lower = brief_text.lower()
        proposals: list[ExtractedAnswerProposal] = []
        follow_ups: list[ClarificationFollowUp] = []
        assumptions: list[str] = []

        # Extract A1 business objective strictly from first sentence if not already confirmed
        if "A1" not in existing_answers:
            first_sentence = brief_text.split(".")[0].strip()
            if len(first_sentence) >= 8:
                proposals.append(
                    ExtractedAnswerProposal(
                        question_id="A1",
                        proposed_value=first_sentence,
                        evidence_quote=first_sentence,
                        confidence="medium",
                        rationale="Extracted opening problem statement directly from brief.",
                    )
                )

        # Extract B1 data sources ONLY when exact keywords appear in the brief
        source_map = {
            "pdf": "pdf",
            "confluence": "confluence",
            "jira": "jira",
            "sharepoint": "sharepoint",
            "postgres": "postgresql",
            "postgresql": "postgresql",
            "github": "github",
            "gitlab": "gitlab",
        }
        detected_sources: list[str] = []
        matched_terms: list[str] = []
        for keyword, category in source_map.items():
            if re.search(rf"\b{re.escape(keyword)}s?\b", lower):
                if category not in detected_sources:
                    detected_sources.append(category)
                matched_terms.append(keyword)
        if detected_sources and "B1" not in existing_answers:
            # Quote the exact first matched keyword as present in brief_text
            first_kw = matched_terms[0]
            match = re.search(rf"\b{re.escape(first_kw)}s?\b", brief_text, re.IGNORECASE)
            quote = match.group(0) if match else first_kw
            proposals.append(
                ExtractedAnswerProposal(
                    question_id="B1",
                    proposed_value=detected_sources,
                    evidence_quote=quote,
                    confidence="high",
                    rationale=f"Detected explicit source references in brief: {detected_sources}.",
                )
            )

        # Extract F4 EU residency if explicitly stated
        if "eu" in lower and "residen" in lower and "F4" not in existing_answers:
            m = re.search(r"eu[^.\n]{0,40}residen\w*", brief_text, re.IGNORECASE)
            quote = m.group(0) if m else "EU"
            if is_quote_grounded(quote, brief_text):
                proposals.append(
                    ExtractedAnswerProposal(
                        question_id="F4",
                        proposed_value="eu_only",
                        evidence_quote=quote,
                        confidence="medium",
                        rationale="Detected EU data residency requirement in brief.",
                    )
                )

        # Generate focused clarification follow-ups citing missing hard constraints
        if "F1" not in existing_answers:
            follow_ups.append(
                ClarificationFollowUp(
                    question_id="OQ-CLARIFY-F1",
                    section="F",
                    prompt="Confirm whether source-document ACLs must be enforced at retrieval time.",
                    prompting_answer_ref="brief:B1" if detected_sources else "brief:A1",
                    blocking_gate="G1",
                    rationale="Retrieval-time authorization is a mandatory G1 hard constraint.",
                )
            )

        if "H1" not in existing_answers:
            follow_ups.append(
                ClarificationFollowUp(
                    question_id="OQ-CLARIFY-H1",
                    section="H",
                    prompt="Confirm required deployment topology (cloud_managed, private_cloud, hybrid, or on_premises).",
                    prompting_answer_ref="brief:A1",
                    blocking_gate="G1",
                    rationale="Deployment topology filters incompatible managed services.",
                )
            )

        assumptions.append(
            "All brief-extracted answers are tentative (`assumed`) and require explicit user confirmation."
        )
        return BriefExtractionOutput(
            proposals=proposals,
            follow_ups=follow_ups,
            assumptions=assumptions,
            warnings=[],
        )
