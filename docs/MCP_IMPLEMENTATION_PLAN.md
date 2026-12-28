# WG Portal — MCP Implementation Plan

> Based on the Phase-0 audit in `MCP_ARCHITECTURE.md` and
> `MCP_SECURITY_AUDIT.md`. Executed on branch `feat/central-mcp-server`.
> Production is untouched until explicit owner approval.

## Phase 0 — Repository audit ✅ (this branch)

- [x] Repository inspected (panel, commerce, reseller, agent, deploy, tests)
- [x] Existing application documented (`MCP_ARCHITECTURE.md`)
- [x] Database architecture documented (panel SQLAlchemy DB + commerce
      SQLite + reseller SQLite — three separate stores)
- [x] WireGuard integration documented (`wg.py` installer, `app.py` peer
      routes, `agent/node_agent.py` node API)
- [x] Security audit completed (`MCP_SECURITY_AUDIT.md`)
- [x] MCP SDK verified against PyPI: `mcp 2.4.1`; v2 API = `MCPServer`,
      `@server.tool()`, `run(transport="streamable-http")`

## Phase 1 — MCP core (this branch)

- [x] `mcp_server/` package created (no changes to `app.py`)
- [x] Streamable HTTP transport configured
- [x] Per-client token authentication (`WG_MCP_TOKEN_*`, constant-time)
- [x] Permission engine (server-side, per tool, risk classes)
- [x] Append-only audit log (sanitised, SQLite)
- [x] Approval workflow primitives (single-use, expiring, arg-bound)
- [x] Rate limiting middleware
- [x] Health endpoint + structured errors
- [x] Read-only business tools (customers, sales, payments-read, peers,
      resellers, servers, analytics) over real stores/APIs
- [x] Automated tests: unit (auth/permissions/audit/approval/sanitiser),
      integration (tool calls against synthetic DBs), security
      (unauthenticated, cross-identity, replay, leakage)

## Phase 2 — Gated writes (requires staging + owner approval)

- [ ] `approve_payment` / `reject_payment` execution via
      `CommerceService.admin_action('review_payment', …)` behind approval
- [ ] `create_peer` / `disable_peer` / `enable_peer` execution via panel
      API behind approval, with post-write verification reads
- [ ] `create_reseller` / `update_reseller` behind approval
- [ ] Human approval surface (admin UI or signed CLI) on the VPS

## Phase 3 — Client connection (requires deployed staging)

- [ ] Deploy MCP unit on staging VPS (loopback + TLS proxy `mcp.<domain>`)
- [ ] Connect Manus as custom MCP by URL with its own token; verify
      `tools/list` + a read-only call
- [ ] Connect ChatGPT (Business/Enterprise custom MCP) with its own token;
      verify independently (plan-dependent feature)
- [ ] Verify agent isolation: Manus token cannot use ChatGPT-only scopes
      and vice versa; revocation test

## Phase 4 — Production (owner approval required)

- [ ] Production env (separate tokens), systemd unit, backup of audit DB
- [ ] Monitoring/health checks, log rotation
- [ ] Enable gated writes only after Phase 2 evidence

## Blockers / decisions needed from owner

1. **Domain for MCP:** `mcp.<your-domain>` — needed for ChatGPT/Manus
   remote connection and TLS. (Docs use the placeholder until provided.)
2. **ChatGPT plan:** custom remote MCP needs a supporting plan
   (Business/Enterprise/Edu per OpenAI docs) — verify before Phase 3.
3. **Approval UX:** who approves HIGH-risk ops and from where (panel admin
   page vs CLI)? v1 ships the primitives; the surface is a Phase-2 choice.
4. **OAuth upgrade:** v1 uses per-client bearer tokens; OAuth AS can be
   added later without changing tools (SDK `token_verifier`).

## Acceptance mapping

| Criterion | Status |
|---|---|
| Functional MCP server | ✅ this branch, tested locally |
| Supported remote transport | ✅ Streamable HTTP (SDK v2) |
| ChatGPT connects | ⏳ Phase 3 (needs deployed HTTPS endpoint + plan) |
| Manus connects | ⏳ Phase 3 (needs deployed HTTPS endpoint) |
| Same endpoint, independent identities | ✅ by design + tests |
| Server-side permissions | ✅ tested |
| Tools use real WG Portal data | ✅ commerce/reseller stores + panel API |
| Sensitive ops need approval | ✅ primitives; execution tools gated off in v1 |
| Audit logging | ✅ tested |
| Automated tests pass | ✅ run before merge (see PR notes) |
| Existing functionality intact | ✅ no panel code modified |
| Deployment/recovery docs | ✅ `MCP_DEPLOYMENT.md`, `MCP_OPERATIONS.md` |
| No secrets exposed | ✅ env-only, sanitised outputs/logs |
