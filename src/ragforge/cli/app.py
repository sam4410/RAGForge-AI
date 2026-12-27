"""Typer CLI entrypoint for RAGForge AI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ragforge import PRODUCT_NAME, __version__
from ragforge.config import load_config
from ragforge.discover.service import DiscoveryService
from ragforge.domain import (
    EngagementMode,
    QuestionnaireSection,
    RequirementStatus,
)
from ragforge.domain.serialization import export_json_schemas
from ragforge.errors import ConfigurationError, RAGForgeError
from ragforge.infrastructure.file_store import FileProjectStore

app = typer.Typer(
    name="ragforge",
    help="RAGForge AI — Enterprise RAG architecture intelligence and lifecycle CLI.",
    no_args_is_help=True,
)
config_app = typer.Typer(help="Inspect validated runtime configuration (secrets redacted).")
schemas_app = typer.Typer(help="Export and inspect canonical RAGForge AI JSON Schemas.")
discover_app = typer.Typer(help="Run adaptive RAGForge Discover intake with save/resume.")
app.add_typer(config_app, name="config")
app.add_typer(schemas_app, name="schemas")
app.add_typer(discover_app, name="discover")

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
        f"(confirmed={summary.progress.confirmed_count}, unknown={summary.progress.unknown_count}, "
        f"n/a={summary.progress.not_applicable_count})"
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


def main() -> None:
    """Console script entrypoint for `ragforge` and `rf`."""
    app()


if __name__ == "__main__":
    main()
