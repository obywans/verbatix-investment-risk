"""MCP server tests: an in-memory MCP client talks to the real MCP server, which calls the real FastAPI app (ASGI) on the real PostgreSQL test database."""

import asyncio
import json

import httpx
import pytest
from mcp import Client

from app.main import app
from verbatix_risk_mcp.api import Api
from verbatix_risk_mcp.server import build_server

from .conftest import TEF

TOOLS = {"list_companies", "ingest_company", "get_company_analysis", "get_company_history", "run_scenario", "get_report", "list_alerts", "list_alert_rules", "macro_series", "ai_status"}
THRESH = {"name": "low current ratio", "metric": "current_ratio", "kind": "threshold", "operator": "lt", "threshold": 99, "severity": "high"}


def token(headers: dict) -> str:
    return headers["Authorization"].split(" ", 1)[1]


def run_tools(calls, **api_kw):
    """Run [(tool, args), ...] in one MCP session. Returns [(is_error, parsed)] where parsed is a dict, or the error text."""

    async def go():
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        api = Api(base_url="http://test", http=http, **api_kw)
        out = []
        async with Client(build_server(api)) as c:
            for name, args in calls:
                r = await c.call_tool(name, args)
                text = r.content[0].text
                out.append((r.is_error, text if r.is_error else json.loads(text)))
        await http.aclose()
        return out

    return asyncio.run(go())


def test_tool_list_is_exactly_the_safe_set(client):
    async def go():
        async with Client(build_server(Api(base_url="http://test", token="x"))) as c:
            return await c.list_tools()

    tools = asyncio.run(go()).tools
    assert {t.name for t in tools} == TOOLS
    assert all(t.description and t.input_schema["type"] == "object" for t in tools)
    names = " ".join(t.name for t in tools)
    for banned in ("approve", "delete", "user", "webhook", "acknowledge", "close", "ai_summary"):
        assert banned not in names
    ro = {t.name for t in tools if t.annotations and t.annotations.read_only_hint}
    assert ro == TOOLS - {"ingest_company", "run_scenario"}


def test_every_tool_works_end_to_end(client, analyst):
    t = token(analyst)
    client.post("/api/ingest/macro", json={"source": "ECB", "key": "EXR/M.USD.EUR.SP00.A"}, headers=analyst)
    client.post("/api/alert-rules", json=THRESH, headers=analyst)
    res = run_tools([("ingest_company", {"lei": TEF, "max_filings": 3})], token=t)
    assert not res[0][0] and res[0][1]["result"]["company_id"]
    cid = res[0][1]["result"]["company_id"]
    client.post("/api/evaluations", headers=analyst)
    out = run_tools(
        [
            ("list_companies", {}),
            ("get_company_analysis", {"company_id": cid}),
            ("get_company_history", {"company_id": cid}),
            ("run_scenario", {"company_id": cid, "revenue_change_pct": -10, "rate_shock_bp": 200}),
            ("get_report", {"company_id": cid}),
            ("list_alerts", {"status": "open"}),
            ("list_alert_rules", {}),
            ("macro_series", {}),
            ("ai_status", {}),
        ],
        token=t,
    )
    assert all(not e for e, _ in out), out
    lc, an, hist, sc, rep, al, rules, macro, ai = (o for _, o in out)
    assert lc["companies"][0]["id"] == cid
    assert an["label"] == "calculated" and 0 <= an["analysis"]["score"]["score"] <= 100 and an["analysis"]["ratios"]
    assert hist["label"] == "calculated" and len(hist["history"]["periods"]) == 3
    assert sc["label"] == "calculated" and sc["scenario"]["stressed"]["score"] is not None
    assert rep["format"] == "markdown" and "AI interpretation" in rep["report"] and rep["report"].startswith("#")
    assert isinstance(al["alerts"], list) and al["alerts"]
    assert rules["rules"][0]["name"] == "low current ratio" and "webhook_url" not in rules["rules"][0] and rules["rules"][0]["has_webhook"] is False
    assert macro["series"][0]["source"] == "ECB"
    assert ai["status"]["enabled"] is False and "AI interpretation" in ai["status"]["label"]


def test_auth_failures(client, analyst):
    (e1, m1), = run_tools([("list_companies", {})], token="not-a-token")
    assert e1 and "Authentication failed" in m1 and "not-a-token" not in m1
    (e2, m2), = run_tools([("list_companies", {})])
    assert e2 and "Not authenticated" in m2
    (e3, m3), = run_tools([("list_companies", {})], email="nobody@example.com", password="wrong-password-123")
    assert e3 and "Login failed" in m3 and "wrong-password-123" not in m3


def test_login_with_email_and_refresh_on_401(client, analyst):
    async def go():
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        api = Api(base_url="http://test", http=http, email="analyst@example.com", password="correct-horse-battery")
        assert (await api.json("GET", "/api/companies")) == []
        api._token = "expired"  # simulate an expired token
        assert (await api.json("GET", "/api/companies")) == []
        assert api._token != "expired"
        await http.aclose()

    asyncio.run(go())


def test_permission_failure_403(client, viewer):
    out = run_tools([("ingest_company", {"lei": TEF}), ("run_scenario", {"company_id": 1})], token=token(viewer))
    assert all(e and "Permission denied (403)" in m for e, m in out), out


def test_not_found_and_bad_input(client, analyst, tef):
    out = run_tools([("get_company_analysis", {"company_id": 99999}), ("get_report", {"company_id": 99999}), ("get_company_analysis", {"company_id": tef, "filing_id": 99999}), ("list_alerts", {"status": "bogus"})], token=token(analyst))
    assert out[0][0] and "Not found (404)" in out[0][1]
    assert out[1][0] and "Not found (404)" in out[1][1]
    assert out[2][0] and "Not found (404)" in out[2][1]
    assert out[3][0]  # schema validation rejects the value before any API call


def test_unreachable_api_message():
    async def go():
        api = Api(base_url="http://127.0.0.1:1", token="x")
        async with Client(build_server(api)) as c:
            return await c.call_tool("list_companies", {})

    r = asyncio.run(go())
    assert r.is_error and "Cannot reach the API" in r.content[0].text


@pytest.mark.parametrize("name", ["list_companies", "ai_status"])
def test_no_secret_in_output(client, analyst, name):
    (e, m), = run_tools([(name, {})], token=token(analyst))
    assert not e and token(analyst) not in json.dumps(m)
