"""Contract & subprocess execution tests for RF-010C (Milestone M4): Claude Code & Antigravity plugins."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CLAUDE_PLUGIN = REPO_ROOT / "plugins" / "claude-code"
ANTIGRAVITY_PLUGIN = REPO_ROOT / "plugins" / "antigravity"
SHARED_HOOK = REPO_ROOT / "plugins" / "shared" / "hooks" / "ragforge_guard.py"

EXPECTED_COMMANDS = [
    "discover.md",
    "assess-data.md",
    "recommend-architecture.md",
    "generate-blueprint.md",
]
EXPECTED_TIER1_SKILLS = [
    "ragforge-discover",
    "ragforge-decision",
    "ragforge-blueprint",
    "ragforge-security-guardrails",
]
EXPECTED_TIER2_LANGCHAIN_SKILLS = [
    "langchain-v1-core-and-models",
    "langchain-rag-ingestion-and-retrieval",
    "langgraph-stateful-rag",
    "langchain-agents-tools-and-mcp",
    "langsmith-observability-and-evals",
]


def _parse_frontmatter(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} missing YAML frontmatter"
    parts = text.split("---\n", 2)
    assert len(parts) >= 3, f"{path} malformed YAML frontmatter"
    parsed = yaml.safe_load(parts[1])
    assert isinstance(parsed, dict)
    return parsed


def test_claude_code_plugin_manifest_commands_skills_and_hooks() -> None:
    manifest_path = CLAUDE_PLUGIN / ".claude-plugin" / "plugin.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["name"] == "ragforge-ai"
    assert manifest["commands"] == "./commands"
    assert manifest["hooks"] == "./hooks/hooks.json"
    assert "./skills" in manifest["skills"]
    assert "./skills/langchain" in manifest["skills"]

    for cmd in EXPECTED_COMMANDS:
        cmd_path = CLAUDE_PLUGIN / "commands" / cmd
        assert cmd_path.exists(), f"Missing Claude Code command: {cmd}"
        fm = _parse_frontmatter(cmd_path)
        assert "description" in fm

    for skill in EXPECTED_TIER1_SKILLS:
        s_path = CLAUDE_PLUGIN / "skills" / skill / "SKILL.md"
        assert s_path.exists(), f"Missing Tier 1 skill: {skill}"
        fm = _parse_frontmatter(s_path)
        assert fm["name"] == skill
        assert bool(fm["description"])

    for skill in EXPECTED_TIER2_LANGCHAIN_SKILLS:
        s_path = CLAUDE_PLUGIN / "skills" / "langchain" / skill / "SKILL.md"
        assert s_path.exists(), f"Missing Tier 2 LangChain skill: {skill}"
        fm = _parse_frontmatter(s_path)
        assert fm["name"] == skill
        assert bool(fm["description"])

    hooks_cfg = json.loads((CLAUDE_PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    assert "PreToolUse" in hooks_cfg["hooks"]
    assert (CLAUDE_PLUGIN / "hooks" / "ragforge_guard.py").exists()


def test_antigravity_plugin_manifest_skills_and_hooks() -> None:
    manifest_path = ANTIGRAVITY_PLUGIN / ".antigravity-plugin" / "plugin.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["name"] == "ragforge-ai"
    assert manifest["$schema"] == "https://antigravity.google/schemas/v1/plugin.json"
    assert "./skills" in manifest["skills"]
    assert "./skills/langchain" in manifest["skills"]
    assert len(manifest["suggestedPrompts"]) >= 4

    # Tier 1 + 4 workflow command wrapper skills + 5 Tier 2 LangChain skills
    for skill in [
        *EXPECTED_TIER1_SKILLS,
        "ragforge-cmd-discover",
        "ragforge-cmd-assess-data",
        "ragforge-cmd-recommend-architecture",
        "ragforge-cmd-generate-blueprint",
    ]:
        s_path = ANTIGRAVITY_PLUGIN / "skills" / skill / "SKILL.md"
        assert s_path.exists(), f"Missing Antigravity skill: {skill}"
        fm = _parse_frontmatter(s_path)
        assert fm["name"] == skill
        assert bool(fm["description"])

    for skill in EXPECTED_TIER2_LANGCHAIN_SKILLS:
        s_path = ANTIGRAVITY_PLUGIN / "skills" / "langchain" / skill / "SKILL.md"
        assert s_path.exists(), f"Missing Antigravity LangChain skill: {skill}"
        fm = _parse_frontmatter(s_path)
        assert fm["name"] == skill

    hooks_cfg = json.loads((ANTIGRAVITY_PLUGIN / "hooks.json").read_text(encoding="utf-8"))
    assert "ragforge-governance-guard" in hooks_cfg
    assert (ANTIGRAVITY_PLUGIN / "hooks" / "scripts" / "ragforge_guard.py").exists()


def _run_hook(hook_script: Path, host: str, payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(hook_script), "--host", host],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.mark.parametrize(
    ("hook_script", "host"),
    [
        (CLAUDE_PLUGIN / "hooks" / "ragforge_guard.py", "claude-code"),
        (ANTIGRAVITY_PLUGIN / "hooks" / "scripts" / "ragforge_guard.py", "antigravity"),
        (SHARED_HOOK, "claude-code"),
    ],
)
def test_deterministic_guard_hook_enforces_immutability_secrets_and_v1_imports(
    hook_script: Path, host: str
) -> None:
    # 1. Clean modern LangChain v1.x write is allowed (exit 0)
    ok_res = _run_hook(
        hook_script,
        host,
        {
            "tool_input": {
                "file_path": "src/app/rag_chain.py",
                "content": "from langchain_core.prompts import ChatPromptTemplate\n",
            }
        },
    )
    assert ok_res.returncode == 0

    # 2. Direct edit to immutable .ragforge snapshot is BLOCKED (exit 2)
    imm_res = _run_hook(
        hook_script,
        host,
        {
            "tool_input": {
                "file_path": "workspace/.ragforge/discovery/snapshots/v1.yaml",
                "content": "state: approved\n",
            }
        },
    )
    assert imm_res.returncode == 2
    assert "immutable" in imm_res.stderr.lower()

    # 3. Unredacted API key write to source file is BLOCKED (exit 2), while .env is allowed
    sec_res = _run_hook(
        hook_script,
        host,
        {
            "tool_input": {
                "Path": "src/app/settings.py",
                "Content": 'OPENAI_API_KEY = "sk-proj-abcdefghijklmnopqrstuvwxyz123456"\n',
            }
        },
    )
    assert sec_res.returncode == 2
    assert "secret" in sec_res.stderr.lower()

    env_res = _run_hook(
        hook_script,
        host,
        {
            "tool_input": {
                "Path": ".env",
                "Content": 'RAGFORGE_OPENAI_API_KEY="sk-proj-abcdefghijklmnopqrstuvwxyz123456"\n',
            }
        },
    )
    assert env_res.returncode == 0

    # 4. Deprecated LangChain v0.x import in production Python is BLOCKED (exit 2)
    v0_res = _run_hook(
        hook_script,
        host,
        {
            "tool_input": {
                "file_path": "src/app/retriever.py",
                "content": "from langchain.chains import RetrievalQA\n",
            }
        },
    )
    assert v0_res.returncode == 2
    assert "LangChain v0.x" in v0_res.stderr
