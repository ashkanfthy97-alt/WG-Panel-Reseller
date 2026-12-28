# WG Portal MCP — Operations

## Daily checks

- `GET /health` on the MCP endpoint returns `{"status":"ok"}`.
- Panel unchanged: normal panel login, peer creation, bots all behave
  as before (MCP is additive; it never writes to panel tables directly).
- Audit DB growth: `mcp_audit.sqlite3` — rotate/archive monthly
  (append-only; archive by copying the file while the service runs,
  then truncate only with a recorded operator action).

## Reading the audit log

```sql
SELECT identity, tool, decision, result_status, error_code, datetime(ts,'unixepoch')
FROM mcp_audit ORDER BY id DESC LIMIT 50;
```

- `decision=denied` + `permission_denied` → client lacks scope (check env perms).
- `decision=denied` + `unauthorized` → bad/missing token.
- Repeated `upstream_unavailable` → panel down or DB path wrong.

## Token rotation (per client, independent)

1. Generate a new ≥32-char token.
2. Replace only that client's `WG_MCP_TOKEN_*` in the MCP `.env`.
3. Restart `wg-portal-mcp.service`.
4. Update that client's connector settings. The other client is unaffected.

## Approvals (Phase 2+)

- `request_*` tools create pending operations (`op_…`, 10-min TTL).
- A human decides **outside** the AI chat (panel admin action / CLI
  `ApprovalStore.decide(..., human_actor="human:<name>")`).
- `execute_*` consumes the approval once; replay is blocked and audited.
- Expired/rejected/argument-mismatched operations never execute.

## Logs & privacy

- Service logs go to journald (`journalctl -u wg-portal-mcp`).
- Audit rows store sanitised args only — no passwords, tokens, private
  keys, or card numbers (enforced by `audit.sanitise` + security tests).
- Never paste `.env` contents into tickets/chats.

## Backup

Back up together: panel instance dir (existing process) + MCP audit DB.
The MCP server holds no business data of its own besides audit/approvals,
so recovery = redeploy code + restore env + audit DB.
