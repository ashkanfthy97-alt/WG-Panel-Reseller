# WG Portal MCP — Recovery Guide

> Guiding principle: MCP is additive. If anything about MCP misbehaves,
> you can stop the MCP service and the WG Portal panel keeps working
> exactly as before. Never “fix” MCP by editing panel data by hand.

## Scenario 1 — MCP service down, panel fine

```bash
systemctl status wg-portal-mcp
journalctl -u wg-portal-mcp -n 100 --no-pager
```

Common causes: wrong DB path in `.env`, missing/short token (server
refuses to start by design), port already in use. Fix env, then:

```bash
systemctl restart wg-portal-mcp
curl -s http://127.0.0.1:8765/health
```

## Scenario 2 — Clients get 401

- Confirm the token in the client matches `WG_MCP_TOKEN_<CLIENT>` in the
  MCP `.env` (after any rotation, the unit must be restarted).
- Check the audit log for `unauthorized` rows to see which identity fails.
- Rotate only the affected client's token (see `MCP_OPERATIONS.md`).

## Scenario 3 — Tools return upstream_unavailable

- Panel API unreachable: MCP → panel is loopback HTTP. Check panel is up
  (`curl http://127.0.0.1:8000/` health behaviour) and
  `WG_MCP_PANEL_BASE_URL` / `WG_MCP_PANEL_API_KEY` are correct.
- Commerce/reseller DB missing: verify `WG_MCP_COMMERCE_DB` /
  `WG_MCP_RESELLER_DB` point at the real files on the host
  (`find /opt/wg-panel -name 'commerce.sqlite3' -o -name '*reseller*.sqlite3'`).

## Scenario 4 — Suspected token compromise

1. Immediately rotate that client's token + restart the MCP unit.
2. Review `mcp_audit` for the identity since the suspected time.
3. Panel data is read-only via MCP in v1, so business writes cannot have
   occurred through MCP; still, review panel `AdminLog` for completeness.

## Scenario 5 — Full MCP removal (rollback)

```bash
systemctl disable --now wg-portal-mcp
# Remove proxy location for mcp.<domain> when ready.
# Panel/WireGuard/bots: no changes were made to them by MCP v1 — nothing to roll back.
```

## Data safety notes

- MCP opens commerce/reseller DBs **read-only** (`mode=ro`).
- Audit/approval DBs are MCP-owned; losing them loses history, not
  business data. Back them up with the panel instance backup.
- No recovery step in this guide requires touching WireGuard configs,
  peer tables, or production databases destructively.
