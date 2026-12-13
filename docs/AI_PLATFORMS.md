# Use the platform from AI tools

Two routes exist. Use the MCP server for clients that speak the Model Context Protocol. Use the OpenAPI document for every platform that imports an HTTP tool or action from an OpenAPI file.

## Route 1: OpenAPI (any platform that imports OpenAPI)

1. Start the API. The document is at `http://localhost:8010/openapi.json`. Swagger UI is at `/docs`.
2. In the platform, add an HTTP tool or action. Import the URL, or paste the JSON. A platform in the cloud cannot reach `localhost`: publish the API behind HTTPS first, or paste the JSON and set the server URL by hand.
3. Set the authentication to "Bearer token" (HTTP, scheme `bearer`). The document declares this scheme as `HTTPBearer`.
4. Get a token. Send `POST /api/auth/login` with `{"email": "...", "password": "..."}`. The answer holds `access_token`. Paste it into the platform. A token lasts 60 minutes (`ACCESS_TOKEN_MINUTES`). Log in again when it expires.

```bash
curl -s -X POST http://localhost:8010/api/auth/login -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"your-password"}'
```

Create a separate user with the `viewer` role for read-only AI use. Create one with the `analyst` role only when the AI may ingest data or run scenarios. Do not give an AI platform an `admin` token: the OpenAPI document includes the delete and user operations.

Every operation has a summary. Calculated values and AI text are kept apart in the answers: AI text always carries the label "AI interpretation (not a calculation)".

## Route 2: MCP server (stdio)

The package `verbatix_risk_mcp` is a thin client of the REST API. It talks MCP over stdio and calls the API with HTTP. It needs the MCP SDK 2.x.

```bash
pip install -e ".[mcp]"      # from a clone of this repository
verbatix-risk-mcp            # starts the stdio server; a client normally starts it for you
```

### Configuration (environment variables)

| Variable | Meaning |
|---|---|
| `VERBATIX_API_URL` | Base URL of the API. Default `http://localhost:8010`. |
| `VERBATIX_API_TOKEN` | A Bearer JWT. It cannot be refreshed: when it expires, set a new one. |
| `VERBATIX_API_EMAIL`, `VERBATIX_API_PASSWORD` | Alternative to the token. The server logs in on the first call and logs in again once after a 401. |

The server keeps the token in memory. It never prints the token or the password.

### Client configuration

Most MCP clients accept a JSON block like this one. Use the full path of the console script when the client does not share your virtual environment.

```json
{
  "mcpServers": {
    "verbatix-risk": {
      "command": "/path/to/.venv/bin/verbatix-risk-mcp",
      "args": [],
      "env": {
        "VERBATIX_API_URL": "http://localhost:8010",
        "VERBATIX_API_EMAIL": "viewer@example.com",
        "VERBATIX_API_PASSWORD": "your-password"
      }
    }
  }
}
```

On Windows the script is `.venv\\Scripts\\verbatix-risk-mcp.exe` (escape the backslashes in JSON). The keys and the file location differ between clients: read the client's own documentation.

### Tools

| Tool | API call | Role | Notes |
|---|---|---|---|
| `list_companies` | GET /api/companies | any | |
| `ingest_company` | POST /api/ingest/company | analyst | Real download from filings.xbrl.org. SLOW: one to several minutes per company. Writes data. |
| `get_company_analysis` | GET /api/companies/{id}/analysis | any | Ratios and risk score. Output label: `calculated`. |
| `get_company_history` | GET /api/companies/{id}/history | any | Label: `calculated`. |
| `run_scenario` | POST /api/companies/{id}/scenarios | analyst | Stores a scenario run. Label: `calculated`. Inputs are the caller's assumptions. |
| `get_report` | GET /api/companies/{id}/report?format=markdown | any | Calculated sections first. A stored AI text sits in its own labelled section. |
| `list_alerts` | GET /api/alerts | any | Read only. |
| `list_alert_rules` | GET /api/alert-rules | any | Webhook URLs are replaced by `has_webhook`. |
| `macro_series` | GET /api/macro/series | any | ECB and World Bank series. |
| `ai_status` | GET /api/ai/status | any | Shows whether the platform has an AI provider. |

Errors come back as tool errors with a plain message: authentication failed (401), permission denied (403), not found (404), conflict (409), invalid input (422), upstream problem (502, 503), or "cannot reach the API".

### What the MCP server deliberately does not do

- It has no approval tool. An AI client cannot approve reports, alerts or any gate. Humans do that in the web UI or through the API with their own account. The alert lifecycle (acknowledge, close) is not exposed.
- It has no delete tool. It cannot delete companies, alert rules or data.
- It has no user management tool. It cannot create users or change roles.
- It cannot set or change webhook URLs, and it does not show them.
- It does not create alert rules or change them.
- It does not generate AI summaries. The product can write an AI interpretation, but this server returns calculated values only. If a report holds a stored AI text, the text stays in its own section labelled "AI interpretation (not a calculation)".
- It has no hosted endpoint and no HTTP transport. It runs on your machine over stdio.

The API enforces the roles too. An AI client cannot do more than the account it uses. Use a `viewer` account when the AI needs to read only.
