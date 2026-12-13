# Verbatix Investment Risk Intelligence

An investment-risk backend and web UI built on real public data. It ingests annual IFRS statements of European issuers (ESEF filings) and macro series (ECB, World Bank), calculates ratios with documented formulas, issues an explainable risk score, runs stress scenarios, monitors changes with alerts and writes evidence-based reports.

Nothing is simulated. Every demo figure in the UI, the reports and `docs/VERIFICATION.md` comes from a real filing or a real API response, stored with its source URL and retrieval date. Optional AI text is kept apart from calculated values and labelled "AI interpretation (not a calculation)".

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
| Optional AI interpretation, off unless configured | `GET /api/ai/status`, `POST /api/companies/{id}/ai-summary` |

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

## Limits

Annual data only. Thresholds and weights are analyst conventions, not calibrated on default data. Scenarios are first-order. The AI feature is verified with a local Ollama model only; the Anthropic path is not verified against the live API, and small local models write text that can contradict the calculated figures. See [docs/METHODOLOGY.md](docs/METHODOLOGY.md) section 8. This tool supports analysis. It is not investment advice.

## Licence

MIT, see [LICENSE](LICENSE). Chart.js 4.6.3 is vendored under its MIT licence (`app/static/vendor/LICENSE-chartjs.md`).

## Contact

obywans@gmail.com
