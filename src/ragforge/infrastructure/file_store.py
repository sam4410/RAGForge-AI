"""Git-friendly local YAML/JSON `.ragforge/` persistence adapter (ADR-003, ADR-008)."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from ragforge import WORKSPACE_DIR_NAME
from ragforge.domain import (
    Project,
    UseCaseSpecification,
    dump_json,
    dump_yaml,
    load_json,
    load_yaml,
    utc_now,
)
from ragforge.errors import (
    ConcurrencyConflictError,
    ImmutableArtifactError,
    SchemaValidationError,
)
from ragforge.governance.store import AuditEvent, DiscoveryDraft


def _next_etag(current_etag: str) -> str:
    if current_etag.startswith("rev-") and current_etag[4:].isdigit():
        return f"rev-{int(current_etag[4:]) + 1}"
    return "rev-2"


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".yaml")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        # Retry briefly on transient Windows AV/indexer file-handle locks during atomic replace.
        for attempt in range(5):
            try:
                tmp_path.replace(path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.01 * (2**attempt))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class FileProjectStore:
    """Versioned YAML/JSON local filesystem implementation of `ProjectStore`."""

    def __init__(self, workspace_root: Path, state_dir_name: str = WORKSPACE_DIR_NAME) -> None:
        if ".." in Path(state_dir_name).parts:
            raise SchemaValidationError("state_dir_name must not contain '..' path traversal")
        self.workspace_root = workspace_root.resolve()
        self.state_dir = (self.workspace_root / state_dir_name).resolve()
        self._project_file = self.state_dir / "project.yaml"
        self._draft_file = self.state_dir / "discovery" / "draft.yaml"
        self._snapshots_dir = self.state_dir / "discovery" / "snapshots"
        self._audit_file = self.state_dir / "history" / "audit.jsonl"

    def exists(self) -> bool:
        return self._project_file.exists()

    def load_project(self) -> Project:
        if not self._project_file.exists():
            raise SchemaValidationError(
                f"No RAGForge AI project found at '{self._project_file}'. Run `ragforge init` first."
            )
        return load_yaml(self._project_file.read_text(encoding="utf-8"), Project)

    def save_project(self, project: Project, *, expected_etag: str | None = None) -> Project:
        if self._project_file.exists():
            existing = self.load_project()
            if expected_etag is not None and existing.revision_etag != expected_etag:
                raise ConcurrencyConflictError(
                    f"Stale project write: expected revision_etag '{expected_etag}', "
                    f"found '{existing.revision_etag}'",
                    details={
                        "expected_etag": expected_etag,
                        "actual_etag": existing.revision_etag,
                    },
                )
            new_etag = _next_etag(existing.revision_etag)
        else:
            if expected_etag is not None:
                raise ConcurrencyConflictError(
                    f"Project does not exist yet; cannot match expected_etag '{expected_etag}'"
                )
            new_etag = project.revision_etag

        updated = project.model_copy(update={"revision_etag": new_etag, "updated_at": utc_now()})
        _atomic_write_text(self._project_file, dump_yaml(updated))
        return updated

    def load_discovery_draft(self) -> DiscoveryDraft | None:
        if not self._draft_file.exists():
            return None
        return load_yaml(self._draft_file.read_text(encoding="utf-8"), DiscoveryDraft)

    def save_discovery_draft(self, draft: DiscoveryDraft) -> None:
        updated = draft.model_copy(update={"updated_at": utc_now()})
        _atomic_write_text(self._draft_file, dump_yaml(updated))

    def save_use_case_snapshot(self, spec: UseCaseSpecification) -> str:
        target = self._snapshots_dir / f"v{spec.specification_version}.yaml"
        if target.exists():
            raise ImmutableArtifactError(
                f"Immutable snapshot v{spec.specification_version} already exists at '{target}' "
                "and cannot be overwritten."
            )
        _atomic_write_text(target, dump_yaml(spec))
        return str(target)

    def load_use_case_snapshot(self, version: int) -> UseCaseSpecification:
        target = self._snapshots_dir / f"v{version}.yaml"
        if not target.exists():
            raise SchemaValidationError(
                f"Use-case snapshot v{version} not found at '{target}'"
            )
        return load_yaml(target.read_text(encoding="utf-8"), UseCaseSpecification)

    def list_use_case_snapshots(self) -> list[int]:
        if not self._snapshots_dir.exists():
            return []
        versions: list[int] = []
        for path in self._snapshots_dir.glob("v*.yaml"):
            stem = path.stem[1:]
            if stem.isdigit():
                versions.append(int(stem))
        return sorted(versions)

    def append_audit_event(self, event: AuditEvent) -> None:
        self._audit_file.parent.mkdir(parents=True, exist_ok=True)
        line = dump_json(event, indent=None).replace("\n", " ")
        with self._audit_file.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")

    def read_audit_events(self) -> list[AuditEvent]:
        if not self._audit_file.exists():
            return []
        events: list[AuditEvent] = []
        for raw_line in self._audit_file.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if stripped:
                events.append(load_json(stripped, AuditEvent))
        return events
