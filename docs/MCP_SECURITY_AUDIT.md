# WG Portal — MCP Security Audit (Phase 0)

> Scope: `ashkanfthy97-alt/WG-Panel-Reseller` @ `feat/central-mcp-server`.
> Method: static inspection of the actual code (no production access, no
> secrets read). Findings are ordered by severity for the MCP design.

## A. Verified existing controls (keep, do not weaken)

| Control | Where | Notes |
|---|---|---|
| Constant-time API-key compare | `auth.py`, `agent/node_agent.py`, `portal_security.py` | `hmac.compare_digest` everywhere — good pattern, reused in MCP auth |
| Required strong secrets | `portal_security.require_secret` (≥32 chars), `config.py` | `FLASK_SECRET_KEY` mandatory; MCP tokens follow the same rule |
| Immutable wallet ledger | `portal_commerce_store.py` triggers | UPDATE/DELETE on `wallet_ledger` abort — MCP must never bypass the service layer |
| Idempotent commerce receipts | `commerce_receipts` table + `_receipt()` | MCP write tools reuse `request_id` idempotency |
| Human payment review | `CommerceService._review_payment` | reviewer + reason stored; MCP v1 exposes review **request** only, execution needs approval |
| Reseller 2FA + encrypted TOTP | `portal_reseller_security.py`, `reseller_security` table | MCP reseller tools are read-only in v1 |
| Private file modes | stores chmod `0600`, dirs `0700` | MCP audit DB follows the same modes |
| CSRF + API-key policy on mutating `/api/*` | `portal_security.install_security` | Panel API stays the only write path for peers |

## B. Findings that shape the MCP design

### B1. Single shared panel API_KEY — HIGH for AI access
One `API_KEY` gates the whole panel API and is shared with bots/agents.
Giving it to an AI client would grant full panel mutations with no
per-client identity, no revocation granularity, and no audit attribution.
**Decision:** the MCP server never hands the panel key to clients. Clients
authenticate to MCP with their own tokens; MCP holds the panel key
server-side (env only) and calls the panel over loopback. Per-client
revocation = delete one env token + restart MCP unit.

### B2. `app.py` is a 927 KB import-time monolith — HIGH regression risk
Importing the panel from the MCP process could execute bootstrap side
effects and couples AI traffic to production workers.
**Decision:** MCP imports only the additive stores/services
(`portal_commerce_store`, `portal_commerce_service` types are *not*
imported either — see B4) and talks to the panel over HTTP. Zero changes
to `app.py` in v1.

### B3. Private keys at rest in panel DB — HIGH sensitivity
`models.Peer.private_key` and `InterfaceConfig.private_key` are stored in
the panel DB; configs are generated from them.
**Decision:** MCP peer tools return **public metadata only** (name, status,
usage, expiry, limits). No tool returns private keys, full configs with
secrets, or node `api_key` values. Output sanitisation strips any
`private_key`/`password`/`token` fields defensively.

### B4. Commerce service constructor needs a live native adapter — MEDIUM
`CommerceService(store, native_adapter=...)` — the adapter wraps in-process
WSGI calls into the panel (`portal_commerce_native.NativeAdapter`).
Instantiating the full service inside MCP would recreate that coupling.
**Decision:** MCP commerce reads use parameterised read-only SQL against
the commerce SQLite file (same schema the service owns), and revenue math
mirrors `admin_action('dashboard')` definitions exactly (active orders =
revenue, `wallet_ledger` sum = liabilities). Writes go through
`CommerceService.admin_action` only when approvals land (Phase 2).

### B5. No OAuth identity provider exists yet — MEDIUM
The panel has session/API-key auth only. The MCP SDK v2 supports OAuth
(`auth_server_provider`, `token_verifier`), but standing up a full OAuth
AS is deployment work on the VPS.
**Decision (v1):** per-client bearer tokens (≥32 chars, constant-time
compare, independent per client, revocable) over HTTPS Streamable HTTP.
Documented upgrade path to OAuth in `MCP_DEPLOYMENT.md`. This matches how
Manus custom MCP and ChatGPT custom MCP can both present a bearer token.

### B6. Prompt injection via business data — MEDIUM
Customer names, ticket bodies, and announcements are attacker-controlled
text that an AI will read.
**Decision:** MCP outputs are structured JSON with bounded lengths;
tool descriptions instruct clients to treat returned text as data, never
instructions. No tool accepts free-form instructions that alter scope.

### B7. SQLite concurrency — LOW/MEDIUM
Commerce/reseller stores already use `busy_timeout` + `BEGIN IMMEDIATE`
for writers. MCP opens read-only connections (`mode=ro`) with timeouts,
so AI reads cannot block or corrupt writers.

### B8. `SECURE_COOKIES=0` default in examples — LOW (existing)
Panel examples default cookies insecure for dev. MCP does not use cookies;
it requires HTTPS at the proxy and rejects non-HTTPS token transport by
deployment design (loopback bind + TLS-terminating proxy).

## C. Threat model (v1)

| Threat | Control |
|---|---|
| Stolen ChatGPT token used from Manus | Independent identities; audit records identity per call; revoke one token |
| AI tries destructive tool | Tool not registered in v1 (delete/approve/balance) |
| AI escalates its own permissions | Permissions resolved server-side from token record; client input ignored |
| Replay of an approval | Single-use approval IDs, 10-min TTL, bound to tool+args hash+identity |
| Data exfiltration via verbose errors | Sanitised errors; no stack traces/secrets to clients |
| Rate abuse | Per-identity token bucket (middleware) |
| Log poisoning / secret leakage | Sanitiser redacts keys, tokens, card numbers, private keys before audit write |

## D. Explicit non-goals for v1

No shell execution, no raw SQL tool, no SSH, no private-key export, no
payment approval execution, no peer deletion, no reseller balance edits.
Each requires the approval workflow + staging evidence first.

## E. Residual risks accepted for v1

- Bearer tokens (vs OAuth) — mitigated by length, rotation, revocation.
- Read-only direct DB access to commerce/reseller SQLite — mitigated by
  `mode=ro`, parameterised queries, field allow-lists.
- Panel HTTP reads use the shared panel API_KEY server-side — mitigated
  by loopback-only calls and MCP-side permission checks.
