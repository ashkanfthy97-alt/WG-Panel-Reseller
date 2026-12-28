# WG Portal MCP Server

Central Model Context Protocol (MCP) server for WG Portal. One Streamable
HTTP endpoint serves ChatGPT, Manus, and future AI agents — each with its
own identity, server-side permissions, rate limits, and audit trail.

This package is **additive**: it does not modify the panel (`app.py`),
WireGuard configs, or any production data path. Read tools open the
commerce/reseller SQLite stores read-only and call the existing panel
HTTP API over loopback.

## Quick start (local dev)

```bash
cd <repo>
python3 -m venv /tmp/wg-mcp-venv
/tmp/wg-mcp-venv/bin/pip install -r mcp_server/requirements.txt pytest
WG_MCP_TOKEN_MANUS=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
WG_MCP_TOKEN_CHATGPT=$(python3 -c "import secrets;print(secrets.token_urlsafe(48))") \
/tmp/wg-mcp-venv/bin/python -m mcp_server.server
# -> http://127.0.0.1:8765/mcp  (+ /health)
```

## Tests

```bash
/tmp/wg-mcp-venv/bin/python -m pytest mcp_server/tests -q
```

## Layout

- `server.py` — entrypoint (`MCPServer`, Streamable HTTP)
- `config.py` / `auth.py` / `permissions.py` — env config, per-client tokens, scopes
- `audit.py` / `approval.py` — sanitised audit log, human-approval primitives
- `services/` — commerce, reseller, panel, analytics (read-mostly)
- `tools/` — tool catalog + central `ToolRuntime` gatekeeper
- `tests/` — unit / integration / security

## Docs

See `../docs/MCP_ARCHITECTURE.md`, `MCP_SECURITY_AUDIT.md`,
`MCP_IMPLEMENTATION_PLAN.md`, `MCP_DEPLOYMENT.md`, `MCP_API_REFERENCE.md`,
`MCP_TOOL_PERMISSIONS.md`, `MCP_CHATGPT_SETUP.md`, `MCP_MANUS_SETUP.md`,
`MCP_OPERATIONS.md`, `MCP_RECOVERY.md`.

## Safety rules (non-negotiable)

- No shell execution, no raw SQL, no private keys — ever.
- Payment/peer execution requires a consumed human approval (Phase 2).
- Secrets live only in env files (`0600`), never in Git.
