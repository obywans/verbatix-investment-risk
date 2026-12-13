# Changelog

## 0.1.3 - 2026-12-14

### Documentation

- `docs/VERIFICATION.md` now records the GitHub Actions results (every run on `main` finished with `success`). The earlier local verification sections are unchanged.

## 0.1.0 - 2026-12-13

First release.

- Ingestion of ESEF/IFRS annual statements (filings.xbrl.org, xBRL-JSON) with provenance, and of ECB and World Bank series, stored in PostgreSQL with Alembic migrations.
- 20 ratios with documented formulas, including Altman Z' with its limits.
- Risk score 0-100 with weights, explanation, missing-data reporting and confidence (methodology 1.0).
- Stress scenarios: revenue, interest rates, currency exposure.
- Monitoring: threshold and change rules, scheduled and manual evaluation, alert lifecycle (open, acknowledged, closed), webhook delivery with retries.
- Evidence-based HTML and Markdown reports; calculated content and optional AI interpretation are separated.
- REST API with JWT roles (admin, analyst, viewer) and OpenAPI docs.
- Web UI with charts (Chart.js, served locally).
- Docker Compose (api + db with health checks), JSON logging, pytest against PostgreSQL, ruff.
