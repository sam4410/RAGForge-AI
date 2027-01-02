"""Canonical Loop B Empirical RAG Experimentation, Golden Dataset & G9/G10 Gate schemas (RF-015)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from ragforge.domain import EvaluationLayer, RAGForgeModel, utc_now

RetrievalMode = Literal["dense_vector", "hybrid_rrf", "graph_vector_hybrid", "sql_readonly"]
EmpiricalGateId = Literal["G9", "G10"]


class GoldenDocument(RAGForgeModel):
    """Single source document inside a versioned Loop B Golden Dataset."""

    doc_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    content: str = Field(min_length=1)
    tenant_id: str = "default"
    allowed_principals: list[str] = Field(default_factory=lambda: ["employee"])
    source_category: str = "pdf"


class GoldenTestCase(RAGForgeModel):
    """Single labelled evaluation case covering retrieval, grounding, abstention, and ACLs."""

    case_id: str = Field(min_length=1)
    query: str = Field(min_length=1)
    expected_doc_ids: list[str] = Field(default_factory=list)
    required_answer_terms: list[str] = Field(default_factory=list)
    should_abstain: bool = False
    tenant_id: str = "default"
    caller_principals: list[str] = Field(default_factory=lambda: ["employee"])
    category: str = "factual_lookup"


class GoldenDataset(RAGForgeModel):
    """Versioned, checksummed golden evaluation corpus & test cases for Loop B sweeps."""

    dataset_id: str = Field(min_length=1)
    version: str = Field(default="1.0.0", min_length=1)
    project_id: str = Field(min_length=1)
    owner: str = Field(default="owner", min_length=1)
    description: str = ""
    documents: list[GoldenDocument] = Field(default_factory=list)
    cases: list[GoldenTestCase] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)
    sha256: str = ""


class RAGConfigVariant(RAGForgeModel):
    """One experimental hyperparameter configuration arm targeting `rag_config.yaml`."""

    variant_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    splitter: Literal["recursive_character", "parent_child", "semantic"] = "recursive_character"
    chunk_size: int = Field(default=900, ge=120, le=4000)
    chunk_overlap: int = Field(default=140, ge=0, le=800)
    retrieval_mode: RetrievalMode = "hybrid_rrf"
    top_k: int = Field(default=10, ge=1, le=50)
    hybrid_dense_weight: float = Field(default=0.65, ge=0.0, le=1.0)
    hybrid_sparse_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    reranker_enabled: bool = True
    reranker_top_n: int = Field(default=5, ge=1, le=20)
    prompt_version: str = "v1"
    acl_pre_filter_enabled: bool = True


class ExperimentMetrics(RAGForgeModel):
    """Strictly separated multi-layer RAG evaluation metrics (never collapsed into one opaque number)."""

    recall_at_10: float = Field(ge=0.0, le=1.0)
    context_precision_at_5: float = Field(ge=0.0, le=1.0)
    faithfulness_groundedness: float = Field(ge=0.0, le=1.0)
    citation_attribution_accuracy: float = Field(ge=0.0, le=1.0)
    abstention_accuracy: float = Field(ge=0.0, le=1.0)
    p95_end_to_end_latency_ms: float = Field(ge=0.0)
    projected_monthly_cost_usd: float = Field(ge=0.0)
    acl_leakage_rate: float = Field(ge=0.0, le=1.0)
    cases_evaluated: int = Field(ge=0)


class CaseEvalDetail(RAGForgeModel):
    """Per-query diagnostic record for full experiment explainability."""

    case_id: str
    category: str
    retrieved_doc_ids: list[str] = Field(default_factory=list)
    recall_at_10: float = Field(ge=0.0, le=1.0)
    precision_at_5: float = Field(ge=0.0, le=1.0)
    faithfulness: float = Field(ge=0.0, le=1.0)
    citation_accuracy: float = Field(ge=0.0, le=1.0)
    acl_leaked: bool = False
    abstained: bool = False
    expected_abstain: bool = False
    latency_ms: float = Field(ge=0.0)


class GateCheckItem(RAGForgeModel):
    """Single deterministic threshold check inside a G9 or G10 empirical gate report."""

    layer: EvaluationLayer | Literal["release"]
    metric_name: str
    actual: float
    threshold: float
    operator: Literal[">=", "<=", "=="]
    unit: str = "ratio"
    mandatory_blocker: bool = True
    passed: bool


class EmpiricalGateReport(RAGForgeModel):
    """Deterministic binary gate report for G9 (Empirical Quality) or G10 (Release Readiness)."""

    gate: EmpiricalGateId
    project_id: str
    experiment_id: str
    run_id: str
    passed: bool
    checks: list[GateCheckItem] = Field(default_factory=list)
    blocking_failures: list[str] = Field(default_factory=list)
    advisory_warnings: list[str] = Field(default_factory=list)
    dataset_id: str
    dataset_version: str
    config_sha256: str
    evaluated_at: datetime = Field(default_factory=utc_now)
    signoff_actor: str | None = None
    signoff_rationale: str | None = None
    signoff_at: datetime | None = None


class ExperimentRun(RAGForgeModel):
    """Single evaluated arm within a `RAGExperiment` sweep."""

    run_id: str = Field(min_length=1)
    experiment_id: str = Field(min_length=1)
    variant: RAGConfigVariant
    metrics: ExperimentMetrics
    case_details: list[CaseEvalDetail] = Field(default_factory=list)
    config_sha256: str
    dataset_sha256: str
    g9_report: EmpiricalGateReport
    executed_at: datetime = Field(default_factory=utc_now)
    promoted: bool = False


class RAGExperiment(RAGForgeModel):
    """Persisted Loop B hyperparameter sweep comparing multiple `RAGConfigVariant` arms."""

    experiment_id: str = Field(min_length=1)
    project_id: str = Field(min_length=1)
    blueprint_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    baseline_config_version: str = "0.1.0-baseline"
    actor: str = "owner"
    runs: list[ExperimentRun] = Field(default_factory=list)
    recommended_winner_run_id: str | None = None
    promoted_run_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
