# Connecting Manus to the WG Portal MCP Server

> Status: server code is ready and tested locally. Manus connection can
> only be completed after the MCP endpoint is deployed on HTTPS
> (`https://mcp.<domain>/mcp`, see `MCP_DEPLOYMENT.md`).

## What Manus needs (verified against Manus docs)

- **Settings → Integrations → Custom MCP Servers → Add Server**
  (or Connectors → Create → Add MCP by URL, depending on UI version).
- Remote server URL speaking **Streamable HTTP**.
- Your **Manus-only** bearer token (`WG_MCP_TOKEN_MANUS`) — independent
  from ChatGPT's token by design.

## Steps (after deployment)

1. Confirm `https://mcp.<domain>/health` returns `{"status":"ok",...}`.
2. In Manus: **Settings → Integrations → Custom MCP Servers → Add Server**.
3. Name: `WG Portal`. URL: `https://mcp.<domain>/mcp`.
4. Authentication/header: `Authorization: Bearer <WG_MCP_TOKEN_MANUS>`
   (use Manus's bearer/API-key field for the custom MCP if shown).
5. Save and enable the connector for a test task.
6. Smoke test (read-only):
   - “Call get_business_dashboard and summarize revenue + pending payments.”
   - “Call get_pending_payments.”
   Results must match the panel, and the MCP audit log must show
   identity `manus`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Cannot add by URL | Endpoint not public HTTPS / wrong path | Must end with `/mcp`; check proxy |
| 401 unauthorized | Manus token missing/wrong | Re-paste `WG_MCP_TOKEN_MANUS` |
| Tool call denied | Manus scope too narrow | Check `WG_MCP_PERMS_MANUS` in server env |
| Timeout | Proxy buffering | Apply `MCP_DEPLOYMENT.md` proxy settings |

## Revocation

Rotate/remove `WG_MCP_TOKEN_MANUS` in the server `.env` and restart
`wg-portal-mcp.service`. ChatGPT access is unaffected.
