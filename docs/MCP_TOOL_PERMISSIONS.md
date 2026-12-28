# WG Portal MCP — Tool Permissions Matrix

Permissions are enforced **server-side on every call** from the
authenticated identity's scope (`WG_MCP_PERMS_<CLIENT>`; empty = read-only
defaults). Clients cannot widen their own scope.

## Scopes

| Scope | Meaning |
|---|---|
| customers.read | Read commerce customers |
| customers.write | Mutate customers (not exposed in v1) |
| sales.read | Read orders/revenue |
| payments.read | Read payments |
| payments.review | Prepare payment reviews (request_* only in v1) |
| payments.approve | Execute payment decisions (Phase 2, gated) |
| wireguard.read | Read peers/status |
| wireguard.create / disable / enable / delete | Peer mutations (delete never exposed in v1) |
| resellers.read | Read resellers |
| resellers.write | Mutate resellers (not exposed in v1) |
| servers.read | Read nodes/host metrics |
| servers.admin | Admin actions (not exposed in v1) |
| analytics.read | Dashboards/reports |

## Default scopes (no WG_MCP_PERMS_* set)

`customers.read, sales.read, payments.read, wireguard.read,
resellers.read, servers.read, analytics.read` — everything read-only.

## Tool → permission → risk

| Tool | Permission | Risk |
|---|---|---|
| get_health | analytics.read | LOW |
| get_customers / get_customer / search_customers / get_customer_activity | customers.read | LOW |
| get_sales_summary / get_revenue_summary / get_daily_sales / get_monthly_sales / get_orders / get_order_details / search_orders | sales.read | LOW |
| get_pending_payments / get_payment_details / get_payment_history | payments.read | LOW |
| request_payment_review | payments.review | HIGH (prepares only) |
| get_peers / get_peer_details / get_peer_usage / get_wireguard_status | wireguard.read | LOW |
| request_peer_toggle | wireguard.disable | HIGH (prepares only) |
| get_resellers / get_reseller_details / get_reseller_balance / get_reseller_activity / get_reseller_peers | resellers.read | LOW |
| get_servers / get_server_status / get_server_resources / get_cpu_usage / get_memory_usage / get_disk_usage / get_network_status / get_wireguard_service_status | servers.read | LOW |
| get_business_dashboard / get_business_health / get_customer_growth / get_sales_performance / get_reseller_performance / get_peer_statistics / get_server_health / generate_daily_report / generate_monthly_report | analytics.read | LOW |

## Example: least-privilege Manus scope

```bash
WG_MCP_PERMS_MANUS=customers.read,sales.read,analytics.read,servers.read
```

With this scope, Manus can read customers/sales/analytics/host metrics
but is denied payments, WireGuard peers, and resellers — verified by
security tests (`test_cross_identity_scope_isolation`).
