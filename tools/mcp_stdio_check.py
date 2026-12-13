"""Real end-to-end check: start the console script over stdio, then run initialize, list_tools and tool calls against a live API.

Usage: VERBATIX_API_URL=... VERBATIX_API_EMAIL=... VERBATIX_API_PASSWORD=... python tools/mcp_stdio_check.py [LEI]
The LEI call downloads real filings (slow). Output is trimmed; no token or password is printed.
"""

import asyncio
import json
import os
import shutil
import sys

from mcp import Client, StdioServerParameters

LEI = sys.argv[1] if len(sys.argv) > 1 else "549300EEJH4FEPDBBR25"  # Telefonica


def show(name: str, r, keys: str = "") -> dict | None:
    if r.is_error:
        print(f"{name}: ERROR {r.content[0].text}")
        return None
    d = json.loads(r.content[0].text)
    print(f"{name}: ok, label={d.get('label')!r} {keys}")
    return d


async def main() -> None:
    bindir = os.path.dirname(sys.executable)  # the console script sits next to the interpreter of this environment
    cmd = shutil.which("verbatix-risk-mcp", path=bindir + os.pathsep + os.environ.get("PATH", "")) or "verbatix-risk-mcp"
    env = {k: v for k, v in os.environ.items() if k.startswith("VERBATIX_") or k in ("PATH", "SYSTEMROOT", "HOME")}
    async with Client(StdioServerParameters(command=cmd, env=env)) as c:
        print("initialize: ok, server =", c.server_info.name if hasattr(c, "server_info") and c.server_info else "(connected)")
        tools = (await c.list_tools()).tools
        print("list_tools:", len(tools), "->", ", ".join(sorted(t.name for t in tools)))
        d = show("ai_status", await c.call_tool("ai_status", {}))
        print("  ai_status.status =", d and d["status"])
        d = show("macro_series", await c.call_tool("macro_series", {}))
        print("  macro series stored:", d and len(d["series"]))
        print("ingest_company: calling the real filings.xbrl.org source for", LEI, "(slow)")
        d = show("ingest_company", await c.call_tool("ingest_company", {"lei": LEI, "max_filings": 1}))
        d = show("list_companies", await c.call_tool("list_companies", {}))
        cid = d["companies"][0]["id"]
        print("  companies:", [(x["id"], x["name"]) for x in d["companies"]])
        d = show("get_company_analysis", await c.call_tool("get_company_analysis", {"company_id": cid}))
        sc = d["analysis"]["score"]
        print("  score", sc["score"], "rating", sc["rating"], "confidence", sc["confidence"], "period", d["analysis"]["period_end"])
        d = show("run_scenario", await c.call_tool("run_scenario", {"company_id": cid, "revenue_change_pct": -15, "rate_shock_bp": 200}))
        print("  base", d["scenario"]["base"]["score"], "stressed", d["scenario"]["stressed"]["score"], "delta", d["scenario"]["score_delta"])
        d = show("get_report", await c.call_tool("get_report", {"company_id": cid}))
        print("  report chars:", len(d["report"]), "| first line:", d["report"].splitlines()[0])
        show("get_company_history", await c.call_tool("get_company_history", {"company_id": cid}))
        show("list_alerts", await c.call_tool("list_alerts", {}))
        show("list_alert_rules", await c.call_tool("list_alert_rules", {}))
        r = await c.call_tool("get_company_analysis", {"company_id": 999999})
        print("not-found case: is_error =", r.is_error, "|", r.content[0].text)


asyncio.run(main())
