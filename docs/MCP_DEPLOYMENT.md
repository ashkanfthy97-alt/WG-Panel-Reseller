# WG Portal MCP — Deployment

> The MCP server is a **separate process** from the panel. Deploying it
> never modifies or restarts the existing panel/WireGuard services.
> Production cut-over requires explicit owner approval (see
> `MCP_IMPLEMENTATION_PLAN.md`, Phase 4).

## Automatic install (recommended — v2.1.22+)

Running **Update** in `wg.py` installs and refreshes the MCP server by
itself — no manual `.env` copying or service commands:

1. `mcp_server/.env` is generated with independent ChatGPT/Manus tokens
   (existing tokens are preserved across updates), the panel `API_KEY`,
   loopback panel URL, and the real database paths
   (`instance/telegram-commerce/commerce.sqlite3`,
   `instance/resellers.sqlite3` or the legacy runtime DB).
2. A dedicated venv is created at `mcp_venv/` and
   `mcp_server/requirements.txt` is installed.
3. The `wg-portal-mcp.service` systemd unit is written, enabled and
   restarted. A failure here never rolls back the panel update.
4. If the panel has TLS + domain configured, MCP serves HTTPS directly
   on port **8443** with the panel certificate
   (`https://<domain>:8443/mcp`); otherwise it stays loopback-only on
   `127.0.0.1:8765` until TLS is enabled and Update runs again.

Tokens and step-by-step connection guides for ChatGPT and Manus live in
the panel tab **AI / MCP** (`/ai-mcp`, admin-only).

## Topology

```
ChatGPT ──HTTPS──┐
Manus   ──HTTPS──┤  https://mcp.<domain>/mcp  (Streamable HTTP)
Future  ──HTTPS──┘            │
                              v  reverse proxy (TLS, existing VPS proxy)
                    http://127.0.0.1:8765/mcp   (loopback only)
                              │
                    wg-portal-mcp.service (systemd)
                              ├─ read-only → commerce.sqlite3
                              ├─ read-only → reseller.sqlite3
                              └─ HTTP+API_KEY (loopback) → panel :8000
```

## Prerequisites

- Python 3.12 venv for MCP (separate from the panel venv is fine)
- Dependencies: `mcp_server/requirements.txt` (`mcp==2.4.1`, `httpx`, `psutil`)
- Panel running as today (no panel changes required for read tools)
- A domain/subdomain for MCP, e.g. `mcp.yourdomain` — needed by ChatGPT
  and Manus remote connections

## Install (staging first)

```bash
# 1) Get the branch code onto the VPS (staging clone)
git clone -b feat/central-mcp-server <your-repo-url> /opt/wg-panel-mcp
cd /opt/wg-panel-mcp

# 2) Dedicated venv + dependencies
python3 -m venv /opt/wg-panel-mcp/venv
/opt/wg-panel-mcp/venv/bin/pip install -r mcp_server/requirements.txt

# 3) Environment (never commit; chmod 600)
cp mcp_server/.env.example /opt/wg-panel-mcp/.env
chmod 600 /opt/wg-panel-mcp/.env
# Generate two INDEPENDENT tokens (>=32 chars), one per AI client:
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
# Edit .env: WG_MCP_TOKEN_CHATGPT=..., WG_MCP_TOKEN_MANUS=..., panel key, DB paths

# 4) Point DB paths at the REAL panel instance files (read-only access):
#    commerce: .../instance/private/commerce.sqlite3
#    reseller: .../instance/reseller.sqlite3  (verify exact filename on host)
```

## systemd unit (example — adapt paths)

```ini
[Unit]
Description=WG Portal MCP Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=wgportal
WorkingDirectory=/opt/wg-panel-mcp
EnvironmentFile=/opt/wg-panel-mcp/.env
ExecStart=/opt/wg-panel-mcp/venv/bin/python -m mcp_server.server
Restart=on-failure
RestartSec=5
UMask=0077
# Hardening (panel host is sensitive):
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/opt/wg-panel/instance

[Install]
WantedBy=multi-user.target
```

> Note: `ProtectSystem=strict` + `ReadWritePaths` must include the audit
> DB directory. If the commerce/reseller DBs live elsewhere, add those
> paths read-only via `ReadOnlyPaths=`.

## Reverse proxy (example — nginx)

```nginx
server {
    listen 443 ssl;
    server_name mcp.yourdomain;
    # ssl_certificate / ssl_certificate_key ... (existing certbot flow)

    location /mcp {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header X-Request-Id $request_id;
        # Streamable HTTP is long-lived: disable buffering/timeouts sensibly
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
    location = /health {
        proxy_pass http://127.0.0.1:8765/health;
    }
}
```

Firewall: only 443 public. Port 8765 stays loopback. Panel port 8000
keeps its current exposure policy — MCP adds no new public ports.

## Environments

| Env | Tokens | Data | Write tools |
|---|---|---|---|
| dev (local) | test tokens | synthetic DBs | OFF |
| staging (VPS) | staging tokens | copy/synthetic | OFF until Phase-2 approval |
| production | real per-client tokens | real stores (read-only) | Phase 2+ only |

## Verify before calling it done

```bash
curl -s http://127.0.0.1:8765/health
# Then MCP Inspector / client connect per MCP_CHATGPT_SETUP.md / MCP_MANUS_SETUP.md:
# - tools/list shows the catalog
# - get_business_dashboard returns measured numbers
# - a call with the WRONG client's token/permissions is denied + audited
```

## Upgrade path to OAuth

SDK v2 supports `token_verifier` / `auth_server_provider`. When/if the
clients require OAuth, add a verifier that maps OAuth subjects to the
same identities/permissions — tools and services do not change.
