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
from ragforge.domain.serialization import export_json_schemas
from ragforge.errors import ConfigurationError

app = typer.Typer(
    name="ragforge",
    help="RAGForge AI — Enterprise RAG architecture intelligence and lifecycle CLI.",
    no_args_is_help=True,
)
config_app = typer.Typer(help="Inspect validated runtime configuration (secrets redacted).")
schemas_app = typer.Typer(help="Export and inspect canonical RAGForge AI JSON Schemas.")
app.add_typer(config_app, name="config")
app.add_typer(schemas_app, name="schemas")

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


def main() -> None:
    """Console script entrypoint for `ragforge` and `rf`."""
    app()


if __name__ == "__main__":
    main()
