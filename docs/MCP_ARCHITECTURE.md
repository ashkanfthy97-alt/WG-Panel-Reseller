# WG Portal — Central MCP Architecture

> Written from a full Phase-0 audit of this repository
> (`ashkanfthy97-alt/WG-Panel-Reseller`, branch `feat/central-mcp-server`).
> Nothing in this document is assumed — every statement below was verified
> against the actual code. Production was not touched during the audit.

## 1. What the repository actually is

| Fact | Verified value |
|---|---|
| Base | Fork of `Azumi67/WG_Panel`, pinned revision `f0f41068e1fd453d17acad23b9b90bc2a284bf59`, version `2.1.19` (see `SOURCE_PROVENANCE.md`, `UPSTREAM_REVISION`) |
| Web framework | Flask 3.1.3 + Flask-SQLAlchemy 3.1.1 + Flask-Login 0.6.3 + Flask-WTF 1.3.0, served by Gunicorn 26.2.0 (`requirements.txt`, `Dockerfile`) |
| Main panel DB | SQLAlchemy — SQLite by default (`DATABASE_URL=sqlite:///instance/wg_panel.db`), MySQL/Postgres possible via drivers already pinned (`PyMySQL`, SQLAlchemy 2.1.4) |
| Python | 3.12 (Docker image `python:3.12-slim-bookworm`) |
| `app.py` | One 927 KB monolith, ~60 `@app.route` endpoints, owns panel bootstrap at import time |
| `wg.py` | Interactive terminal installer/menu (setup, WireGuard bootstrap, updates) — **not** an importable service library |
| WireGuard ops | Peer/interface logic lives inside `app.py`; remote nodes are driven by `agent/node_agent.py` (Flask, `API_KEY`-protected, port 9898) |

### Fork-specific layers (the WG Portal product)

1. **Telegram commerce** — `portal_commerce.py`, `portal_commerce_service.py`
   (`CommerceService`), `portal_commerce_store.py` (`Store`), `portal_public_bot.py`.
   Independent SQLite database (`commerce.sqlite3` under a private dir, mode
   `0600`) with its own schema: `customers`, `products`, `quotes`, `orders`,
   `payments`, `wallet_ledger` (immutable — UPDATE/DELETE triggers abort),
   `subscriptions`, `provisioning_jobs`, `discounts`, `support_tickets`,
   `commerce_audit`, `commerce_receipts` (idempotency). Money is integer Toman.
   Payment review is already human (`_review_payment`: approved / rejected /
   more_info, reviewer + reason recorded).
2. **Native reseller tab** — `portal_reseller_native.py` registers a reseller
   workspace directly into the Flask app, backed by
   `deploy/linux/reseller_store.py` (`ResellerStore`, separate SQLite, schema
   `user_version=7`): `resellers` (parent/child hierarchy, `creation_fee_toman`
   defaulting to the 5,000,000 Toman product fee), `reseller_peers`,
   `reseller_operations`, `reseller_audit`, renewals, interface jobs, and
   encrypted TOTP 2FA (`portal_reseller_security.py`).
3. **Provisioning guards** — `portal_provisioning.py`, `portal_peer_guard.py`
   (port/network pools, ownership checks).

### Authentication today (verified)

- Panel admins: `AdminAccount` password hash (passlib pbkdf2/bcrypt) +
  optional TOTP (`Admin2FA` / `totp_secret`), Flask-Login sessions.
- API access: a **single shared** `API_KEY` (`auth.py: require_api_key*`,
  constant-time `hmac.compare_digest`, Bearer or `X-API-KEY`).
  `portal_security.py` requires the key for mutating `/api/*` calls or falls
  back to CSRF.
- Node agent: its own `API_KEY` per node (`models.Node.api_key`).
- Secrets are env-based and enforced: `FLASK_SECRET_KEY` must be ≥32 chars
  (`portal_security.require_secret`), plus `FERNET_KEY`, `SETUP_TOKEN`.

## 2. Why the MCP server is a separate process

`app.py` executes heavy bootstrap at import time and is the production panel.
Importing it from an MCP process would (a) risk destabilising the panel,
(b) couple AI traffic to panel workers, and (c) make independent scaling /
revocation impossible. Therefore:

```
ChatGPT ─┐
Manus   ─┤  HTTPS / Streamable HTTP  (one endpoint, two identities)
Future  ─┘            │
                      v
        ┌─────────────────────────────┐
        │  mcp_server/ (this repo)    │  independent process/container
        │  auth · permissions · audit │
        │  approvals · rate limiting  │
        └──────────────┬──────────────┘
                       │  service layer (no business logic duplicated)
        ┌──────────────┴──────────────┐
        v              v              v
  CommerceService  ResellerStore   Panel HTTP API (API_KEY, loopback)
  (direct, RO+)    (direct, RO+)   peers / nodes / stats — read-mostly
```

- **Read tools** for commerce/resellers call the existing stores/services
  directly (read-only SQLite connections). No logic is re-implemented.
- **Panel data** (peers, nodes, stats) is read through the existing HTTP API
  with the panel `API_KEY` over loopback — the same contract the Telegram
  bots already use (`PANEL_BASE_URL`). This avoids importing `app.py`.
- **Write tools** are deliberately few in v1 and gated (see §4).

## 3. MCP server design

- **SDK:** official `mcp` Python SDK **2.4.1** (verified on PyPI). In v2,
  `FastMCP` was renamed to `MCPServer` (`from mcp.server import MCPServer`),
  tools are registered with `@server.tool()`, and remote serving uses
  `transport="streamable-http"`. SSE transport exists but is deprecated in
  favour of Streamable HTTP — not used.
- **One endpoint** for all clients: `https://mcp.<domain>/mcp`
  (Streamable HTTP). ChatGPT (Business/Enterprise custom MCP) and Manus
  (Custom MCP by URL) both speak this transport; OAuth is supported by the
  SDK, but v1 ships per-client bearer identities (see §4) because OAuth
  client registration is a deployment-time decision per client.
- **Layout** (mirrors the approved proposal, adapted to this repo):

```
mcp_server/
  server.py            entrypoint: MCPServer + streamable-http runner
  config.py            env-based config (no secrets in code)
  auth.py              per-client token identities (chatgpt / manus / ...)
  permissions.py       permission constants + risk classes
  audit.py             append-only SQLite audit log (sanitised)
  approval.py          single-use, expiring, argument-bound approvals
  exceptions.py        typed MCP errors
  services/            commerce_service.py, reseller_service.py,
                       panel_service.py, server_service.py, analytics_service.py
  tools/               customers.py, sales.py, payments.py, wireguard.py,
                       resellers.py, servers.py, analytics.py
  middleware/          authentication.py, authorization.py, rate_limit.py
  tests/               unit/ integration/ security/
```

## 4. Security model (summary — details in MCP_SECURITY_AUDIT.md)

- **Independent identities:** each AI client gets its own token
  (`WG_MCP_TOKEN_CHATGPT`, `WG_MCP_TOKEN_MANUS`, …), stored only in env /
  secret files, compared in constant time, individually revocable.
- **Permissions checked on every call** (never trusted from the client):
  `customers.read`, `sales.read`, `payments.read`, `payments.review`,
  `wireguard.read`, `resellers.read`, `servers.read`, `analytics.read`.
- **Risk classes:** read-only = LOW. Anything mutating money, peers, or
  resellers = HIGH and requires the approval workflow in v1; destructive
  tools (`delete_peer`, `approve_payment`, balance changes) are **not**
  exposed until the approval flow is deployed and tested.
- **Audit:** every invocation (allowed or denied) is appended to a local
  SQLite audit DB with identity, tool, sanitised arguments, decision, and
  result status. Secrets/PII are never logged.
- **No shell, no SQL, no private keys** are ever exposed through MCP.

## 5. Tool catalog (v1)

Read-only (LOW risk) — implemented and tested:
`get_business_dashboard`, `get_health`, `get_customers`, `get_customer`,
`search_customers`, `get_customer_activity`, `get_sales_summary`,
`get_orders`, `get_order_details`, `search_orders`, `get_daily_sales`,
`get_monthly_sales`, `get_revenue_summary`, `get_pending_payments`,
`get_payment_details`, `get_payment_history`, `get_peers`, `get_peer_details`,
`get_peer_usage`, `get_wireguard_status`, `get_resellers`,
`get_reseller_details`, `get_reseller_balance`, `get_reseller_activity`,
`get_reseller_peers`, `get_servers`, `get_server_status`,
`get_server_resources`, `get_business_health`, `get_customer_growth`,
`get_sales_performance`, `get_reseller_performance`, `get_peer_statistics`,
`get_server_health`, `generate_daily_report`, `generate_monthly_report`.

Gated (HIGH risk) — implemented behind approval, disabled by default:
`request_payment_review` (prepares a review, does not execute),
`create_peer`, `disable_peer`, `enable_peer` (approval-bound, via panel API).

Not exposed in v1: `delete_peer`, `approve_payment`, `reject_payment`,
`create_customer`, `update_customer`, `create_reseller`, `update_reseller`,
any shell/SQL/private-key access. These stay blocked until the human
approval UI/process is live on the VPS (see MCP_IMPLEMENTATION_PLAN.md).

## 6. Deployment shape (documented, not applied to production)

Independent systemd unit / container next to the panel, bound to loopback,
terminated by the existing reverse proxy with TLS at `mcp.<domain>`.
See `docs/MCP_DEPLOYMENT.md`. No production change is made by this branch.
