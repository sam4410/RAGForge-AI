"""Typer CLI entrypoint for RAGForge AI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ragforge import PRODUCT_NAME, __version__
from ragforge.blueprint import BlueprintService
from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.config import load_config
from ragforge.decision import DecisionService, ScoringWeights
from ragforge.discover.clarification import (
    ClarificationModelPort,
    DeterministicFakeClarificationAdapter,
)
from ragforge.discover.service import DiscoveryService
from ragforge.domain import (
    EngagementMode,
    ProviderCategory,
    QuestionnaireSection,
    RequirementStatus,
    RiskTier,
    StrategyDimension,
)
from ragforge.domain.serialization import export_json_schemas
from ragforge.errors import ConfigurationError, RAGForgeError
from ragforge.execution import (
    AgentAdapterName,
    ExecutionPlanningService,
    ExecutionRunnerService,
)
from ragforge.experiments import EmpiricalGateId, ExperimentService
from ragforge.governance.approvals import ArchitectureApprovalService
from ragforge.governance.impact import analyze_spec_change
from ragforge.infrastructure.file_store import FileProjectStore
from ragforge.infrastructure.llm_clarification import build_clarification_adapter

app = typer.Typer(
    name="ragforge",
    help="RAGForge AI — Enterprise RAG architecture intelligence and lifecycle CLI.",
    no_args_is_help=True,
)
config_app = typer.Typer(help="Inspect validated runtime configuration (secrets redacted).")
schemas_app = typer.Typer(help="Export and inspect canonical RAGForge AI JSON Schemas.")
discover_app = typer.Typer(help="Run adaptive RAGForge Discover intake with save/resume.")
risk_app = typer.Typer(help="Assess consequence-based risk tiers (R1–R4) and auditable overrides.")
gate_app = typer.Typer(help="Evaluate G1 completeness gates, resolve contradictions, and approve.")
catalog_app = typer.Typer(help="Inspect 6D RAG strategy taxonomy and technology provider registry.")
decision_app = typer.Typer(help="Run deterministic constraints, candidate generation, scoring, and approvals.")
blueprint_app = typer.Typer(help="Export sanitized SolutionBlueprints and SpecForge handoff bundles.")
plan_app = typer.Typer(help="Compile approved blueprints into embedded SpecForge CSEP specs & DAG waves (Phase 2).")
experiment_app = typer.Typer(help="Run Loop B Golden Dataset sweeps and promote winning rag_config.yaml variants.")
eval_app = typer.Typer(help="Evaluate deterministic G9 (Empirical Quality) and G10 (Release Readiness) gates.")
app.add_typer(config_app, name="config")
app.add_typer(schemas_app, name="schemas")
app.add_typer(discover_app, name="discover")
app.add_typer(risk_app, name="risk")
app.add_typer(gate_app, name="gate")
app.add_typer(catalog_app, name="catalog")
app.add_typer(decision_app, name="decision")
app.add_typer(blueprint_app, name="blueprint")
app.add_typer(plan_app, name="plan")
app.add_typer(experiment_app, name="experiment")
app.add_typer(eval_app, name="eval")

console = Console()


@app.command("version")
def version_cmd(
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Display the installed RAGForge AI version."""
    payload = {"product": PRODUCT_NAME, "version": __version__}
    if as_json:
        typer.echo(json.dumps(payload))
        return
    console.print(f"[bold]{PRODUCT_NAME}[/bold] v{__version__}")


@app.command("doctor")
def doctor_cmd(
    workspace: Path = typer.Option(
        Path("."),
        "--workspace",
        "-w",
        help="Target project directory to inspect.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Verify local runtime environment and workspace readiness without mutating files."""
    try:
        cfg = load_config()
    except ConfigurationError as exc:
        typer.echo(f"Configuration error: {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    resolved_workspace = workspace.resolve()
    state_dir = resolved_workspace / cfg.workspace_dir
    report = {
        "product": PRODUCT_NAME,
        "version": __version__,
        "python_version": sys.version.split()[0],
        "workspace_path": str(resolved_workspace),
        "state_dir": str(state_dir),
        "state_dir_exists": state_dir.exists(),
        "llm_provider": cfg.llm_provider,
        "langsmith_enabled": cfg.langsmith_enabled,
        "status": "ok",
    }
    if as_json:
        typer.echo(json.dumps(report, indent=2))
        return

    table = Table(title=f"{PRODUCT_NAME} Doctor")
    table.add_column("Check", style="cyan")
    table.add_column("Value")
    for key, value in report.items():
        table.add_row(key, str(value))
    console.print(table)


@config_app.command("show")
def config_show_cmd(
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Show the active typed configuration with all secret fields redacted."""
    try:
        cfg = load_config()
    except ConfigurationError as exc:
        typer.echo(f"Configuration error: {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    summary = cfg.safe_summary()
    if as_json:
        typer.echo(json.dumps(summary, indent=2))
        return

    table = Table(title=f"{PRODUCT_NAME} Configuration (Redacted)")
    table.add_column("Setting", style="cyan")
    table.add_column("Value")
    for key, value in summary.items():
        table.add_row(key, str(value))
    console.print(table)


@schemas_app.command("export")
def schemas_export_cmd(
    output_dir: Path = typer.Option(
        Path("schemas"),
        "--output-dir",
        "-o",
        help="Directory where canonical JSON Schema files will be written.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Export JSON Schemas for all canonical RAGForge AI domain entities."""
    written = export_json_schemas(output_dir)
    if as_json:
        typer.echo(json.dumps({"count": len(written), "files": [str(p) for p in written]}, indent=2))
        return
    console.print(f"Exported [bold]{len(written)}[/bold] canonical JSON Schemas to {output_dir}")


def _discovery_service(workspace: Path) -> DiscoveryService:
    return DiscoveryService(FileProjectStore(workspace))


@app.command("init")
def init_cmd(
    project_id: str = typer.Option(..., "--project-id", "-p", help="Stable project identifier."),
    name: str = typer.Option(..., "--name", "-n", help="Human-readable project name."),
    owner: str = typer.Option(..., "--owner", "-o", help="Product/project owner identity."),
    description: str = typer.Option("", "--description", help="Short project description."),
    mode: str = typer.Option(
        "greenfield", "--mode", help="Engagement mode: greenfield | brownfield_audit."
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Initialize a new `.ragforge/` project workspace and discovery draft."""
    if mode not in ("greenfield", "brownfield_audit"):
        typer.echo(f"Invalid --mode '{mode}'; expected 'greenfield' or 'brownfield_audit'", err=True)
        raise typer.Exit(code=1)
    engagement: EngagementMode = mode  # type: ignore[assignment]
    try:
        project = _discovery_service(workspace).init_project(
            project_id=project_id,
            name=name,
            owner=owner,
            description=description,
            engagement_mode=engagement,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(project.model_dump_json(indent=2))
        return
    console.print(
        f"Initialized [bold]{project.name}[/bold] ({project.project_id}) "
        f"in {workspace.resolve() / '.ragforge'} [etag: {project.revision_etag}]"
    )


@discover_app.command("questions")
def discover_questions_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    core_only: bool = typer.Option(False, "--core-only", help="Show core intake questions only."),
    section: str | None = typer.Option(None, "--section", "-s", help="Filter by section A–I."),
    unanswered_only: bool = typer.Option(
        False, "--unanswered-only", help="Show only unanswered visible questions."
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """List currently visible discovery questions (respecting conditional branches)."""
    valid_sections = {"A", "B", "C", "D", "E", "F", "G", "H", "I"}
    sec_filter: QuestionnaireSection | None = None
    if section is not None:
        upper = section.upper()
        if upper not in valid_sections:
            typer.echo(f"Invalid section '{section}'; expected A–I", err=True)
            raise typer.Exit(code=1)
        sec_filter = upper  # type: ignore[assignment]

    try:
        questions = _discovery_service(workspace).list_questions(
            core_only=core_only,
            section=sec_filter,
            unanswered_only=unanswered_only,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps([q.model_dump(mode="json") for q in questions], indent=2))
        return

    table = Table(title=f"Visible Discovery Questions ({len(questions)})")
    table.add_column("ID", style="cyan")
    table.add_column("Sec")
    table.add_column("Type")
    table.add_column("Req")
    table.add_column("Prompt")
    for q in questions:
        table.add_row(q.question_id, q.section, q.input_type, "yes" if q.required else "no", q.prompt)
    console.print(table)


@discover_app.command("answer")
def discover_answer_cmd(
    question_id: str = typer.Argument(..., help="Discovery question ID (e.g., A1, B1, E1)."),
    value: str | None = typer.Option(None, "--value", "-v", help="String answer value."),
    value_json: str | None = typer.Option(
        None, "--value-json", help="JSON-encoded answer value (for lists, numbers, booleans)."
    ),
    status: str = typer.Option(
        "confirmed", "--status", help="confirmed | assumed | unknown | not_applicable"
    ),
    actor: str = typer.Option("owner", "--actor", help="Actor recording the answer."),
    expected_etag: str | None = typer.Option(
        None, "--etag", help="Optional optimistic-concurrency revision_etag."
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Record a validated answer and persist the discovery draft."""
    if status not in ("confirmed", "assumed", "unknown", "not_applicable"):
        typer.echo(f"Invalid --status '{status}'", err=True)
        raise typer.Exit(code=1)
    req_status: RequirementStatus = status  # type: ignore[assignment]

    parsed_value: object = value
    if value_json is not None:
        try:
            parsed_value = json.loads(value_json)
        except json.JSONDecodeError as exc:
            typer.echo(f"Invalid --value-json: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    try:
        result = _discovery_service(workspace).record_answer(
            question_id,
            parsed_value,
            actor=actor,
            status=req_status,
            expected_etag=expected_etag,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return
    console.print(
        f"Recorded [bold]{question_id}[/bold] ({req_status}). "
        f"Progress: {result.progress.answered_count}/{result.progress.total_visible} "
        f"({result.progress.completeness_pct}% — informational only). "
        f"Unlocked: {result.newly_unlocked_question_ids}"
    )


@discover_app.command("resume")
def discover_resume_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Resume discovery from persisted `.ragforge/` state without repeating confirmed answers."""
    try:
        summary = _discovery_service(workspace).resume_summary()
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(summary.model_dump_json(indent=2))
        return

    console.print(
        f"[bold]{summary.project_name}[/bold] ({summary.project_id}) — "
        f"status: {summary.project_status}, etag: {summary.revision_etag}"
    )
    console.print(
        f"Answered: {summary.progress.answered_count}/{summary.progress.total_visible} "
        f"(confirmed={summary.progress.confirmed_count}, assumed={summary.progress.assumed_count}, "
        f"unknown={summary.progress.unknown_count}, n/a={summary.progress.not_applicable_count})"
    )
    console.print(f"Remaining required IDs: {summary.progress.remaining_required_ids}")


@discover_app.command("assign-section")
def discover_assign_section_cmd(
    section: str = typer.Argument(..., help="Questionnaire section A–I."),
    assignee: str = typer.Argument(..., help="Owner/reviewer assigned to this section."),
    actor: str = typer.Option("owner", "--actor", help="Actor making the assignment."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Assign a section owner for cross-functional enterprise discovery collaboration."""
    upper = section.upper()
    if upper not in {"A", "B", "C", "D", "E", "F", "G", "H", "I"}:
        typer.echo(f"Invalid section '{section}'; expected A–I", err=True)
        raise typer.Exit(code=1)
    sec: QuestionnaireSection = upper  # type: ignore[assignment]
    try:
        owners = _discovery_service(workspace).assign_section_owner(sec, assignee, actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps(owners, indent=2))
        return
    console.print(f"Assigned section [bold]{sec}[/bold] to {assignee}")


@discover_app.command("ingest-brief")
def discover_ingest_brief_cmd(
    text: str | None = typer.Option(None, "--text", "-t", help="Natural-language project brief."),
    file_path: Path | None = typer.Option(
        None, "--file", "-f", help="Path to a Markdown/text brief file."
    ),
    actor: str = typer.Option("owner", "--actor", help="Actor initiating brief extraction."),
    use_offline_fake: bool = typer.Option(
        False,
        "--use-offline-fake",
        help="Use deterministic offline extractor instead of calling a live LLM provider.",
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Pre-fill `assumed` draft answers and clarification questions from a natural-language brief."""
    if text is None and file_path is None:
        typer.echo("Provide either --text or --file.", err=True)
        raise typer.Exit(code=1)
    brief = text if text is not None else file_path.read_text(encoding="utf-8")  # type: ignore[union-attr]

    try:
        adapter: ClarificationModelPort
        if use_offline_fake:
            adapter = DeterministicFakeClarificationAdapter()
        else:
            adapter = build_clarification_adapter(load_config())
        result = _discovery_service(workspace).ingest_brief(brief, adapter=adapter, actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return
    console.print(
        f"Ingested brief via [bold]{result.provider_name}/{result.model_name}[/bold]: "
        f"accepted={len(result.accepted_proposals)} (tagged 'assumed'), "
        f"rejected={len(result.rejected_proposals)}, "
        f"follow_ups={len(result.open_questions)}, "
        f"security_warnings={len(result.security_warnings)}"
    )


@discover_app.command("confirm")
def discover_confirm_cmd(
    question_id: str = typer.Argument(..., help="Assumed question ID to confirm."),
    actor: str = typer.Option("owner", "--actor", help="Human reviewer confirming the answer."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Promote an AI-extracted `assumed` draft answer to `confirmed` after human review."""
    try:
        result = _discovery_service(workspace).confirm_assumed_answer(question_id, actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return
    console.print(f"Confirmed [bold]{question_id}[/bold] by {actor} (etag: {result.revision_etag})")


@risk_app.command("assess")
def risk_assess_cmd(
    actor: str = typer.Option("owner", "--actor", help="Actor executing risk assessment."),
    review_owner: str | None = typer.Option(
        None, "--review-owner", help="Named risk reviewer (mandatory for R3/R4)."
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Compute deterministic R1–R4 risk classification from E1–E6 consequence ratings."""
    try:
        assessment = _discovery_service(workspace).assess_risk(
            actor=actor, review_owner=review_owner
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(assessment.model_dump_json(indent=2))
        return
    console.print(
        f"Risk tier: [bold]{assessment.effective_tier}[/bold] "
        f"(computed={assessment.computed_tier}) — reviewers={assessment.required_reviewers}"
    )


@risk_app.command("override")
def risk_override_cmd(
    to_tier: str = typer.Option(..., "--to-tier", help="Target risk tier: R1 | R2 | R3 | R4."),
    actor: str = typer.Option(..., "--actor", help="Actor requesting override."),
    approved_by: str = typer.Option(..., "--approved-by", help="Approving reviewer identity."),
    rationale: str = typer.Option(..., "--rationale", help="Audit rationale for the override."),
    review_owner: str | None = typer.Option(None, "--review-owner", help="Optional reviewer owner."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Apply an auditable risk-tier override (independent reviewer required for R3/R4 downgrades)."""
    upper = to_tier.upper()
    if upper not in {"R1", "R2", "R3", "R4"}:
        typer.echo(f"Invalid --to-tier '{to_tier}'; expected R1, R2, R3, or R4", err=True)
        raise typer.Exit(code=1)
    tier: RiskTier = upper  # type: ignore[assignment]
    try:
        assessment = _discovery_service(workspace).override_risk(
            to_tier=tier,
            actor=actor,
            approved_by=approved_by,
            rationale=rationale,
            review_owner=review_owner,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(assessment.model_dump_json(indent=2))
        return
    console.print(
        f"Risk overridden to [bold]{assessment.effective_tier}[/bold] "
        f"(computed={assessment.computed_tier}, approved_by={approved_by})"
    )


@gate_app.command("check-g1")
def gate_check_g1_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Evaluate all eight G1 Discovery exit criteria (`G1-01`–`G1-08`). Exits 2 when blocked."""
    try:
        report = _discovery_service(workspace).evaluate_g1()
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(report.model_dump_json(indent=2))
    else:
        table = Table(title=f"G1 Discovery Gate — {'PASSED' if report.passed else 'BLOCKED'}")
        table.add_column("Check", style="cyan")
        table.add_column("Pass")
        table.add_column("Details")
        for check in report.checks:
            table.add_row(check.check_id, "yes" if check.passed else "NO", check.details)
        console.print(table)

    if not report.passed:
        raise typer.Exit(code=2)


@gate_app.command("resolve-contradiction")
def gate_resolve_contradiction_cmd(
    contradiction_id: str = typer.Argument(..., help="Contradiction ID to resolve."),
    note: str = typer.Option(..., "--note", help="Audit explanation of how it was resolved."),
    resolved_by: str = typer.Option(..., "--by", help="Actor resolving the contradiction."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Mark a blocking discovery contradiction resolved with audit attribution."""
    try:
        record = _discovery_service(workspace).resolve_contradiction(
            contradiction_id, resolution_note=note, resolved_by=resolved_by
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(record.model_dump_json(indent=2))
        return
    console.print(f"Resolved contradiction [bold]{record.contradiction_id}[/bold] by {resolved_by}")


@gate_app.command("approve-g1")
def gate_approve_g1_cmd(
    actor: str = typer.Option(..., "--actor", help="Owner identity approving G1."),
    rationale: str = typer.Option(..., "--rationale", help="Explicit approval rationale."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Approve G1 Discovery baseline and write an immutable versioned snapshot."""
    try:
        approved_spec, snapshot_path = _discovery_service(workspace).approve_g1(
            actor=actor, rationale=rationale
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "specification_id": approved_spec.specification_id,
                    "version": approved_spec.specification_version,
                    "state": approved_spec.state,
                    "snapshot_path": snapshot_path,
                    "snapshot_hash": approved_spec.approval.snapshot_hash
                    if approved_spec.approval
                    else None,
                },
                indent=2,
            )
        )
        return
    console.print(
        f"Approved G1 baseline [bold]v{approved_spec.specification_version}[/bold] -> {snapshot_path}"
    )


@gate_app.command("reopen-g1")
def gate_reopen_g1_cmd(
    actor: str = typer.Option(..., "--actor", help="Actor initiating revision."),
    reason: str = typer.Option(..., "--reason", help="Change reason for superseding baseline."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Supersede an approved G1 baseline to start a new draft version (v+1)."""
    try:
        revised = _discovery_service(workspace).reopen_for_revision(actor=actor, reason=reason)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(revised.model_dump_json(indent=2))
        return
    console.print(
        f"Reopened discovery as draft [bold]v{revised.specification_version}[/bold] "
        "(prior snapshot preserved)."
    )


@catalog_app.command("strategies")
def catalog_strategies_cmd(
    dimension: str | None = typer.Option(
        None, "--dimension", "-d", help="Optional filter by one of the 6 strategy dimensions."
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """List data-driven RAG strategy patterns classified across the 6 dimensions."""
    catalog = StrategyCatalog.load_default()
    valid_dims = {
        "retrieval_architecture",
        "query_transformation",
        "retrieval_enhancement",
        "orchestration",
        "knowledge_modality",
        "reasoning_pattern",
    }
    if dimension is not None:
        if dimension not in valid_dims:
            typer.echo(f"Invalid dimension '{dimension}'; expected one of {sorted(valid_dims)}", err=True)
            raise typer.Exit(code=1)
        dim: StrategyDimension = dimension  # type: ignore[assignment]
        items = catalog.by_dimension(dim)
    else:
        items = catalog.all_strategies

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "catalog_version": catalog.version,
                    "count": len(items),
                    "strategies": [s.model_dump(mode="json") for s in items],
                },
                indent=2,
            )
        )
        return

    table = Table(title=f"RAG Strategy Catalogue v{catalog.version} ({len(items)})")
    table.add_column("ID", style="cyan")
    table.add_column("Dimension")
    table.add_column("Complexity")
    table.add_column("Name")
    for s in items:
        table.add_row(s.strategy_id, s.dimension, str(s.complexity_level), s.name)
    console.print(table)


@catalog_app.command("providers")
def catalog_providers_cmd(
    category: str | None = typer.Option(None, "--category", "-c", help="Optional provider category."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """List source-attributed technology providers with verification and operational status."""
    registry = ProviderRegistry.load_default()
    valid_cats = {
        "llm",
        "embedding",
        "reranker",
        "vector_database",
        "lexical_search",
        "graph_database",
        "document_processing",
        "backend",
        "relational_storage",
        "observability",
        "deployment",
    }
    if category is not None:
        if category not in valid_cats:
            typer.echo(f"Invalid category '{category}'; expected one of {sorted(valid_cats)}", err=True)
            raise typer.Exit(code=1)
        cat: ProviderCategory = category  # type: ignore[assignment]
        items = registry.by_category(cat)
    else:
        items = registry.all_providers

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "registry_version": registry.version,
                    "handbook_baseline": registry.handbook_baseline,
                    "count": len(items),
                    "providers": [p.model_dump(mode="json") for p in items],
                },
                indent=2,
            )
        )
        return

    table = Table(title=f"Technology Provider Registry v{registry.version} ({len(items)})")
    table.add_column("ID", style="cyan")
    table.add_column("Category")
    table.add_column("Verified")
    table.add_column("Operational")
    table.add_column("Package")
    for p in items:
        table.add_row(
            p.provider_id,
            p.category,
            p.verification_status,
            "yes" if p.operational_implemented else "registry-only",
            p.package_name or "-",
        )
    console.print(table)


@catalog_app.command("check-compat")
def catalog_check_compat_cmd(
    strategy_ids: list[str] = typer.Argument(..., help="Strategy IDs to test for compatibility."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Check whether a set of RAG strategy patterns can be composed legally."""
    catalog = StrategyCatalog.load_default()
    try:
        report = catalog.check_composition(strategy_ids)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(report.model_dump_json(indent=2))
    else:
        console.print(
            f"Compatible: [bold]{'YES' if report.compatible else 'NO'}[/bold] "
            f"(complexity={report.total_complexity}, violations={report.violations}, "
            f"missing_prereqs={report.missing_prerequisites})"
        )
    if not report.compatible:
        raise typer.Exit(code=2)


@decision_app.command("candidates")
def decision_candidates_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    provisional: bool = typer.Option(
        False,
        "--provisional",
        help="Allow running exploratory triage on an unapproved draft (watermarked DRAFT).",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Normalize requirements, filter hard constraints, and generate curated architecture archetypes."""
    try:
        result = DecisionService(FileProjectStore(workspace)).generate_candidates(
            provisional=provisional
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return

    banner = " [PROVISIONAL TRIAGE — UNAPPROVED]" if result.is_provisional_triage else ""
    table = Table(title=f"Architecture Candidates{banner} (non_rag_recommended={result.non_rag_recommended})")
    table.add_column("ID", style="cyan")
    table.add_column("Status")
    table.add_column("Framework")
    table.add_column("Name")
    for c in result.viable_candidates:
        table.add_row(c.candidate_id, "VIABLE", c.orchestration_framework, c.name)
    for c in result.rejected_candidates:
        rules = ", ".join(e.rule_id for e in c.exclusions)
        table.add_row(c.candidate_id, f"EXCLUDED ({rules})", c.orchestration_framework, c.name)
    console.print(table)


@decision_app.command("recommend")
def decision_recommend_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    actor: str = typer.Option("owner", "--actor", help="Actor initiating architecture recommendation."),
    provisional: bool = typer.Option(
        False,
        "--provisional",
        help="Run exploratory scoring on an unapproved draft without mutating project state.",
    ),
    weights_json: str | None = typer.Option(
        None,
        "--weights-json",
        help="Optional JSON object overriding any of the 7 scoring dimension weights.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Score viable candidates deterministically and generate DecisionTrace + proposed ADR-RAG."""
    weights: ScoringWeights | None = None
    if weights_json is not None:
        try:
            raw_weights = json.loads(weights_json)
            weights = ScoringWeights.model_validate(raw_weights)
        except Exception as exc:
            typer.echo(f"Invalid --weights-json: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    try:
        trace, decision = DecisionService(FileProjectStore(workspace)).recommend(
            actor=actor,
            provisional=provisional,
            weights=weights,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "decision_trace": trace.model_dump(mode="json"),
                    "architecture_decision": decision.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        return

    banner = " [PROVISIONAL TRIAGE — UNAPPROVED]" if trace.is_provisional_triage else ""
    table = Table(
        title=(
            f"{decision.decision_id}: Architecture Ranking{banner} "
            f"(confidence={trace.confidence}, heuristic-only)"
        )
    )
    table.add_column("Rank", style="bold")
    table.add_column("Candidate ID", style="cyan")
    table.add_column("Net Score")
    table.add_column("Weighted")
    table.add_column("Penalty")
    table.add_column("Est. P95 (ms)")
    table.add_column("Est. $/mo")
    table.add_column("Status")

    for idx, cand in enumerate(trace.viable_candidates, start=1):
        est = cand.cost_latency_estimate
        lat_str = (
            f"{est.p95_latency_ms.low:.0f}–{est.p95_latency_ms.high:.0f} ({est.p95_latency_ms.expected:.0f})"
            if est
            else "-"
        )
        cost_str = (
            f"${est.monthly_cost_usd.low:.0f}–${est.monthly_cost_usd.high:.0f} (${est.monthly_cost_usd.expected:.0f})"
            if est
            else "-"
        )
        status_label = "RECOMMENDED" if idx == 1 else "VIABLE"
        table.add_row(
            f"#{idx}",
            cand.candidate_id,
            f"{cand.net_heuristic_score:.2f}",
            f"{cand.weighted_score:.2f}",
            f"-{cand.complexity_penalty:.2f}",
            lat_str,
            cost_str,
            status_label,
        )
    for rej in trace.rejected_candidates:
        rules = ", ".join(e.rule_id for e in rej.exclusions)
        table.add_row("-", rej.candidate_id, "-", "-", "-", "-", "-", f"EXCLUDED ({rules})")

    console.print(table)
    console.print(f"[bold]Rationale:[/bold] {decision.rationale}")
    if trace.evidence_gaps:
        console.print("[bold]Evidence Gaps (Data-Reality Cap):[/bold]")
        for gap in trace.evidence_gaps:
            console.print(f"  - {gap}")
    if trace.validation_spikes:
        console.print("[bold]Day-1 Validation Spikes:[/bold]")
        for spike in trace.validation_spikes:
            console.print(f"  - {spike}")


@decision_app.command("review")
def decision_review_cmd(
    decision_id: str = typer.Argument(..., help="ArchitectureDecision ID (e.g., ADR-RAG-001)."),
    actor: str = typer.Option("owner", "--actor", help="Actor submitting the decision for review."),
    note: str = typer.Option(
        "Submitted proposed architecture for formal G4 review.",
        "--note",
        help="Review submission note.",
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Transition a proposed `ArchitectureDecision` into `under_review` for G4 governance."""
    try:
        updated = ArchitectureApprovalService(FileProjectStore(workspace)).submit_for_review(
            decision_id, actor=actor, note=note
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(updated.model_dump_json(indent=2))
        return
    console.print(
        f"Submitted [bold]{updated.decision_id}[/bold] v{updated.artifact_version} -> state='{updated.state}'"
    )


@decision_app.command("approve")
def decision_approve_cmd(
    decision_id: str = typer.Argument(..., help="ArchitectureDecision ID (e.g., ADR-RAG-001)."),
    actor: str = typer.Option(..., "--actor", help="Owner identity approving G4 architecture."),
    rationale: str = typer.Option(..., "--rationale", help="Explicit audit rationale."),
    reviewer_signoff: list[str] = typer.Option(
        [],
        "--reviewer-signoff",
        help="Named reviewer sign-off (repeatable; mandatory for R3/R4 tiers).",
    ),
    condition: list[str] = typer.Option(
        [],
        "--condition",
        help="Optional approval condition (repeatable).",
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Formally approve an `under_review` `ArchitectureDecision` at Gate G4."""
    try:
        approved = ArchitectureApprovalService(FileProjectStore(workspace)).approve(
            decision_id,
            actor=actor,
            rationale=rationale,
            conditions=condition,
            reviewer_signoffs=reviewer_signoff,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(approved.model_dump_json(indent=2))
        return
    console.print(
        f"Approved [bold]{approved.decision_id}[/bold] v{approved.artifact_version} "
        f"(approval_id={approved.approval.approval_id if approved.approval else '-'})"
    )


@decision_app.command("reject")
def decision_reject_cmd(
    decision_id: str = typer.Argument(..., help="ArchitectureDecision ID."),
    actor: str = typer.Option(..., "--actor", help="Reviewer rejecting the architecture."),
    rationale: str = typer.Option(..., "--rationale", help="Audit rationale for rejection."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Reject an `under_review` `ArchitectureDecision` with audit attribution."""
    try:
        rejected = ArchitectureApprovalService(FileProjectStore(workspace)).reject(
            decision_id, actor=actor, rationale=rationale
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(rejected.model_dump_json(indent=2))
        return
    console.print(f"Rejected [bold]{rejected.decision_id}[/bold] by {actor}")


@decision_app.command("revise")
def decision_revise_cmd(
    decision_id: str = typer.Argument(..., help="ArchitectureDecision ID."),
    actor: str = typer.Option(..., "--actor", help="Actor requesting revision."),
    reason: str = typer.Option(..., "--reason", help="Audit reason for requesting revision."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Request revision on an `under_review` or `approved` decision (creating v+1 if approved)."""
    try:
        revised = ArchitectureApprovalService(FileProjectStore(workspace)).request_revision(
            decision_id, actor=actor, reason=reason
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(revised.model_dump_json(indent=2))
        return
    console.print(
        f"Marked [bold]{revised.decision_id}[/bold] v{revised.artifact_version} -> state='{revised.state}'"
    )


@gate_app.command("impact")
def gate_impact_cmd(
    from_version: int = typer.Option(
        1, "--from-version", help="Baseline approved UseCaseSpecification snapshot version."
    ),
    to_version: int | None = typer.Option(
        None,
        "--to-version",
        help="Target approved snapshot version (omit to compare against current discovery draft).",
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Compute a deterministic change-impact report between two specification versions."""
    try:
        store = FileProjectStore(workspace)
        project = store.load_project()
        baseline = store.load_use_case_snapshot(from_version)
        if to_version is not None:
            target = store.load_use_case_snapshot(to_version)
        else:
            draft = store.load_discovery_draft()
            if draft is None:
                typer.echo("Error: no active discovery draft found; pass --to-version.", err=True)
                raise typer.Exit(code=1)
            target = draft.specification

        active_dec = (
            store.load_architecture_decision(project.active_decision_id)
            if project.active_decision_id
            else None
        )
        active_bp = (
            store.load_blueprint(project.active_blueprint_id)
            if project.active_blueprint_id
            else None
        )
        report = analyze_spec_change(
            baseline, target, active_decision=active_dec, active_blueprint=active_bp
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(report.model_dump_json(indent=2))
        return

    console.print(
        f"[bold]Change-Impact Report (v{report.baseline_version} -> v{report.target_version}):[/bold] "
        f"severity={report.overall_severity}, re_recommend={report.requires_re_recommendation}, "
        f"re_approve={report.requires_re_approval}"
    )
    for item in report.changes:
        console.print(f"  - [{item.severity}] {item.field}: {item.impact_summary}")
    if report.invalidated_artifacts:
        console.print(f"Invalidated artifacts: {report.invalidated_artifacts}")


@blueprint_app.command("export")
def blueprint_export_cmd(
    decision_id: str | None = typer.Option(
        None, "--decision-id", help="Approved ArchitectureDecision ID (defaults to active decision)."
    ),
    actor: str = typer.Option("owner", "--actor", help="Actor initiating blueprint export."),
    output_dir: Path | None = typer.Option(
        None, "--output-dir", "-o", help="Optional target directory for exported blueprint bundle."
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Export a sanitized SolutionBlueprint (YAML/JSON/MD/Mermaid) + SpecForge handoff bundle."""
    try:
        store = FileProjectStore(workspace)
        bp, export_res = BlueprintService(store, workspace).export(
            actor=actor, decision_id=decision_id, output_dir=output_dir
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "blueprint": bp.model_dump(mode="json"),
                    "export": export_res.model_dump(mode="json"),
                },
                indent=2,
            )
        )
        return

    console.print(
        f"Exported sanitized blueprint [bold]{bp.blueprint_id}[/bold] -> {export_res.output_dir}"
    )
    for fpath in export_res.files_written:
        console.print(f"  - {fpath}")


@plan_app.command("compile")
def plan_compile_cmd(
    blueprint_id: str | None = typer.Option(
        None, "--blueprint-id", help="Approved SolutionBlueprint ID (defaults to active blueprint)."
    ),
    actor: str = typer.Option("owner", "--actor", help="Actor compiling the CSEP plan."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing compiled CSEP workspace."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Compile an approved SolutionBlueprint into embedded SpecForge CSEP specs & DAG waves."""
    try:
        store = FileProjectStore(workspace)
        compiled = ExecutionPlanningService(store, workspace).compile_plan(
            actor=actor, blueprint_id=blueprint_id, force=force
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(compiled.model_dump_json(indent=2))
        return

    console.print(
        f"Compiled [bold]{len(compiled.spec_ids)}[/bold] RAG specs into "
        f"{compiled.kernel_name} v{compiled.kernel_version} "
        f"(validation_score={compiled.validation.overall_score}/100, blockers=0)"
    )
    console.print(f"CSEP root: {compiled.csep_root}")
    console.print(f"Parameterized rag_config.yaml: {compiled.rag_config_path}")
    for wave in compiled.plan.waves:
        console.print(f"  Wave {wave.wave_index}: {', '.join(wave.spec_ids)}")


@plan_app.command("status")
def plan_status_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Display compiled CSEP DAG waves, critical path, and live per-spec statuses."""
    try:
        store = FileProjectStore(workspace)
        plan = ExecutionPlanningService(store, workspace).status()
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(plan.model_dump_json(indent=2))
        return

    table = Table(
        title=f"RAGForge CSEP Execution Plan ({plan.kernel_name} v{plan.kernel_version}, next={plan.next_spec_id or 'none'})"
    )
    table.add_column("Seq")
    table.add_column("Spec ID", style="cyan")
    table.add_column("Phase")
    table.add_column("Status")
    table.add_column("Depends On")
    table.add_column("Title")
    for t in plan.tasks:
        table.add_row(
            str(t.seq),
            t.spec_id,
            str(t.phase),
            t.status,
            ", ".join(t.depends_on) or "-",
            t.title,
        )
    console.print(table)
    console.print(
        f"Critical path ({plan.critical_weight} pts): {' -> '.join(plan.critical_path)}"
    )


@plan_app.command("next")
def plan_next_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Show the next eligible ready specification unit from the CSEP DAG."""
    try:
        store = FileProjectStore(workspace)
        nxt = ExecutionPlanningService(store, workspace).next_ready()
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps({"next_spec_id": nxt}, indent=2))
        return
    if nxt is None:
        console.print("No specs are currently ready. Approve compiled specs via `ragforge plan approve all --actor <you>`.")
        return
    console.print(f"Next ready specification: [bold cyan]{nxt}[/bold cyan]")


@plan_app.command("approve")
def plan_approve_cmd(
    spec_ids: list[str] = typer.Argument(..., help="Spec ID(s) to approve, or 'all'."),
    actor: str = typer.Option(..., "--actor", help="Human owner approving the specification unit(s)."),
    note: str | None = typer.Option(None, "--note", help="Optional approval audit note."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Approve compiled CSEP specification unit(s) through the embedded kernel state machine."""
    try:
        store = FileProjectStore(workspace)
        transitions = ExecutionPlanningService(store, workspace).approve_specs(
            spec_ids, actor=actor, note=note
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps({"transitions": transitions}, indent=2))
        return
    for msg in transitions:
        console.print(f"  - {msg}")


@app.command("execute")
def execute_cmd(
    spec_id: str = typer.Argument(..., help="Approved CSEP specification ID (e.g., SPEC-CORE-001)."),
    agent: str = typer.Option(
        "assisted",
        "--agent",
        "-a",
        help="Coding agent adapter: 'claude-code', 'antigravity', or 'assisted'.",
    ),
    actor: str = typer.Option("owner", "--actor", help="Human owner authorizing the execution contract."),
    allow_dirty: bool = typer.Option(
        False,
        "--allow-dirty",
        help="Permit starting execution when the Git working tree has uncommitted changes.",
    ),
    retry: bool = typer.Option(False, "--retry", help="Retry a rework-required or interrupted execution."),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Run all CSEP prechecks and generate contract/command preview without spawning external tools.",
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Execute one approved CSEP specification via Claude Code, Antigravity, or Assisted mode."""
    if agent not in ("assisted", "claude-code", "antigravity"):
        typer.echo(
            f"Error: unsupported --agent '{agent}'. Choose 'claude-code', 'antigravity', or 'assisted'.",
            err=True,
        )
        raise typer.Exit(code=1)
    adapter_name: AgentAdapterName = agent  # type: ignore[assignment]
    try:
        store = FileProjectStore(workspace)
        result = ExecutionRunnerService(store, workspace).execute(
            spec_id,
            agent=adapter_name,
            actor=actor,
            allow_dirty=allow_dirty,
            retry=retry,
            dry_run=dry_run,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return

    console.print(
        f"[bold]{result.spec_id}[/bold] ({result.execution_id}) -> "
        f"adapter=[cyan]{result.adapter}[/cyan], status=[bold]{result.status}[/bold], "
        f"run_state={result.run_state}"
    )
    console.print(f"Contract SHA-256: {result.contract_sha256[:16]}...")
    console.print(f"Focused context:  {result.context_path}")
    if result.handoff_path:
        console.print(f"Handoff JSON:     {result.handoff_path}")
    if result.recommended_skills:
        console.print(f"LangChain skills: {', '.join(result.recommended_skills)}")
    console.print(result.message)


@app.command("verify")
def verify_cmd(
    actor: str = typer.Option(
        "ragforge-validator", "--actor", help="Validator actor recorded in the audit trail."
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Run independent L4 Git scope guard, L1-L3 commands, and L5 conformance checks on the active execution."""
    try:
        store = FileProjectStore(workspace)
        outcome = ExecutionRunnerService(store, workspace).verify(actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(outcome.model_dump_json(indent=2))
        return

    console.print(
        f"Validated [bold]{outcome.spec_id}[/bold] ({outcome.execution_id}): "
        f"verdict=[bold]{outcome.verdict}[/bold], status={outcome.new_status}, "
        f"scope={'PASS' if outcome.scope_passed else 'FAIL'}, "
        f"checks={outcome.automated_checks_passed}/{outcome.automated_checks_total}"
    )
    console.print(f"Evidence report: {outcome.report_path}")
    if outcome.scope_violations:
        for violation in outcome.scope_violations:
            console.print(f"  [red]- {violation}[/red]")


@app.command("review")
def review_cmd(
    spec_id: str = typer.Argument(..., help="Specification ID in `review-pending` state."),
    approve: bool = typer.Option(False, "--approve", help="Approve L6 human review (completes spec)."),
    reject: bool = typer.Option(False, "--reject", help="Reject L6 human review (returns for rework)."),
    actor: str = typer.Option(..., "--actor", help="Human reviewer recording L6 sign-off."),
    note: str | None = typer.Option(None, "--note", help="Review note (required when rejecting)."),
    accept_findings: bool = typer.Option(
        False,
        "--accept-findings",
        help="Explicitly acknowledge empty diff or high-severity L5 findings when approving.",
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Record L6 human acceptance or rejection for a validated specification execution."""
    if approve == reject:
        typer.echo("Error: pass exactly one of --approve or --reject.", err=True)
        raise typer.Exit(code=1)
    try:
        store = FileProjectStore(workspace)
        outcome = ExecutionRunnerService(store, workspace).review(
            spec_id,
            approve=approve,
            reviewer=actor,
            notes=note,
            accept_findings=accept_findings,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(outcome.model_dump_json(indent=2))
        return

    console.print(
        f"L6 review recorded for [bold]{outcome.spec_id}[/bold]: "
        f"status=[bold]{outcome.new_status}[/bold], unlocked={outcome.auto_unlocked}"
    )


@app.command("cancel")
def cancel_cmd(
    actor: str = typer.Option("owner", "--actor", help="Human owner cancelling the active execution."),
    reason: str = typer.Option("Cancelled by user", "--reason", help="Audit reason for cancellation."),
    discard: bool = typer.Option(
        False, "--discard", help="Revert application file changes since contract baseline."
    ),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Cancel the active CSEP execution and release the exclusive workspace lock."""
    try:
        store = FileProjectStore(workspace)
        msg = ExecutionRunnerService(store, workspace).cancel(
            actor=actor, reason=reason, discard=discard
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps({"message": msg}, indent=2))
        return
    console.print(msg)


@app.command("mcp")
def mcp_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
) -> None:
    """Start the RAGForge AI Stdio MCP Server for Claude Code and Antigravity."""
    from ragforge.mcp import run_stdio_server

    try:
        run_stdio_server(workspace=workspace.resolve())
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc


@experiment_app.command("seed-dataset")
def experiment_seed_dataset_cmd(
    dataset_id: str = typer.Option("GDS-001", "--dataset-id", help="Golden dataset identifier."),
    actor: str = typer.Option("owner", "--actor", help="Actor creating the golden dataset."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Seed a deterministic starter GoldenDataset covering IDs, policies, abstention, and ACL negative tests."""
    try:
        svc = ExperimentService(FileProjectStore(workspace), workspace)
        ds = svc.seed_starter_dataset(dataset_id=dataset_id, actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(ds.model_dump_json(indent=2))
        return
    console.print(
        f"Seeded GoldenDataset [bold]{ds.dataset_id}[/bold] v{ds.version} "
        f"({len(ds.documents)} docs, {len(ds.cases)} cases, sha={ds.sha256[:19]}...)"
    )


@experiment_app.command("sweep")
def experiment_sweep_cmd(
    dataset_id: str = typer.Option("GDS-001", "--dataset-id", help="Golden dataset ID to evaluate against."),
    actor: str = typer.Option("owner", "--actor", help="Actor running the Loop B sweep."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Run a Loop B hyperparameter sweep over `rag_config.yaml` variants and score each arm against G9."""
    try:
        svc = ExperimentService(FileProjectStore(workspace), workspace)
        exp = svc.run_sweep(dataset_id=dataset_id, actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(exp.model_dump_json(indent=2))
        return

    table = Table(
        title=f"Loop B Experiment {exp.experiment_id} (dataset={exp.dataset_id} v{exp.dataset_version}, winner={exp.recommended_winner_run_id or 'none'})"
    )
    table.add_column("Run ID", style="cyan")
    table.add_column("Variant")
    table.add_column("Recall@10")
    table.add_column("Faithful")
    table.add_column("Citations")
    table.add_column("ACL Leak")
    table.add_column("P95 ms")
    table.add_column("G9 Gate")
    for run in exp.runs:
        m = run.metrics
        table.add_row(
            run.run_id,
            run.variant.label,
            f"{m.recall_at_10:.2f}",
            f"{m.faithfulness_groundedness:.2f}",
            f"{m.citation_attribution_accuracy:.2f}",
            f"{m.acl_leakage_rate:.2f}",
            f"{m.p95_end_to_end_latency_ms:.0f}",
            "[green]PASS[/green]" if run.g9_report.passed else "[red]FAIL[/red]",
        )
    console.print(table)


@experiment_app.command("list")
def experiment_list_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """List persisted Loop B RAG experiments and promoted winners."""
    try:
        svc = ExperimentService(FileProjectStore(workspace), workspace)
        exps = svc.list_experiments()
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps([e.model_dump(mode="json") for e in exps], indent=2))
        return
    if not exps:
        console.print("No Loop B experiments found. Run `ragforge experiment seed-dataset` then `ragforge experiment sweep`.")
        return
    for e in exps:
        console.print(
            f"- [bold]{e.experiment_id}[/bold] (dataset={e.dataset_id}, arms={len(e.runs)}, "
            f"winner={e.recommended_winner_run_id or 'none'}, promoted={e.promoted_run_id or 'none'})"
        )


@experiment_app.command("promote")
def experiment_promote_cmd(
    experiment_id: str = typer.Argument(..., help="RAGExperiment ID (e.g., EXP-001)."),
    run_id: str = typer.Argument(..., help="Winning G9-passing Run ID (e.g., EXP-001-R02)."),
    actor: str = typer.Option(..., "--actor", help="Human engineer promoting the winning rag_config.yaml."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Promote a G9-passing Loop B experiment arm into versioned `.ragforge/csep/rag_config.yaml`."""
    try:
        svc = ExperimentService(FileProjectStore(workspace), workspace)
        updated, cfg_path = svc.promote_variant(experiment_id, run_id, actor=actor)
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(
            json.dumps(
                {"experiment": updated.model_dump(mode="json"), "rag_config_path": cfg_path},
                indent=2,
            )
        )
        return
    console.print(
        f"Promoted [bold green]{run_id}[/bold green] from {experiment_id} -> {cfg_path}"
    )


@eval_app.command("check")
def eval_check_cmd(
    gate: str = typer.Option("G9", "--gate", help="Empirical gate to verify: 'G9' or 'G10'."),
    experiment_id: str | None = typer.Option(None, "--experiment-id", help="Target experiment ID (defaults to latest)."),
    run_id: str | None = typer.Option(None, "--run-id", help="Target run ID (defaults to promoted/winner)."),
    actor: str | None = typer.Option(None, "--actor", help="Human sign-off actor (required for G10 on high-risk plans)."),
    rationale: str | None = typer.Option(None, "--rationale", help="Human release sign-off rationale for G10."),
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
) -> None:
    """Verify deterministic G9 or G10 empirical gate (exits 0 on PASS, 2 on FAIL for CI/SpecForge)."""
    gate_upper = gate.upper()
    if gate_upper not in ("G9", "G10"):
        typer.echo(f"Error: unsupported --gate '{gate}'. Choose 'G9' or 'G10'.", err=True)
        raise typer.Exit(code=1)
    gate_id: EmpiricalGateId = gate_upper  # type: ignore[assignment]
    try:
        svc = ExperimentService(FileProjectStore(workspace), workspace)
        report = svc.check_gate(
            gate_id,
            experiment_id=experiment_id,
            run_id=run_id,
            signoff_actor=actor,
            signoff_rationale=rationale,
        )
    except RAGForgeError as exc:
        typer.echo(f"Error ({exc.code}): {exc.message}", err=True)
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(report.model_dump_json(indent=2))
    else:
        status_str = "[bold green]PASS[/bold green]" if report.passed else "[bold red]FAIL[/bold red]"
        console.print(
            f"Gate [bold]{report.gate}[/bold] ({report.experiment_id}/{report.run_id}): {status_str}"
        )
        for chk in report.checks:
            mark = "[green]PASS[/green]" if chk.passed else "[red]FAIL[/red]"
            console.print(
                f"  - [{chk.layer}] {chk.metric_name}: {chk.actual} ({chk.operator} {chk.threshold} {chk.unit}) -> {mark}"
            )
        if report.blocking_failures:
            console.print("[red]Blocking failures:[/red]")
            for fail in report.blocking_failures:
                console.print(f"  * {fail}")

    if not report.passed:
        raise typer.Exit(code=2)


@app.command("ui")
def ui_cmd(
    workspace: Path = typer.Option(Path("."), "--workspace", "-w", help="Project workspace path."),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (defaults to loopback 127.0.0.1)."),
    port: int = typer.Option(8000, "--port", help="HTTP port for local Web Form UI & API."),
    allow_network: bool = typer.Option(
        False,
        "--allow-network",
        help="Explicitly permit binding beyond loopback (127.0.0.1/localhost).",
    ),
    no_open: bool = typer.Option(
        False,
        "--no-open",
        help="Do not automatically open the browser tab on startup.",
    ),
) -> None:
    """Launch the local RAGForge AI Web Form UI and REST API (zero Node.js required)."""
    import webbrowser

    import uvicorn

    from ragforge.api import create_app

    if host not in ("127.0.0.1", "localhost", "::1") and not allow_network:
        typer.echo(
            f"Refusing to bind non-loopback host '{host}' without explicit --allow-network flag.",
            err=True,
        )
        raise typer.Exit(code=1)

    cfg = load_config()
    fastapi_app = create_app(workspace.resolve(), config=cfg)
    url = f"http://{host}:{port}"
    console.print(f"Starting [bold]{PRODUCT_NAME}[/bold] Web Form UI at [cyan]{url}[/cyan]")
    console.print(f"Workspace: {workspace.resolve()}")
    if not no_open:
        webbrowser.open(url)
    uvicorn.run(fastapi_app, host=host, port=port, log_level=cfg.log_level.lower())


def main() -> None:
    """Console script entrypoint for `ragforge` and `rf`."""
    app()


if __name__ == "__main__":
    main()
