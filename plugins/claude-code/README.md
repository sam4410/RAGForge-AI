# RAGForge AI — Claude Code Plugin

Load locally for testing:

```bash
claude --plugin-dir ./plugins/claude-code
```

Includes `/discover`, `/assess-data`, `/recommend-architecture`, `/generate-blueprint`, 4 core RAGForge governance skills, 5 curated Dec 2026 LangChain v1.x skills, `.mcp.json` wiring to `ragforge mcp`, and the unified `ragforge_guard.py` PreToolUse hook (immutability, secrets, LangChain v1.x imports, and live CSEP ExecutionContract scope enforcement).
