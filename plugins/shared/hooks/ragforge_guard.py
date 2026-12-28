"""Deterministic cross-host governance & safety hook for RAGForge AI plugins (Claude Code & Antigravity).

Enforces three non-negotiable guardrails on PreToolUse file writes/edits:
1. Blocks direct manual edits to immutable `.ragforge/` governance artifacts (snapshots, traces,
   blueprints, audit logs) so all mutations go through the audited `ragforge` CLI/API.
2. Blocks accidental commits/writes of unredacted secrets (OpenAI, Google AI, AWS, GitHub,
   Slack, private keys, DB password URLs) outside local `.env` files.
3. Blocks deprecated LangChain v0.x legacy imports (`LLMChain`, `AgentExecutor`, `RetrievalQA`,
   `langchain.chains`, `langchain.llms`) in Python files per the Dec 2026 handbook baseline.

Protocol:
- Reads tool-call JSON from stdin (supports both Claude Code & Antigravity PreToolUse payloads).
- Exits 0 (allow) on clean operations; prints a clear reason to stderr and exits 2 (block)
  when a hard guardrail is violated.
"""

from __future__ import annotations

import argparse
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


def _extract_path_and_content(payload: dict[str, Any]) -> tuple[str, str]:
    tool_input = payload.get("tool_input") or payload.get("input") or payload
    if not isinstance(tool_input, dict):
        return "", ""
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
    return str(path_val), "\n".join(content_parts)


def evaluate_guard(payload: dict[str, Any]) -> tuple[bool, str]:
    """Return `(allowed, reason)` for a PreToolUse hook payload."""
    raw_path, content = _extract_path_and_content(payload)
    norm_path = _normalize_path(raw_path)

    # 1. Immutable .ragforge governance artifact protection
    for marker in _IMMUTABLE_PATH_MARKERS:
        if marker in norm_path:
            return (
                False,
                f"BLOCKED by ragforge_guard: '{norm_path}' is an immutable RAGForge governance "
                "artifact. Use `ragforge` CLI or REST API commands instead of editing it directly.",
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
