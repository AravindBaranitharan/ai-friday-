# Partner returns intelligence (MCP)

Server name `recircle-returns-intelligence`, JSON-RPC 2.0, MCP protocol `2024-11-05`. Tools return aggregates only: no customer names, contacts, payment details or free text. All figures are computed from the live case tables (`orders`, `order_lines`, `returns`, `route_valuations`, `approvals`, `human_tasks`, `recalls`) and exclude validation-harness cases.

## Transports

| Transport | How | Audience |
|---|---|---|
| HTTP | `POST http://localhost:8010/mcp` with `Authorization: Bearer <token>` | From the token's role (table below). Admin may add `?audience=3pl\|insurer\|regulator\|retailer` to preview. |
| stdio | `cd recircle/backend && python3 -m app.partners.mcp_server --audience retailer` | From `--audience` (trusted local process). |
| Health | `GET http://localhost:8010/mcp/health` | No token needed. |

Get a token with `POST /api/auth/login` (see `docs/DEMO_LOGINS.md`):

```bash
TOKEN=$(curl -s -X POST localhost:8010/api/auth/login -H 'content-type: application/json' \
  -d '{"username":"insurer","password":"Insurer@2026"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -s -X POST localhost:8010/mcp -H "Authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"insurance_exposure","arguments":{"days":180}}}'
```

### MCP client configuration (stdio)

```json
{
  "mcpServers": {
    "recircle-returns-intelligence": {
      "command": "python3",
      "args": ["-m", "app.partners.mcp_server", "--audience", "insurer"],
      "cwd": "/path/to/ai-friday-/recircle/backend",
      "env": { "DATABASE_URL": "postgresql://recircle:recircle@localhost:5435/recircle" }
    }
  }
}
```

The HTTP endpoint is a plain JSON request/response endpoint (no SSE stream). Clients that support HTTP transport with custom headers can point at `http://localhost:8010/mcp` with the bearer header.

## Role to audience

| Role (demo user) | Audience |
|---|---|
| `leadership`, `returns_operations` (ops.lead), `merchandising` (merch), `admin` | `retailer` |
| `logistics` (logistics) | `3pl` |
| `insurer` (insurer) | `insurer` |
| `regulator` (regulator) | `regulator` |
| Any other role | none: HTTP 403, error `-32002` |

## Tools by audience

| Tool | retailer | 3pl | insurer | regulator | Arguments |
|---|---|---|---|---|---|
| `returns_summary` | yes | yes | yes | yes | `weeks` (1-52, default 12) |
| `return_rate_by_dimension` | yes | no | no | yes | `dimension` (category, store, channel, reason), `days` |
| `reverse_logistics_pipeline` | yes | yes | no | no | `days` (default 90) |
| `disposition_economics` | yes | no | yes | no | `days`, `category` |
| `insurance_exposure` | yes | no | yes | no | `days` (default 365) |
| `compliance_report` | yes | no | no | yes | `days` (default 365) |
| `fresh_order_recommendation` | yes | no | no | no | `category`, `limit` (default 20) |

`tools/list` returns every tool for every audience with `available: true|false` and `inputSchema`. Calling an unavailable tool is refused, not hidden.

## Methods and errors

| Method | Result |
|---|---|
| `initialize` | `{protocolVersion: "2024-11-05", serverInfo, capabilities: {tools: {listChanged: false}}, instructions}` |
| `notifications/initialized` | no response (HTTP 202) |
| `ping` | `{}` |
| `tools/list` | `{tools: [{name, description, inputSchema, audiences, available}], audience}` |
| `tools/call` | `{content: [{type: "text", text: <JSON>}], structuredContent: <object>, isError: false}` |

| Code | Meaning |
|---|---|
| -32700 | Parse error |
| -32600 | Invalid request |
| -32601 | Method not found |
| -32602 | Unknown tool or invalid arguments |
| -32603 | Internal error |
| -32001 | No or invalid bearer token (HTTP 401) |
| -32002 | Role has no audience (HTTP 403) |
| -32003 | `Tool not available to audience <x>` |

Batch requests (JSON arrays) are supported.

## Assumptions (labelled)

- A1 Insurance figures are derived by deterministic synthetic rules: transit damage = returns with reason `damaged_in_transit`, claimable 90% of invoice value less INR 250 (policy SGI/MOT/2026/0412); post-return loss = synthetic custody-loss flag (sha1(return id) mod 40 = 0) on completed items of INR 1,000 or more that were not recycled or graded D, claimable 80% less INR 500 (policy SGI/SIC/2026/0977). Policy wording is in knowledge assets `KA-RET-SHIP-INSURANCE` and `KA-RET-LOSS-INSURANCE`.
- A2 Reverse-logistics stage comes from case status. In-transit time is modelled from the 3PL linehaul SLA by origin region (South 2, West 3, North and East 4 days, plus 1 day for e-commerce pickup; `KA-RET-RL-CONTRACTS`). Check and routing days split the observed case cycle time 70/30.
- A3 Return rate = returns / units sold in the same window; returns are attributed to the originating order's store and channel.
- A4 Fresh-order forecast = ceil(0.7 x units sold in the last 28 days + 0.3 x the previous 28 days); resellable = grade A/B returns routed to resale that are open or were decided in the last 14 days.

## REST mirror (used by the web app)

- `GET /api/partners/tools[?audience=]` returns `{audience, tools}`.
- `POST /api/partners/call[?audience=]` with `{tool, arguments}` returns `{audience, tool, result}`, or HTTP 403 `{detail: "Tool not available to audience <x>", code: -32003}`.
