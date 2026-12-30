# Changelog

## 0.4.2 - 2026-12-30

### Changed
- The Docker image is rebuilt with the current dependencies, among them FastAPI 0.170.4, MCP SDK 2.4.1 and psycopg 3.3.11. The application code does not change, except for the version number.

## 0.4.1 - 2026-12-22

### Fixed
- The API reports the release version. Version 0.4.0 reported 0.3.3.

### Changed
- The Docker actions use their current major versions. Pull requests that change the image now build it without publishing.
- The README shows the current platform checks.

## 0.4.0 - 2026-12-22

### Changed
- CI workflows updated to actions/checkout v7, actions/setup-python v7 and actions/cache v6.

### Added
- Workflow that rebuilds the project page from the README (always builds from the default branch; release events use the tag).
- README "In plain words" section (English).

### Fixed
- Pages generator line lengths.

## 0.3.3 - 2026-12-15

### Changed

- The OpenAPI document said version 0.3.0. It now says 0.3.3, the same as `pyproject.toml`.
- No other change. The code, the dependencies and the CI workflows do not change.

## 0.3.2 - 2026-12-14

### Changed

- CI: macOS 15 on arm64 moved from the push workflow to a weekly workflow (`.github/workflows/macos-arm-weekly.yml`, Mondays 06:00 UTC, also started by hand). GitHub cancelled the arm64 job on push for lack of runners, so runs showed as failed without a code error. macOS 15 on Intel stays in the push workflow.
- CI: macOS 26 on arm64 is no longer in the matrix. GitHub often had no free macOS arm64 runner and cancelled the job, so runs showed as failed without a code error. macOS 26 on arm64 passed on 2026-12-14 (see `docs/VERIFICATION.md`). macOS 15 on arm64 and macOS 15 on Intel stay in CI.

## 0.3.1 - 2026-12-14

### Changed

- CI: the smoke test now runs on Ubuntu 22.04, 24.04 and 26.04, Ubuntu 24.04 on arm64, Windows Server 2022 and 2025, macOS 15 and 26 on arm64, and macOS 15 on Intel. Before, it ran on one Ubuntu, one Windows and one macOS version.
- CI: the full test suite on PostgreSQL now runs on Ubuntu 24.04 on x86_64 and on arm64.
- CI: each job has a time limit (20 minutes for the smoke test, 30 minutes for the full test suite).
- Windows 11 on arm64 is not in CI. `psycopg[binary]` has no wheel for Windows on arm64, so the install fails.

### Verified

See `docs/VERIFICATION.md`, section "CI on more operating systems (2026-12-14)".

## 0.3.0 - 2026-12-14

### Added

- Project cash-flow model: tables `project_model` and `project_cash_line` (Alembic 0002), service `app/services/project_model.py` (NPV, IRR by bisection, payback with linear interpolation, scenarios), endpoints under `/api/projects` (JSON and CSV upload), a Projects view in the UI and tests. A calculation, no AI. Method: `docs/METHODOLOGY.md`, section 9.

## 0.2.2 - 2026-12-14

### Fixed

- Docker image: the command `verbatix-risk-mcp` was installed but could not start, because the image did not contain the MCP SDK. The image now installs the `mcp` extra. Found when the published linux/amd64 image was run on a separate x86_64 host.

### Verified

See `docs/VERIFICATION.md`, section "Image check on an x86_64 host (2026-12-14)".

## 0.2.1 - 2026-12-14

### Documentation

- README lists which platforms were verified and which were not.

## 0.2.0 - 2026-12-14

### Added

- MCP server (`verbatix_risk_mcp`, stdio, console script `verbatix-risk-mcp`, extra `[mcp]`) with ten tools over the REST API. It exposes no approval, delete, user or webhook operation.
- `docs/AI_PLATFORMS.md`: OpenAPI import and authentication, MCP configuration, and what the MCP server does not do.
- Workflow `.github/workflows/publish-image.yml`: multi-arch image (linux/amd64, linux/arm64) to `ghcr.io/obywans/verbatix-investment-risk` on version tags.
- `docker-compose.image.yml`: the same stack with the published image.
- CI job `portability`: lint and a database-free smoke test on Ubuntu, Windows and macOS.
- OpenAPI description and Bearer scheme description. `.gitattributes` with LF line endings.
- Tests for the MCP server against the real API and PostgreSQL (9 tests).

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
