"""MCP server (stdio). Ten tools over the REST API. No approval, delete, user or webhook operation is exposed."""

import sys
from typing import Annotated, Any

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp_types import ToolAnnotations
except ImportError:  # pragma: no cover
    sys.exit("The MCP SDK 2.x is missing. Install it with: pip install 'verbatix-investment-risk[mcp]'")

from pydantic import Field

from verbatix_risk_mcp.api import Api, ApiError

CALC = "calculated"
CALC_NOTE = "Calculated from filed statements with documented formulas. This is not AI output."
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


def build_server(api: Api) -> MCPServer:
    mcp = MCPServer("verbatix-risk", instructions="Investment risk data from the Verbatix API. Calculated values and AI text are always labelled apart. Tools never approve or delete anything.")

    async def call(method: str, path: str, **kw: Any) -> Any:
        try:
            return await api.json(method, path, **kw)
        except ApiError as e:
            raise ToolError(str(e)) from None

    @mcp.tool(annotations=READ)
    async def list_companies() -> dict:
        """List the companies stored in the platform (id, name, LEI, country, sector type). Use the id in the other tools."""
        return {"label": "stored data", "companies": await call("GET", "/api/companies")}

    @mcp.tool(annotations=WRITE)
    async def ingest_company(
        lei: Annotated[str, Field(pattern=r"^[A-Za-z0-9]{20}$", description="20-character Legal Entity Identifier, e.g. 549300EEJH4FEPDBBR25")],
        max_filings: Annotated[int, Field(ge=1, le=10, description="Number of most recent annual filings to download")] = 4,
        refresh: Annotated[bool, Field(description="Download filings again even when stored")] = False,
    ) -> dict:
        """Download annual ESEF/IFRS filings for one LEI from filings.xbrl.org and store them. Needs the analyst or admin role.
        SLOW: the real download takes one to several minutes per company (10-25 MB per filing year). Returns the company id and ingestion counts."""
        r = await call("POST", "/api/ingest/company", json={"lei": lei, "max_filings": max_filings, "refresh": refresh}, timeout=900)
        return {"label": "ingestion result (source data stored with provenance)", "result": r}

    @mcp.tool(annotations=READ)
    async def get_company_analysis(
        company_id: Annotated[int, Field(description="Company id from list_companies")],
        filing_id: Annotated[int | None, Field(description="Filing id; default is the latest filing")] = None,
    ) -> dict:
        """Get 20 financial ratios and the 0-100 risk score with weights, sub-scores, missing data and confidence for one filing. All values are calculated."""
        r = await call("GET", f"/api/companies/{company_id}/analysis", params={"filing_id": filing_id} if filing_id else None)
        return {"label": CALC, "note": CALC_NOTE, "analysis": r}

    @mcp.tool(annotations=READ)
    async def get_company_history(company_id: Annotated[int, Field(description="Company id from list_companies")]) -> dict:
        """Get the risk score, rating and every ratio per filing period, oldest first. All values are calculated."""
        return {"label": CALC, "note": CALC_NOTE, "history": await call("GET", f"/api/companies/{company_id}/history")}

    @mcp.tool(annotations=WRITE)
    async def run_scenario(
        company_id: Annotated[int, Field(description="Company id from list_companies")],
        revenue_change_pct: Annotated[float, Field(ge=-100, le=500, description="Revenue change in percent (negative = fall)")] = 0.0,
        cost_offset_share: Annotated[float, Field(ge=0, le=1, description="Share of a revenue change absorbed by costs (0 = all costs fixed)")] = 0.0,
        rate_shock_bp: Annotated[float, Field(ge=-1000, le=2000, description="Parallel interest-rate move in basis points")] = 0.0,
        floating_debt_share: Annotated[float, Field(ge=0, le=1, description="Share of debt that reprices with rates")] = 1.0,
        fx_depreciation_pct: Annotated[float, Field(ge=-100, le=100, description="Depreciation of the reporting currency, percent")] = 0.0,
        foreign_debt_share: Annotated[float, Field(ge=0, le=1, description="Share of debt in foreign currency (analyst assumption)")] = 0.0,
        foreign_revenue_share: Annotated[float, Field(ge=0, le=1, description="Share of revenue in foreign currency (analyst assumption)")] = 0.0,
        tax_rate: Annotated[float, Field(ge=0, le=1, description="Tax shield on profit changes (0 = none)")] = 0.0,
        filing_id: Annotated[int | None, Field(description="Filing id; default is the latest filing")] = None,
    ) -> dict:
        """Run a stress scenario (revenue, rates, currency) on one filing and return base versus stressed score. Needs the analyst or admin role. Stores the run in the platform.
        The result is calculated, and the inputs are your assumptions."""
        body = {"revenue_change_pct": revenue_change_pct, "cost_offset_share": cost_offset_share, "rate_shock_bp": rate_shock_bp, "floating_debt_share": floating_debt_share,
                "fx_depreciation_pct": fx_depreciation_pct, "foreign_debt_share": foreign_debt_share, "foreign_revenue_share": foreign_revenue_share, "tax_rate": tax_rate}
        r = await call("POST", f"/api/companies/{company_id}/scenarios", json=body, params={"filing_id": filing_id} if filing_id else None)
        return {"label": CALC, "note": CALC_NOTE + " Scenario inputs are assumptions of the caller.", "scenario": r}

    @mcp.tool(annotations=READ)
    async def get_report(
        company_id: Annotated[int, Field(description="Company id from list_companies")],
        filing_id: Annotated[int | None, Field(description="Filing id; default is the latest filing")] = None,
    ) -> dict:
        """Get the evidence-based report as Markdown. Every figure carries concept, period, filing and source URL. Calculated sections come first.
        A stored AI interpretation, if any, sits in its own section labelled 'AI interpretation (not a calculation)'."""
        params = {"format": "markdown", **({"filing_id": filing_id} if filing_id else {})}
        try:
            text = (await api.request("GET", f"/api/companies/{company_id}/report", params=params)).text
        except ApiError as e:
            raise ToolError(str(e)) from None
        return {"label": "report: calculated sections, plus an AI section only where it says so", "format": "markdown", "report": text}

    @mcp.tool(annotations=READ)
    async def list_alerts(
        status: Annotated[str | None, Field(pattern="^(open|acknowledged|closed)$", description="Filter: open, acknowledged or closed")] = None,
        company_id: Annotated[int | None, Field(description="Filter by company id")] = None,
    ) -> dict:
        """List alerts (newest first, at most 500). Read only: this server cannot acknowledge or close alerts."""
        params = {k: v for k, v in (("status", status), ("company_id", company_id)) if v is not None}
        return {"label": CALC, "note": "Alerts come from rules applied to calculated values.", "alerts": await call("GET", "/api/alerts", params=params)}

    @mcp.tool(annotations=READ)
    async def list_alert_rules() -> dict:
        """List the alert rules (metric, operator, threshold, severity, active). Webhook URLs are replaced by a has_webhook flag."""
        rules = await call("GET", "/api/alert-rules")
        return {"label": "configuration", "rules": [{**{k: v for k, v in r.items() if k != "webhook_url"}, "has_webhook": bool(r.get("webhook_url"))} for r in rules]}

    @mcp.tool(annotations=READ)
    async def macro_series() -> dict:
        """List the stored macro series (ECB, World Bank) with unit, frequency, observation count, source URL and retrieval time."""
        return {"label": "source data (ECB, World Bank), stored with provenance", "series": await call("GET", "/api/macro/series")}

    @mcp.tool(annotations=READ)
    async def ai_status() -> dict:
        """Tell whether the optional AI interpretation is configured on the platform (provider, model). This server never generates AI text."""
        return {"label": "configuration", "status": await call("GET", "/api/ai/status")}

    return mcp


def main() -> None:
    build_server(Api()).run("stdio")


if __name__ == "__main__":
    main()
