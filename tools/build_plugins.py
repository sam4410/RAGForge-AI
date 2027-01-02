"""Build and validate Claude Code & Antigravity plugin bundles from `plugins/shared/` (ADR-002, RF-010C/RF-013)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED_DIR = ROOT / "plugins" / "shared"
CLAUDE_DIR = ROOT / "plugins" / "claude-code"
ANTIGRAVITY_DIR = ROOT / "plugins" / "antigravity"
PLUGIN_VERSION = "0.2.0"


def _clean_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def _strip_frontmatter(markdown: str) -> tuple[dict[str, str], str]:
    lines = markdown.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, markdown
    meta: dict[str, str] = {}
    end_idx = 0
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
        if ":" in lines[idx]:
            k, v = lines[idx].split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def _mcp_server_config() -> dict[str, object]:
    return {
        "mcpServers": {
            "ragforge-ai": {
                "command": "ragforge",
                "args": ["mcp", "--workspace", "."],
            }
        }
    }


def build_claude_code_plugin() -> Path:
    """Compile `plugins/claude-code/` conforming to Claude Code 2.1.x plugin manifest schema."""
    _clean_dir(CLAUDE_DIR)

    # 1. Manifest (.claude-plugin/plugin.json)
    manifest_dir = CLAUDE_DIR / ".claude-plugin"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "name": "ragforge-ai",
        "version": PLUGIN_VERSION,
        "description": (
            "RAGForge AI — Problem-first enterprise RAG architecture intelligence, deterministic "
            "decision engine, sanitized blueprint export, CSEP execution MCP server, and verified LangChain v1.x skills."
        ),
        "author": {"name": "Manoj Sharma"},
        "keywords": [
            "ragforge-ai",
            "enterprise-rag",
            "solution-architecture",
            "langchain-v1",
            "langgraph",
            "governance",
            "mcp",
            "csep",
        ],
        "skills": ["./skills", "./skills/langchain"],
        "commands": "./commands",
        "hooks": "./hooks/hooks.json",
        "mcpServers": "./.mcp.json",
    }
    (manifest_dir / "plugin.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (CLAUDE_DIR / ".mcp.json").write_text(
        json.dumps(_mcp_server_config(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 2. Commands & Skills from shared source of truth
    _copy_tree(SHARED_DIR / "commands", CLAUDE_DIR / "commands")
    _copy_tree(SHARED_DIR / "skills", CLAUDE_DIR / "skills")

    # 3. Deterministic PreToolUse hook (immutability + secrets + LangChain v1.x + active CSEP scope)
    hooks_dir = CLAUDE_DIR / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SHARED_DIR / "hooks" / "ragforge_guard.py", hooks_dir / "ragforge_guard.py")
    hooks_json = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Write|Edit|MultiEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python",
                            "args": [
                                "${CLAUDE_PLUGIN_ROOT}/hooks/ragforge_guard.py",
                                "--host",
                                "claude-code",
                            ],
                            "timeout": 10,
                        }
                    ],
                }
            ]
        }
    }
    (hooks_dir / "hooks.json").write_text(
        json.dumps(hooks_json, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 4. Plugin README
    (CLAUDE_DIR / "README.md").write_text(
        "# RAGForge AI — Claude Code Plugin\n\n"
        "Load locally for testing:\n\n"
        "```bash\n"
        "claude --plugin-dir ./plugins/claude-code\n"
        "```\n\n"
        "Includes `/discover`, `/assess-data`, `/recommend-architecture`, `/generate-blueprint`, "
        "4 core RAGForge governance skills, 5 curated Dec 2026 LangChain v1.x skills, `.mcp.json` "
        "wiring to `ragforge mcp`, and the unified `ragforge_guard.py` PreToolUse hook (immutability, "
        "secrets, LangChain v1.x imports, and live CSEP ExecutionContract scope enforcement).\n",
        encoding="utf-8",
        newline="\n",
    )
    return CLAUDE_DIR


def build_antigravity_plugin() -> Path:
    """Compile `plugins/antigravity/` conforming to Antigravity plugin schema."""
    _clean_dir(ANTIGRAVITY_DIR)

    # 1. Manifest (.antigravity-plugin/plugin.json)
    manifest_dir = ANTIGRAVITY_DIR / ".antigravity-plugin"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "$schema": "https://antigravity.google/schemas/v1/plugin.json",
        "name": "ragforge-ai",
        "displayName": "RAGForge AI — Enterprise RAG Architecture & CSEP Execution",
        "version": PLUGIN_VERSION,
        "description": (
            "Problem-first, deterministic enterprise RAG architecture intelligence, governance gates, "
            "sanitized blueprint export, embedded SpecForge CSEP MCP execution, and verified Dec 2026 LangChain v1.x skills."
        ),
        "author": {"name": "Manoj Sharma"},
        "license": "MIT",
        "keywords": [
            "ragforge-ai",
            "enterprise-rag",
            "solution-architecture",
            "langchain-v1",
            "langgraph",
            "langsmith",
            "mcp",
            "csep",
        ],
        "skills": ["./skills", "./skills/langchain"],
        "mcpServers": "./mcp_config.json",
        "suggestedPrompts": [
            "Run RAGForge adaptive discovery on my project with ragforge-cmd-discover",
            "Assess data sources, modalities, and Day-1 spikes with ragforge-cmd-assess-data",
            "Run deterministic RAG architecture recommendation with ragforge-cmd-recommend-architecture",
            "Export a sanitized SolutionBlueprint and SpecForge handoff bundle with ragforge-cmd-generate-blueprint",
        ],
    }
    (manifest_dir / "plugin.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (ANTIGRAVITY_DIR / "mcp_config.json").write_text(
        json.dumps(_mcp_server_config(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 2. Skills (Tier 1 + Tier 2) + Antigravity command-wrapper skills from shared commands
    _copy_tree(SHARED_DIR / "skills", ANTIGRAVITY_DIR / "skills")
    for cmd_file in sorted((SHARED_DIR / "commands").glob("*.md")):
        meta, body = _strip_frontmatter(cmd_file.read_text(encoding="utf-8"))
        skill_name = f"ragforge-cmd-{cmd_file.stem}"
        desc = meta.get("description", f"Run the RAGForge /{cmd_file.stem} workflow.")
        skill_dir = ANTIGRAVITY_DIR / "skills" / skill_name
        skill_dir.mkdir(parents=True, exist_ok=True)
        skill_md = f"---\nname: {skill_name}\ndescription: >-\n  {desc}\n---\n\n{body}\n"
        (skill_dir / "SKILL.md").write_text(skill_md, encoding="utf-8", newline="\n")

    # 3. Deterministic PreToolUse hook
    scripts_dir = ANTIGRAVITY_DIR / "hooks" / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SHARED_DIR / "hooks" / "ragforge_guard.py", scripts_dir / "ragforge_guard.py")
    hooks_json = {
        "ragforge-governance-guard": {
            "PreToolUse": [
                {
                    "matcher": "write_file|edit_file|write_to_file|replace_file_content|multi_replace_file_content",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python ./hooks/scripts/ragforge_guard.py --host antigravity",
                            "timeout": 10,
                        }
                    ],
                }
            ]
        }
    }
    (ANTIGRAVITY_DIR / "hooks.json").write_text(
        json.dumps(hooks_json, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    # 4. Plugin README
    (ANTIGRAVITY_DIR / "README.md").write_text(
        "# RAGForge AI — Antigravity Plugin\n\n"
        "Install into your Antigravity plugins directory (`~/.gemini/config/plugins/ragforge-ai`) "
        "or reference directly from a workspace `plugins.json`.\n\n"
        "Includes 4 workflow command skills (`ragforge-cmd-*`), 4 core RAGForge governance skills, "
        "5 curated Dec 2026 LangChain v1.x skills, `mcp_config.json` wiring to `ragforge mcp`, "
        "and the unified `ragforge_guard.py` PreToolUse hook.\n",
        encoding="utf-8",
        newline="\n",
    )
    return ANTIGRAVITY_DIR


def main() -> None:
    cc_path = build_claude_code_plugin()
    ag_path = build_antigravity_plugin()
    cc_files = sum(1 for p in cc_path.rglob("*") if p.is_file())
    ag_files = sum(1 for p in ag_path.rglob("*") if p.is_file())
    print(f"Built Claude Code plugin ({cc_files} files) -> {cc_path}")
    print(f"Built Antigravity plugin ({ag_files} files) -> {ag_path}")


if __name__ == "__main__":
    main()
