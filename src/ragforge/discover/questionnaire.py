"""Data-driven 9-section adaptive questionnaire engine and safe predicate evaluator (RF-004)."""

from __future__ import annotations

from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field

from ragforge.domain import (
    ConfidenceLevel,
    DiscoveryQuestion,
    Modality,
    NonRAGAssessment,
    Project,
    ProvenanceRecord,
    QuestionnaireSection,
    RAGForgeModel,
    Requirement,
    RequirementStatus,
    UseCaseSpecification,
    utc_now,
)
from ragforge.errors import SchemaValidationError

_HARD_CONSTRAINT_QIDS = frozenset({"F1", "F2", "F3", "F4", "F_REG_1", "G1", "H1", "H2", "I1"})
_VALID_MODALITIES: frozenset[str] = frozenset(
    {"text", "tables", "charts", "images", "scanned_pdf", "code", "structured_records", "audio", "video"}
)


class AnswerRecord(RAGForgeModel):
    """Single recorded questionnaire response preserving status and evidence provenance."""

    question_id: str = Field(min_length=1)
    value: Any = None
    status: RequirementStatus = "confirmed"
    provenance: ProvenanceRecord
    confidence: ConfidenceLevel = "high"
    updated_at: datetime = Field(default_factory=utc_now)


class QuestionnaireProgress(RAGForgeModel):
    """Informational navigation summary — never substitutes for mandatory gate G1 (Sec 3.2.7)."""

    total_visible: int = Field(ge=0)
    answered_count: int = Field(ge=0)
    confirmed_count: int = Field(ge=0)
    assumed_count: int = Field(ge=0)
    unknown_count: int = Field(ge=0)
    not_applicable_count: int = Field(ge=0)
    remaining_required_ids: list[str] = Field(default_factory=list)
    remaining_optional_ids: list[str] = Field(default_factory=list)
    by_section: dict[QuestionnaireSection, dict[str, int]] = Field(default_factory=dict)
    completeness_pct: float = Field(ge=0.0, le=100.0)
    note: str = "Informational navigation metric only; never satisfies gate G1."


def _parse_atom(atom: str) -> tuple[str, str, str]:
    tokens = atom.strip().split()
    if len(tokens) != 3:
        raise SchemaValidationError(
            f"Invalid visibility predicate atom '{atom}'; expected '<qid> <op> <value>'"
        )
    qid, op, raw_val = tokens
    if op not in ("includes", "equals", "gte", "lte"):
        raise SchemaValidationError(
            f"Unsupported predicate operator '{op}' in atom '{atom}'"
        )
    return qid, op, raw_val


def validate_predicate_syntax(predicate: str) -> None:
    """Validate predicate grammar eagerly at questionnaire load time (zero eval)."""
    for or_part in predicate.split(" or "):
        for and_part in or_part.split(" and "):
            _parse_atom(and_part)


def _eval_atom(atom: str, answers: dict[str, AnswerRecord]) -> bool:
    qid, op, raw_val = _parse_atom(atom)
    record = answers.get(qid)
    if record is None or record.status not in ("confirmed", "assumed") or record.value is None:
        return False

    val = record.value
    if op == "includes":
        if isinstance(val, list):
            return raw_val in [str(item) for item in val]
        return str(val) == raw_val

    if op == "equals":
        if isinstance(val, bool):
            return (raw_val.lower() == "true") is val
        return str(val).lower() == raw_val.lower()

    if op in ("gte", "lte"):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return False
        try:
            threshold = float(raw_val)
        except ValueError as exc:
            raise SchemaValidationError(
                f"Numeric threshold expected in predicate atom '{atom}'"
            ) from exc
        return float(val) >= threshold if op == "gte" else float(val) <= threshold

    return False


def evaluate_visibility_predicate(
    predicate: str | None, answers: dict[str, AnswerRecord]
) -> bool:
    """Safely evaluate declarative boolean predicates (`and` binds tighter than `or`)."""
    if predicate is None or not predicate.strip():
        return True
    for or_part in predicate.split(" or "):
        if all(_eval_atom(and_part, answers) for and_part in or_part.split(" and ")):
            return True
    return False


class QuestionnaireEngine:
    """Data-driven adaptive 9-section questionnaire engine with conditional branching."""

    def __init__(self, version: str, questions: list[DiscoveryQuestion]) -> None:
        self.version = version
        self._questions: list[DiscoveryQuestion] = []
        self._by_id: dict[str, DiscoveryQuestion] = {}

        for question in questions:
            if question.question_id in self._by_id:
                raise SchemaValidationError(
                    f"Duplicate question_id '{question.question_id}' in questionnaire"
                )
            if question.visibility_predicate is not None:
                validate_predicate_syntax(question.visibility_predicate)
            self._questions.append(question)
            self._by_id[question.question_id] = question

    @classmethod
    def from_yaml_text(cls, raw_yaml: str) -> QuestionnaireEngine:
        """Load and validate a questionnaire definition from YAML text."""
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError as exc:
            raise SchemaValidationError(f"Invalid questionnaire YAML: {exc}") from exc

        if not isinstance(parsed, dict) or "questions" not in parsed:
            raise SchemaValidationError("Questionnaire YAML must contain a 'questions' list")

        version = str(parsed.get("questionnaire_version", "1.0.0"))
        raw_questions = parsed["questions"]
        if not isinstance(raw_questions, list):
            raise SchemaValidationError("Questionnaire 'questions' must be a list")

        questions = [DiscoveryQuestion.model_validate(item) for item in raw_questions]
        return cls(version=version, questions=questions)

    @classmethod
    def from_file(cls, path: Path) -> QuestionnaireEngine:
        """Load questionnaire definition from an explicit YAML path."""
        return cls.from_yaml_text(path.read_text(encoding="utf-8"))

    @classmethod
    def load_default(cls) -> QuestionnaireEngine:
        """Load the bundled canonical v1 9-section adaptive questionnaire."""
        data_file = resources.files("ragforge.data").joinpath("questionnaire_v1.yaml")
        return cls.from_yaml_text(data_file.read_text(encoding="utf-8"))

    @property
    def all_questions(self) -> list[DiscoveryQuestion]:
        return list(self._questions)

    def get_question(self, question_id: str) -> DiscoveryQuestion:
        try:
            return self._by_id[question_id]
        except KeyError as exc:
            raise SchemaValidationError(
                f"Unknown discovery question_id '{question_id}'",
                details={"known_question_ids": sorted(self._by_id)},
            ) from exc

    def visible_questions(
        self,
        answers: dict[str, AnswerRecord],
        *,
        core_only: bool = False,
        section: QuestionnaireSection | None = None,
    ) -> list[DiscoveryQuestion]:
        """Return ordered questions visible for the current answers (progressive disclosure)."""
        result: list[DiscoveryQuestion] = []
        for question in self._questions:
            if core_only and not question.is_core:
                continue
            if section is not None and question.section != section:
                continue
            if evaluate_visibility_predicate(question.visibility_predicate, answers):
                result.append(question)
        return result

    def validate_answer(
        self,
        question_id: str,
        value: Any,
        status: RequirementStatus = "confirmed",
    ) -> Any:
        """Validate and normalize an answer against its `DiscoveryQuestion` definition."""
        question = self.get_question(question_id)

        if status == "unknown":
            if not question.allow_unknown:
                raise SchemaValidationError(
                    f"Question '{question_id}' does not permit status='unknown'"
                )
            return None

        if status == "not_applicable":
            if not question.allow_not_applicable:
                raise SchemaValidationError(
                    f"Question '{question_id}' does not permit status='not_applicable'"
                )
            return None

        if value is None:
            raise SchemaValidationError(
                f"Question '{question_id}' with status='{status}' requires a non-null value"
            )

        qtype = question.input_type
        if qtype in ("text", "textarea"):
            if not isinstance(value, str) or not value.strip():
                raise SchemaValidationError(f"Question '{question_id}' expects a non-empty string")
            return value.strip()

        if qtype == "boolean":
            if not isinstance(value, bool):
                raise SchemaValidationError(f"Question '{question_id}' expects a boolean")
            return value

        if qtype == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SchemaValidationError(f"Question '{question_id}' expects a number")
            if float(value) < 0:
                raise SchemaValidationError(f"Question '{question_id}' must be >= 0")
            return float(value)

        if qtype == "scale_1_5":
            if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 5):
                raise SchemaValidationError(
                    f"Question '{question_id}' expects an integer rating from 1 to 5"
                )
            return value

        if qtype == "single_select":
            if not isinstance(value, str) or value not in question.allowed_values:
                raise SchemaValidationError(
                    f"Question '{question_id}' value '{value}' not in allowed_values: "
                    f"{question.allowed_values}"
                )
            return value

        if qtype == "multi_select":
            if not isinstance(value, list) or not value:
                raise SchemaValidationError(
                    f"Question '{question_id}' expects a non-empty list of allowed values"
                )
            normalized: list[str] = []
            for item in value:
                if not isinstance(item, str) or item not in question.allowed_values:
                    raise SchemaValidationError(
                        f"Question '{question_id}' item '{item}' not in allowed_values: "
                        f"{question.allowed_values}"
                    )
                if item not in normalized:
                    normalized.append(item)
            return normalized

        if qtype == "structured_list":
            if not isinstance(value, list) or not all(
                isinstance(item, str) and item.strip() for item in value
            ):
                raise SchemaValidationError(
                    f"Question '{question_id}' expects a list of non-empty strings"
                )
            if not value:
                raise SchemaValidationError(
                    f"Question '{question_id}' expects at least one item"
                )
            return [item.strip() for item in value]

        return value

    def compute_progress(self, answers: dict[str, AnswerRecord]) -> QuestionnaireProgress:
        """Compute informational section-by-section navigation progress."""
        visible = self.visible_questions(answers)
        confirmed = assumed = unknown = not_applicable = 0
        remaining_required: list[str] = []
        remaining_optional: list[str] = []
        by_section: dict[QuestionnaireSection, dict[str, int]] = {}

        for q in visible:
            sec_stats = by_section.setdefault(q.section, {"visible": 0, "answered": 0})
            sec_stats["visible"] += 1
            rec = answers.get(q.question_id)
            if rec is None:
                if q.required:
                    remaining_required.append(q.question_id)
                else:
                    remaining_optional.append(q.question_id)
                continue

            sec_stats["answered"] += 1
            if rec.status == "confirmed":
                confirmed += 1
            elif rec.status == "assumed":
                assumed += 1
            elif rec.status == "unknown":
                unknown += 1
            elif rec.status == "not_applicable":
                not_applicable += 1

        answered = confirmed + assumed + unknown + not_applicable
        pct = round((answered / len(visible)) * 100.0, 1) if visible else 0.0
        return QuestionnaireProgress(
            total_visible=len(visible),
            answered_count=answered,
            confirmed_count=confirmed,
            assumed_count=assumed,
            unknown_count=unknown,
            not_applicable_count=not_applicable,
            remaining_required_ids=remaining_required,
            remaining_optional_ids=remaining_optional,
            by_section=by_section,
            completeness_pct=pct,
        )

    def compile_use_case_spec(
        self,
        project: Project,
        answers: dict[str, AnswerRecord],
        existing_spec: UseCaseSpecification | None = None,
    ) -> UseCaseSpecification:
        """Deterministically project recorded answers into a canonical `UseCaseSpecification`."""
        now = utc_now()
        requirements: list[Requirement] = []
        security_constraints: list[Requirement] = []
        performance_constraints: list[Requirement] = []
        deployment_constraints: list[Requirement] = []
        budget_constraints: list[Requirement] = []

        for q in self.visible_questions(answers):
            rec = answers.get(q.question_id)
            if rec is None:
                continue
            req = Requirement(
                requirement_id=f"REQ-{q.question_id}",
                section=q.section,
                field_name=q.target_requirement_field,
                field_type=q.input_type,
                value=rec.value,
                provenance=rec.provenance,
                confidence=rec.confidence,
                status=rec.status,
                mandatory=q.required,
                hard_constraint=q.question_id in _HARD_CONSTRAINT_QIDS,
                last_updated=rec.updated_at,
            )
            requirements.append(req)
            if q.section == "F":
                security_constraints.append(req)
            elif q.section == "G":
                performance_constraints.append(req)
            elif q.section == "H":
                deployment_constraints.append(req)
            elif q.section == "I":
                budget_constraints.append(req)

        def _val(qid: str, default: Any) -> Any:
            rec = answers.get(qid)
            if rec is None or rec.status not in ("confirmed", "assumed") or rec.value is None:
                return default
            return rec.value

        raw_modalities: list[str] = _val("B2", [])
        modalities: list[Modality] = [
            m  # type: ignore[misc]
            for m in raw_modalities
            if m in _VALID_MODALITIES
        ]

        a5 = _val("A5", None)
        rag_justified: bool | None
        if a5 == "rag_needed" or a5 == "hybrid_with_existing_tool":
            rag_justified = True
        elif a5 == "non_rag_sufficient":
            rag_justified = False
        else:
            rag_justified = None

        non_rag = NonRAGAssessment(
            alternatives_evaluated=["keyword_search", "sql", "rules", "existing_tool"]
            if a5 is not None
            else [],
            rag_justified=rag_justified,
            rationale=f"Discovery answer A5={a5}" if a5 is not None else "",
        )

        spec_id = (
            existing_spec.specification_id
            if existing_spec is not None
            else f"UCS-{project.project_id}"
        )
        spec_version = existing_spec.specification_version if existing_spec is not None else 1

        return UseCaseSpecification(
            project_id=project.project_id,
            specification_id=spec_id,
            specification_version=spec_version,
            owner=existing_spec.owner if existing_spec is not None else project.owner,
            section_owners=existing_spec.section_owners if existing_spec is not None else {},
            state=existing_spec.state if existing_spec is not None else "draft",
            current_architecture_summary=(
                existing_spec.current_architecture_summary if existing_spec is not None else None
            ),
            business_objective=str(_val("A1", "")),
            personas=list(_val("A2", [])),
            use_cases=existing_spec.use_cases if existing_spec is not None else [],
            representative_queries=list(_val("A3", [])),
            expected_answers=list(_val("A4", [])),
            source_inventory=existing_spec.source_inventory if existing_spec is not None else [],
            modalities=modalities,
            query_taxonomy=list(_val("C1", [])),
            success_metrics=existing_spec.success_metrics if existing_spec is not None else [],
            quality_targets=existing_spec.quality_targets if existing_spec is not None else [],
            failure_consequences=list(_val("E7", [])),
            risk_assessment=existing_spec.risk_assessment if existing_spec is not None else None,
            human_oversight=str(_val("E_CONSEQ_1", "")),
            security_constraints=security_constraints,
            performance_constraints=performance_constraints,
            deployment_constraints=deployment_constraints,
            budget_constraints=budget_constraints,
            requirements=requirements,
            evidence_records=existing_spec.evidence_records if existing_spec is not None else [],
            data_readiness=existing_spec.data_readiness if existing_spec is not None else None,
            assumptions=existing_spec.assumptions if existing_spec is not None else [],
            unresolved_questions=(
                existing_spec.unresolved_questions if existing_spec is not None else []
            ),
            contradictions=existing_spec.contradictions if existing_spec is not None else [],
            non_rag_alternatives=non_rag,
            approval=existing_spec.approval if existing_spec is not None else None,
            history=existing_spec.history if existing_spec is not None else [],
            created_at=existing_spec.created_at if existing_spec is not None else now,
            updated_at=now,
        )
