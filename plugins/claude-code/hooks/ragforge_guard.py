"""Deterministic cross-host governance & CSEP scope guard hook for RAGForge AI (Claude Code & Antigravity).

Enforces four non-negotiable guardrails on PreToolUse file writes/edits:
1. Blocks direct manual edits to immutable `.ragforge/` governance & embedded CSEP state files
   (snapshots, traces, blueprints, audit logs, SQLite state, active contract, execution history).
2. Blocks accidental writes of unredacted secrets (OpenAI, Google AI, AWS, GitHub, private keys,
   DB password URLs) outside local `.env` files.
3. Blocks deprecated LangChain v0.x legacy imports (`LLMChain`, `AgentExecutor`, `RetrievalQA`,
   `langchain.chains`, `langchain.llms`) in production Python files per the Dec 2026 baseline.
4. Enforces active CSEP ExecutionContract scope boundaries when
   `.ragforge/csep/.specforge/execution/current-execution.json` is active — blocking edits to
   `protected_paths`, `forbidden_paths`, and out-of-scope files outside `allowed_create`/`allowed_modify`.

Protocol:
- Reads tool-call JSON from stdin (supports both Claude Code & Antigravity PreToolUse payloads).
- Exits 0 (allow) on clean operations; prints a clear reason to stderr and exits 2 (block)
  when a hard guardrail is violated.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path
from typing import Any

_IMMUTABLE_PATH_MARKERS: tuple[str, ...] = (
    ".ragforge/discovery/snapshots/",
    ".ragforge/decisions/traces/",
    ".ragforge/blueprints/",
    ".ragforge/history/audit.jsonl",
    ".ragforge/csep/.specforge/state/",
    ".ragforge/csep/.specforge/execution/current-execution.json",
    ".ragforge/csep/.specforge/execution/execution-history.jsonl",
    ".ragforge/csep/.specforge/requirements/original-prd.md",
)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("google_ai_key", re.compile(r"\b(?:AIza[0-9A-Za-z_-]{20,}|AQ\.[A-Za-z0-9_-]{20,})\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("db_url_password", re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^:\s/@]+:[^@\s/]+@")),
)

_LEGACY_LANGCHAIN_V0_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("legacy_langchain_chains", re.compile(r"(?m)^\s*(?:from|import)\s+langchain\.chains\b")),
    ("legacy_langchain_llms", re.compile(r"(?m)^\s*(?:from|import)\s+langchain\.llms\b")),
    ("legacy_agent_executor", re.compile(r"\bAgentExecutor\b")),
    ("legacy_retrieval_qa", re.compile(r"\b(?:RetrievalQA|ConversationalRetrievalChain)\b")),
)


def _normalize_path(raw_path: str) -> str:
    return raw_path.replace("\\", "/")


def _matches_any_glob(rel_path: str, patterns: list[str]) -> bool:
    norm = _normalize_path(rel_path).removeprefix("./")
    for pat in patterns:
        p = _normalize_path(pat).removeprefix("./")
        if norm == p or fnmatch.fnmatch(norm, p):
            return True
        if p.endswith("/**") and norm.startswith(p[:-2]):
            return True
        if p.startswith("**/") and fnmatch.fnmatch(norm, p[3:]):
            return True
    return False


def _extract_path_content_cwd(payload: dict[str, Any]) -> tuple[str, str, str | None]:
    tool_input = payload.get("tool_input") or payload.get("input") or payload
    if isinstance(payload.get("toolCall"), dict):
        tc_args = payload["toolCall"].get("args")
        if isinstance(tc_args, dict):
            tool_input = tc_args
    if not isinstance(tool_input, dict):
        return "", "", None
    path_val = (
        tool_input.get("file_path")
        or tool_input.get("Path")
        or tool_input.get("TargetFile")
        or tool_input.get("path")
        or ""
    )
    content_parts: list[str] = []
    for key in ("content", "Content", "CodeContent", "Replacement", "ReplacementContent", "new_string"):
        val = tool_input.get(key)
        if isinstance(val, str):
            content_parts.append(val)
    cwd_val = payload.get("cwd") or tool_input.get("cwd")
    return str(path_val), "\n".join(content_parts), str(cwd_val) if cwd_val else None


def _find_active_csep_contract(raw_path: str, cwd: str | None) -> tuple[Path, dict[str, Any]] | None:
    search_roots: list[Path] = []
    if raw_path:
        target = Path(raw_path)
        if target.is_absolute():
            search_roots.append(target.parent)
    if cwd:
        search_roots.append(Path(cwd))
    search_roots.append(Path.cwd())

    visited: set[Path] = set()
    for start in search_roots:
        try:
            resolved = start.resolve()
        except OSError:
            continue
        for base in (resolved, *resolved.parents):
            if base in visited:
                continue
            visited.add(base)
            cand = base / ".ragforge" / "csep" / ".specforge" / "execution" / "current-execution.json"
            if cand.is_file():
                try:
                    data = json.loads(cand.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    return None
                if isinstance(data, dict) and isinstance(data.get("scope"), dict):
                    return base, data
    return None


def _relative_to_workspace(raw_path: str, workspace_root: Path, cwd: str | None) -> str:
    target = Path(raw_path)
    if not target.is_absolute():
        base = Path(cwd).resolve() if cwd else workspace_root
        target = (base / target).resolve()
    else:
        target = target.resolve()
    try:
        return target.relative_to(workspace_root.resolve()).as_posix()
    except ValueError:
        return _normalize_path(raw_path).removeprefix("./")


def evaluate_guard(payload: dict[str, Any]) -> tuple[bool, str]:
    """Return `(allowed, reason)` for a PreToolUse hook payload."""
    raw_path, content, cwd = _extract_path_content_cwd(payload)
    norm_path = _normalize_path(raw_path)

    # 1. Immutable .ragforge governance & embedded CSEP state protection
    for marker in _IMMUTABLE_PATH_MARKERS:
        if marker in norm_path:
            return (
                False,
                f"BLOCKED by ragforge_guard: '{norm_path}' is an immutable RAGForge governance "
                "or CSEP state artifact. Use `ragforge` CLI, MCP tools, or REST API instead.",
            )

    # 2. Secret-leakage prevention (skip explicit local .env files and test fixtures testing redaction)
    basename = Path(norm_path).name if norm_path else ""
    is_env_file = basename == ".env" or basename.startswith(".env.")
    is_test_file = "/tests/" in norm_path or norm_path.startswith("tests/") or basename.startswith("test_")
    if content and not is_env_file and not is_test_file:
        for label, pattern in _SECRET_PATTERNS:
            if pattern.search(content):
                return (
                    False,
                    f"BLOCKED by ragforge_guard: detected unredacted secret pattern '{label}' "
                    f"in write to '{norm_path or '<buffer>'}'. Store credentials in .env only.",
                )

    # 3. Legacy LangChain v0.x import guard on production Python files
    if content and norm_path.endswith(".py") and not is_test_file and not norm_path.endswith("ragforge_guard.py"):
        for label, pattern in _LEGACY_LANGCHAIN_V0_PATTERNS:
            if pattern.search(content):
                return (
                    False,
                    f"BLOCKED by ragforge_guard: deprecated LangChain v0.x symbol ({label}) "
                    f"detected in '{norm_path}'. Use verified LangChain v1.x / LangGraph v1.x APIs "
                    "(Runnable LCEL, langchain.agents.create_agent, StateGraph).",
                )

    # 4. Active CSEP ExecutionContract scope & protected-path enforcement (RF-013)
    if raw_path:
        found = _find_active_csep_contract(raw_path, cwd)
        if found is not None:
            workspace_root, contract = found
            rel_path = _relative_to_workspace(raw_path, workspace_root, cwd)
            scope = contract.get("scope", {})
            mod_policy = contract.get("modification_policy", {})
            exec_id = str(contract.get("execution_id", "active"))
            spec_id = str(contract.get("spec_id", "unknown"))

            protected = list(scope.get("protected_paths") or [])
            whitelisted = list(mod_policy.get("allow_protected_paths") or [])
            if _matches_any_glob(rel_path, protected) and not _matches_any_glob(rel_path, whitelisted):
                return (
                    False,
                    f"BLOCKED by ragforge_guard (CSEP {exec_id}/{spec_id}): '{rel_path}' is a protected "
                    "path under the active ExecutionContract.",
                )

            forbidden = list(scope.get("forbidden_paths") or [])
            if _matches_any_glob(rel_path, forbidden):
                return (
                    False,
                    f"BLOCKED by ragforge_guard (CSEP {exec_id}/{spec_id}): '{rel_path}' is in "
                    "forbidden_paths for the active ExecutionContract.",
                )

            allowed_all = list(scope.get("allowed_create") or []) + list(scope.get("allowed_modify") or [])
            allow_unrelated = bool(mod_policy.get("allow_unrelated_modules", False))
            if not allow_unrelated and allowed_all and not _matches_any_glob(rel_path, allowed_all):
                return (
                    False,
                    f"BLOCKED by ragforge_guard (CSEP {exec_id}/{spec_id}): '{rel_path}' is outside "
                    f"the active contract scope. Allowed paths: {', '.join(allowed_all)}.",
                )

    return True, "ok"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RAGForge AI deterministic PreToolUse guard hook.")
    parser.add_argument("--host", choices=["claude-code", "antigravity"], default="claude-code")
    parser.parse_args(argv)

    raw_stdin = sys.stdin.read().strip()
    if not raw_stdin:
        return 0
    try:
        payload = json.loads(raw_stdin)
    except json.JSONDecodeError:
        return 0
    if not isinstance(payload, dict):
        return 0

    allowed, reason = evaluate_guard(payload)
    if not allowed:
        sys.stderr.write(reason + "\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
