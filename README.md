# Verbatix Investment Risk Intelligence

An investment-risk backend and web UI built on real public data. It ingests annual IFRS statements of European issuers (ESEF filings) and macro series (ECB, World Bank), calculates ratios with documented formulas, issues an explainable risk score, runs stress scenarios, monitors changes with alerts and writes evidence-based reports.

Nothing is simulated. Every demo figure in the UI, the reports and `docs/VERIFICATION.md` comes from a real filing or a real API response, stored with its source URL and retrieval date. Optional AI text is kept apart from calculated values and labelled "AI interpretation (not a calculation)".

## In plain words

<p align="center"><img src="docs/screenshots/03-scenario.png" alt="Verbatix Investment Risk: a stress scenario with base and stressed ratios" width="100%"></p>

**What it does:** Shows how healthy a European company is. It reads the official annual accounts and economic data from the European Central Bank and the World Bank. It calculates 20 financial indicators and a risk score from 0 to 100. It tests 'what if' cases, for example lower sales or higher interest rates. It sends an alert when a number changes.

**For whom:** Investors and financial analysts.

**Can I use it?** No. It is a server program for professionals. Look at the pictures to see how it works.

**En palabras sencillas (español):** Muestra la salud financiera de una empresa europea. Lee las cuentas anuales oficiales y datos económicos del Banco Central Europeo y del Banco Mundial. Calcula 20 indicadores financieros y una puntuación de riesgo de 0 a 100. Prueba casos «¿y si...?», por ejemplo menos ventas o tipos de interés más altos. Envía una alerta cuando cambia una cifra.

**Para quién:** Inversores y analistas financieros.

**¿Puedo usarlo?** No. Es un programa de servidor para profesionales. Mira las imágenes para ver cómo funciona.

New to these words? A short glossary (repository, open source, plugin, Docker and more) is on https://obywans.github.io/

¿No conoces estas palabras? Hay un glosario corto (repositorio, código abierto, plugin, Docker y más) en https://obywans.github.io/

## Architecture

```mermaid
flowchart LR
    UI[Browser UI<br/>HTML + JS + Chart.js vendored] -->|JWT bearer| API
    subgraph API[FastAPI app]
      AUTH[Auth + roles<br/>admin / analyst / viewer]
      ROUTES[REST routers]
      ING[Ingestion<br/>xBRL-JSON parser, macro fetchers]
      CALC[Analytics<br/>ratios, score, scenarios]
      MON[Monitoring<br/>rules, alerts, scheduler, webhooks]
      REP[Reports HTML / Markdown]
      AI[Optional AI interpretation]
    end
    ROUTES --> ING & CALC & MON & REP & AI
    ING -->|SQLAlchemy 2| PG[(PostgreSQL 16)]
    CALC --> PG
    MON --> PG
    ING -->|HTTPS| FX[(filings.xbrl.org<br/>ESEF / IFRS)]
    ING -->|HTTPS| ECB[(ECB Data Portal)]
    ING -->|HTTPS| WB[(World Bank API)]
    MON -->|POST JSON| HOOK[(Alert webhook)]
    AI -.->|only if configured| LLM[(Anthropic API or local Ollama)]
    MIG[Alembic migrations] --> PG
```

## What it does

| Capability | Where |
|---|---|
| Ingest annual statements by LEI, with provenance (file URL, SHA-256, retrieval time, period) | `POST /api/ingest/company` |
| Ingest ECB and World Bank series, history kept in PostgreSQL | `POST /api/ingest/macro`, `GET /api/macro/series` |
| 20 ratios, including Altman Z', from documented formulas | `GET /api/companies/{id}/analysis`, [docs/METHODOLOGY.md](docs/METHODOLOGY.md) |
| Risk score 0-100 with weights, sub-scores, missing data and confidence | same endpoint |
| History of ratios and score per filing | `GET /api/companies/{id}/history` |
| Scenarios: revenue shock, rate shock, FX exposure | `POST /api/companies/{id}/scenarios` |
| Alert rules (threshold, change), scheduled and manual evaluation, alert lifecycle, webhook delivery | `/api/alert-rules`, `/api/alerts`, `/api/evaluations` |
| Evidence-based report (every figure with concept, period, filing, source URL, retrieval date) | `GET /api/companies/{id}/report?format=html\|markdown` |
| Project cash-flow model: upload the cash-flow lines of one project (CSV or JSON), get NPV, IRR, payback and scenarios. A calculation, no AI | `/api/projects` (see below), [docs/METHODOLOGY.md](docs/METHODOLOGY.md) section 9 |
| Optional AI interpretation, off unless configured | `GET /api/ai/status`, `POST /api/companies/{id}/ai-summary` |

Project cash-flow model API: `POST /api/projects` (create, lines as JSON), `POST /api/projects/{id}/lines/csv` (body = CSV text with columns `period,category,label,amount`, replaces the lines), `GET /api/projects`, `GET /api/projects/{id}`, `POST /api/projects/{id}/evaluate` (body = `revenue_pct`, `operating_cost_pct`, `capex_pct`, `discount_rate`; returns base and scenario), `DELETE /api/projects/{id}`. `viewer` reads and evaluates. `analyst` and `admin` create, upload and delete.

Roles: `viewer` reads. `analyst` ingests, runs scenarios, manages rules and alerts. `admin` also manages users, deletes data and sets webhook URLs. Errors follow HTTP: 401 no or bad token, 403 wrong role, 404 unknown id, 409 conflict (duplicate user, invalid alert transition), 422 validation, 502 data source failure.

## Data sources

| Source | Used for | Licence or terms |
|---|---|---|
| [filings.xbrl.org](https://filings.xbrl.org) (XBRL International) | ESEF annual reports of EU/EEA/UK issuers, xBRL-JSON | No licence statement on the site; public regulatory filings. See [methodology](docs/METHODOLOGY.md) |
| [ECB Data Portal](https://data-api.ecb.europa.eu) | EUR exchange rates, ECB rates, Euribor, euro-area HICP | Free use with the ECB cited as source |
| [World Bank Indicators API](https://api.worldbank.org/v2) | inflation and GDP growth for ES, SE, FR, GB, CN, IN, ZA, NG | CC BY 4.0 |

Companies come from ESEF filers only. Asia and Africa are covered by macro data only. No US source is used. Companies House (UK) is not integrated.

## Install and run

Requirements: Docker, or Python 3.12 and PostgreSQL 16.

```bash
cp .env.example .env     # edit every value; generate SECRET_KEY with: openssl rand -hex 32
docker compose up -d --build --wait
```

The UI and the OpenAPI docs are at http://localhost:8010/ and http://localhost:8010/docs. The first admin comes from `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (12+ characters) when the users table is empty. Then sign in, ingest an LEI (for example `549300EEJH4FEPDBBR25`, Telefonica) and click "Ingest preset series" on the Macro tab. A filing download is 10-25 MB per year and takes one to two minutes per company.

Without Docker:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/vir SECRET_KEY=$(openssl rand -hex 32)
alembic upgrade head && uvicorn app.main:app
```

## Run on Windows, macOS and Linux

The API runs on Docker (Windows, macOS, Linux; images for `linux/amd64` and `linux/arm64`) or from source on Python 3.12 and PostgreSQL 16. Docker Desktop on Windows and macOS runs the Linux image. Use Docker Desktop or Docker Engine with the Compose plugin.

Copy the settings file, then edit every value. Generate `SECRET_KEY` with `python -c "import secrets; print(secrets.token_hex(32))"` on any system.

bash (macOS, Linux, Git Bash, WSL):

```bash
cp .env.example .env
docker compose up -d --build --wait
```

PowerShell (Windows):

```powershell
Copy-Item .env.example .env
docker compose up -d --build --wait
```

Use the published image instead of a local build. The image comes from GitHub Container Registry after a release tag is pushed. Set `VERBATIX_IMAGE_TAG` to pin a version (default `latest`):

```bash
docker compose -f docker-compose.image.yml up -d --wait
```

From source, with a PostgreSQL 16 server that you run yourself:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
export DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/vir SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
alembic upgrade head && uvicorn app.main:app
```

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
$env:DATABASE_URL = "postgresql+psycopg://user:pass@localhost:5432/vir"
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
alembic upgrade head
uvicorn app.main:app
```

The CI runs lint and a database-free smoke test on Ubuntu (22.04, 24.04, 26.04, and 24.04 on arm64), Windows Server (2022, 2025) and macOS 15 on Intel. A separate workflow (`.github/workflows/macos-arm-weekly.yml`) runs the same check on macOS 15 on arm64 once a week. See `.github/workflows/ci.yml`. The full test suite runs with PostgreSQL on Ubuntu 24.04 (x86_64 and arm64).

### Verified platforms

Checked on 2026-12-14 for version 0.3.2. The CI results come from GitHub Actions on every push.

| Platform | What was checked | Result |
|---|---|---|
| Ubuntu 24.04 on x86_64 and on arm64 (GitHub Actions) | Install, ruff, OpenAPI smoke test, full test suite on PostgreSQL | Pass |
| Ubuntu 22.04 and 26.04 (GitHub Actions) | Install, ruff, OpenAPI smoke test, no database | Pass |
| Windows Server 2022 and 2025 (GitHub Actions) | Install, ruff, OpenAPI smoke test, no database | Pass |
| macOS 15 and 26 on arm64, macOS 15 on Intel (GitHub Actions; macOS 15 on arm64 runs weekly, macOS 26 was checked on 2026-12-14 only) | Install, ruff, OpenAPI smoke test, no database | Pass |
| macOS arm64 (local) | Full test suite, Docker Compose stack, MCP server over stdio | Pass |
| Docker image, linux/amd64 and linux/arm64 | Built and published to ghcr.io by CI. The manifest was read without a login. | Pass |
| Docker image, linux/amd64, run on an x86_64 Ubuntu 26.04 host | Pulled from ghcr.io and started with docker-compose.image.yml: health, OpenAPI version, login, wrong password, protected route with and without token, MCP SDK import | Pass |
| Windows 11 Pro (native, Intel N100 mini PC, no Docker) | Python 3.12.10 and PostgreSQL 16.11: install, ruff, full test suite (52 passed), migration, `uvicorn`, health, OpenAPI, login, wrong password, protected route with and without token | Pass |

Not verified:

- Windows 11 on arm64. `psycopg[binary]` has no wheel for Windows on arm64, so the install fails. It is not in CI.
- Docker Desktop on Windows. The mini PC used for the native run has virtualization disabled in its firmware.
- The full test suite on the Windows and macOS runners of GitHub Actions. It ran natively on Windows (see the table), not in CI.
- The MCP server with any client other than the official MCP SDK client.

## AI platforms

Two routes exist. Details, tool list and limits are in [docs/AI_PLATFORMS.md](docs/AI_PLATFORMS.md).

OpenAPI route: import `http://localhost:8010/openapi.json` as an HTTP tool or action. Use Bearer authentication with the token from `POST /api/auth/login`.

MCP route (stdio): install the extra, then add the server to an MCP client.

```bash
pip install -e ".[mcp]"
```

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

Use `VERBATIX_API_TOKEN` instead of email and password if you prefer a token. The server has ten tools: `list_companies`, `ingest_company`, `get_company_analysis`, `get_company_history`, `run_scenario`, `get_report`, `list_alerts`, `list_alert_rules`, `macro_series`, `ai_status`. `ingest_company` makes a real download and is slow. Every output labels calculated values apart from AI text.

## Configuration

See `.env.example`. Main switches: `EVALUATION_INTERVAL_SECONDS` (scheduled evaluation, 0 = off), `ALERT_WEBHOOK_URL` (default webhook), `ANTHROPIC_API_KEY` + `ANTHROPIC_MODEL` or `OLLAMA_URL` + `OLLAMA_MODEL` (AI interpretation; empty = disabled). Logs are JSON lines on stdout.

## Tests

```bash
docker run -d --name vir-testdb -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=vir_test -p 5434:5432 postgres:16
export DATABASE_URL=postgresql+psycopg://test:test@localhost:5434/vir_test SECRET_KEY=test-secret-key-for-pytest-only-0123456789abcdef
pytest -q              # offline: real recorded responses in tests/fixtures
pytest -m live         # real calls to the public sources
ruff check .
```

The offline fixtures are real responses. The xBRL-JSON files are trimmed to the facts the parser uses. `tools/record_fixtures.py` records them again and `tests/fixtures/MANIFEST.json` keeps the original sizes and SHA-256 hashes. `tools/hand_check.py` compares stored values and ratios with the filing's own iXBRL report. `tools/ui_screenshots.py` drives the UI with Playwright.

## Verification

`docs/VERIFICATION.md` holds the real command outputs: migrations, clean Docker start, real ingestion, hand-checked ratios, permission and error tests, scheduled alert evaluation, webhook delivery, UI screenshots, and what could not be verified.

## Security

- Passwords are hashed with bcrypt. Tokens are JWT with an expiry. Roles are checked on the server for every route.
- The MCP server holds the token in memory only. It never prints the token or the password.
- The MCP server exposes no approval step, no delete operation, no user management and no webhook change. An AI client cannot approve, close or delete anything through it.
- The MCP server cannot do more than its API account. Use a `viewer` account for read-only use.
- Do not give an AI platform an `admin` token.

## Limits

Annual data only. Thresholds and weights are analyst conventions, not calibrated on default data. Scenarios are first-order. The AI feature is verified with a local Ollama model only; the Anthropic path is not verified against the live API, and small local models write text that can contradict the calculated figures. See [docs/METHODOLOGY.md](docs/METHODOLOGY.md) section 8. The MCP server uses stdio only: there is no hosted or HTTP endpoint. It was tested with the official MCP SDK client only, not with commercial AI clients. `ingest_company` can take minutes, and some clients stop a tool call after a shorter time. The multi-arch image workflow and the Windows and macOS CI jobs run on GitHub after you push a tag or a commit; they were not run locally. This tool supports analysis. It is not investment advice.

## Licence

MIT, see [LICENSE](LICENSE). Chart.js 4.6.3 is vendored under its MIT licence (`app/static/vendor/LICENSE-chartjs.md`).

## Contact

Author: Hudisteanu Marius

obywans@gmail.com
