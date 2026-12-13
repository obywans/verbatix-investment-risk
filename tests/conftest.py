import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5434/vir_test")
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = ""  # never read a developer's .env
os.environ["ANTHROPIC_API_KEY"] = os.environ["ANTHROPIC_MODEL"] = os.environ["OLLAMA_URL"] = os.environ["OLLAMA_MODEL"] = ""
os.environ["ALERT_WEBHOOK_URL"] = ""
os.environ["EVALUATION_INTERVAL_SECONDS"] = "0"
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only-0123456789abcdef")

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal, engine
from app.main import app
from app.models import Base, User
from app.routers.alerts import get_webhook_client
from app.routers.companies import get_filings_client
from app.routers.macro import get_macro_client
from app.security import create_token, hash_password
from app.services import filings as fsvc
from app.services import macro as msvc

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent
TEF, VOLVO = "549300EEJH4FEPDBBR25", "549300HGV012CNC8JD22"


@pytest.fixture(scope="session", autouse=True)
def migrated():
    """Build the schema through the real Alembic migrations, not create_all."""
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def clean():
    yield
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(text(f"truncate {names} restart identity cascade"))


def filings_transport() -> httpx.MockTransport:
    """Serves REAL filings.xbrl.org responses recorded under tests/fixtures/xbrl (xBRL-JSON trimmed to used facts); anything else is a 404."""
    def handler(req: httpx.Request) -> httpx.Response:
        parts = req.url.path.strip("/").split("/")
        if parts[:2] == ["api", "entities"] and len(parts) in (3, 4):
            f = FIX / "xbrl" / parts[2] / ("filings.json" if len(parts) == 4 else "entity.json")
        elif len(parts) > 1 and (FIX / "xbrl" / parts[0] / parts[-1]).is_file():
            f = FIX / "xbrl" / parts[0] / parts[-1]
        else:
            return httpx.Response(404, json={"errors": [{"status": "404"}]})
        if not f.exists():
            return httpx.Response(404, json={"errors": [{"status": "404"}]})
        return httpx.Response(200, content=f.read_bytes())
    return httpx.MockTransport(handler)


def macro_transport() -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if "/service/data/" in p:
            f = FIX / "ecb" / (p.split("/service/data/")[1].replace("/", "__") + ".csv")
        elif "/country/" in p:
            parts = p.split("/")
            f = FIX / "worldbank" / f"{parts[parts.index('country') + 1]}__{parts[-1]}.json"
        else:
            return httpx.Response(404)
        return httpx.Response(200, content=f.read_bytes()) if f.exists() else httpx.Response(404, text="No results")
    return httpx.MockTransport(handler)


@pytest.fixture
def webhook_calls():
    return []


@pytest.fixture
def client(webhook_calls):
    def hook(req: httpx.Request) -> httpx.Response:
        import json

        webhook_calls.append({"url": str(req.url), "json": json.loads(req.content)})
        return httpx.Response(500 if "fail" in str(req.url) else 200)

    app.dependency_overrides[get_filings_client] = lambda: fsvc.make_client(filings_transport())
    app.dependency_overrides[get_macro_client] = lambda: msvc.make_client(macro_transport())
    app.dependency_overrides[get_webhook_client] = lambda: httpx.Client(transport=httpx.MockTransport(hook))
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _user(role: str) -> dict:
    with SessionLocal() as db:
        u = User(email=f"{role}@example.com", password_hash=hash_password("correct-horse-battery"), role=role)
        db.add(u)
        db.commit()
        return {"Authorization": "Bearer " + create_token(u.id, u.role)}


@pytest.fixture
def admin():
    return _user("admin")


@pytest.fixture
def analyst():
    return _user("analyst")


@pytest.fixture
def viewer():
    return _user("viewer")


@pytest.fixture
def tef(client, analyst):
    """Telefonica ingested from recorded real filings (FY2023-FY2025). Returns the company id."""
    r = client.post("/api/ingest/company", json={"lei": TEF, "max_filings": 3}, headers=analyst)
    assert r.status_code == 201, r.text
    return r.json()["company_id"]


@pytest.fixture
def volvo(client, analyst):
    r = client.post("/api/ingest/company", json={"lei": VOLVO, "max_filings": 3}, headers=analyst)
    assert r.status_code == 201, r.text
    return r.json()["company_id"]
