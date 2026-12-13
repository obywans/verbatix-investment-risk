"""Database-free smoke test for the portability CI job: import the app, build the OpenAPI document, list the MCP tools."""

import asyncio
import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://smoke:smoke@localhost:5432/smoke")  # never connected
os.environ.setdefault("SECRET_KEY", "smoke-test-secret-key-0123456789abcdef0123")

from mcp import Client

from app.main import app
from verbatix_risk_mcp.api import Api
from verbatix_risk_mcp.server import build_server

spec = app.openapi()
assert spec["info"]["title"] and spec["info"]["version"] and spec["paths"], "OpenAPI document is incomplete"
print("openapi ok:", spec["info"]["version"], len(spec["paths"]), "paths")


async def tools() -> list[str]:
    async with Client(build_server(Api(base_url="http://localhost:1", token="x"))) as c:
        return sorted(t.name for t in (await c.list_tools()).tools)


names = asyncio.run(tools())
assert len(names) == 10, names
print("mcp tools ok:", ", ".join(names))
