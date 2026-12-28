---
name: langchain-agents-tools-and-mcp
description: >-
  Modern LangChain v1.x agents (create_agent + v1 Middleware), Pydantic v2 @tool contracts,
  Multi-Agent Supervisor/Swarm/Send topologies, and native Model Context Protocol (MCP)
  integration via langchain.mcp.MCPAdapter & FastMCP with enterprise trust boundaries.
---

# LangChain v1.x Agents, Tools, Multi-Agent & MCP Integration

## 1. Modern Agent API (`langchain>=1.5.3`)
- Use `from langchain.agents import create_agent` (built natively on LangGraph) — NEVER legacy `AgentExecutor` or `initialize_agent`.
- Apply first-class **LangChain v1 Middleware** rather than ad-hoc wrapper hacks:
  - `PIIMiddleware` — redact sensitive fields before external LLM calls
  - `ModelRetryMiddleware` — bounded exponential backoff on transient 429/5xx errors
  - `SummarizationMiddleware` — keep long-running conversational thread context bounded
  - `HumanInTheLoopMiddleware` — pause for explicit human approval on sensitive tool calls
  - Custom `@before_model`, `@after_model`, and `@wrap_tool_call` hooks for structured audit logging

## 2. Production Tool Engineering
- Define tools with `@tool(response_format="content_and_artifact")` and strict Pydantic v2 `args_schema` so raw retrieved documents stay in `artifact` (available for citation/audit) while concise summaries go to model `content`.
- Enforce least privilege on every database/API tool: read-only SQL roles, query timeouts, row caps, and AST allow-lists.
- Write crystal-clear tool docstrings stating *when to use* and *when NOT to use* each retriever tool.

## 3. Multi-Agent Topologies (Only When Single Agent Hits Context/Role Limits)
- **Supervisor Pattern:** Central router delegates to bounded specialist sub-agents (e.g., Policy Retriever, SQL Analyst, Compliance Critic) via `Command`.
- **Parallel Map-Reduce (`Send`):** Fan out independent document/repository analyses in parallel with isolated private states to prevent context pollution, then synthesize.
- Always enforce explicit `max_steps` and token budgets to prevent multi-agent runaway spend.

## 4. Model Context Protocol (MCP) Integration
- Prefer native **`langchain.mcp.MCPAdapter`** over transitional standalone `langchain-mcp-adapters`.
- Treat all external MCP server tool descriptions and outputs as **untrusted input** (guard against tool poisoning & indirect prompt injection).
- Enforce OAuth 2.1 / scoped Bearer tokens / mTLS on remote MCP servers; never pass ambient admin credentials.
