# Connecting ChatGPT to the WG Portal MCP Server

> Status: server code is ready and tested locally. ChatGPT connection can
> only be completed after the MCP endpoint is deployed on HTTPS
> (`https://mcp.<domain>/mcp`, see `MCP_DEPLOYMENT.md`). Do not claim the
> connection works before that deployment exists.

## What ChatGPT needs (verified against current OpenAI docs)

- A **remote** MCP server over **Streamable HTTP** at a public HTTPS URL.
- Custom MCP connectors are available on supporting ChatGPT plans
  (Business / Enterprise / Edu on web; availability varies by plan —
  verify yours in Settings → Connectors before Phase 3).
- Authentication: present your **ChatGPT-only** bearer token
  (`WG_MCP_TOKEN_CHATGPT`). Never reuse the Manus token or the panel API key.

## Steps (after deployment)

1. Confirm `https://mcp.<domain>/health` returns `{"status":"ok",...}`.
2. In ChatGPT (web): **Settings → Connectors** (or Developer mode, per
   your plan's UI) → **Create / Add custom MCP**.
3. Server name: `WG Portal`. URL: `https://mcp.<domain>/mcp`.
4. Authentication: **Bearer token** → paste the ChatGPT token from the
   server `.env` (`WG_MCP_TOKEN_CHATGPT`). Store it only in ChatGPT's
   connector settings — never in Git or chat messages.
5. Save, then ask ChatGPT to list tools. You should see
   `get_business_dashboard`, `get_pending_payments`, `get_peers`, etc.
6. Smoke test (read-only):
   - “Show today’s business dashboard.”
   - “How many payments are pending review?”
   Both must return measured numbers and appear in the MCP audit log
   with identity `chatgpt`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Connector not offered | Plan doesn't include custom MCP | Use a supporting plan/workspace |
| 401 on connect | Wrong/rotated token | Re-copy `WG_MCP_TOKEN_CHATGPT`; restart MCP unit after env change |
| Tools list empty | Proxy buffering/timeout | Apply the nginx settings in `MCP_DEPLOYMENT.md` |
| Works in Manus, not ChatGPT | ChatGPT token/permissions | Check `WG_MCP_PERMS_CHATGPT` scopes; audit log shows denials |

## Revocation

Remove/rotate `WG_MCP_TOKEN_CHATGPT` in the server `.env` and restart
`wg-portal-mcp.service`. Manus access is unaffected.
