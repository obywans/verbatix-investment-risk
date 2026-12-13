import httpx
import pytest

from app.config import get_settings
from app.services import ai


def test_report_html_separates_calculated_from_ai_and_cites_sources(client, tef, analyst, viewer):
    client.post("/api/ingest/macro", json={"source": "ECB", "key": "FM/B.U2.EUR.4F.KR.MRR_FR.LEV"}, headers=analyst)
    client.post(f"/api/companies/{tef}/scenarios", json={"revenue_change_pct": -5}, headers=analyst)
    r = client.get(f"/api/companies/{tef}/report", headers=viewer)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    h = r.text
    assert h.count("class='calc'") == 1 and h.count("class='ai'") == 1 and h.index("class='calc'") < h.index("class='ai'")
    assert "Calculated" in h and "AI interpretation (not a calculation)" in h
    assert "No AI interpretation stored" in h
    assert "https://filings.xbrl.org/549300EEJH4FEPDBBR25/2025-12-31/" in h and "549300EEJH4FEPDBBR25-2025-12-31-ESEF-ES-0" in h
    assert "SHA-256" in h and "FinanceCosts" in h and "Assets - Equity" in h and "Macro context" in h and "data-api.ecb.europa.eu" in h and "Latest stress scenario" in h
    calc_part = h[: h.index("class='ai'")]
    assert "AI interpretation" not in calc_part.replace("AI interpretation (not a calculation)", "")  # no AI text leaks into the calculated block
    m = client.get(f"/api/companies/{tef}/report?format=markdown", headers=viewer)
    assert m.headers["content-type"].startswith("text/markdown") and "[Calculated]" in m.text and "[AI interpretation (not a calculation)]" in m.text
    assert client.get(f"/api/companies/{tef}/report?format=pdf", headers=viewer).status_code == 422
    assert client.get("/api/companies/999/report", headers=viewer).status_code == 404
    assert client.get(f"/api/companies/{tef}/report").status_code == 401


def test_report_escapes_html_in_company_data(client, tef, analyst, viewer):
    from app.db import SessionLocal
    from app.models import Company

    with SessionLocal() as db:
        db.get(Company, tef).name = "<script>alert(1)</script>"
        db.commit()
    assert "<script>alert(1)" not in client.get(f"/api/companies/{tef}/report", headers=viewer).text


def test_ai_disabled_is_explicit(client, tef, analyst, viewer):
    st = client.get("/api/ai/status", headers=viewer).json()
    assert st["enabled"] is False and "No provider configured" in st["reason"] and st["label"] == "AI interpretation (not a calculation)"
    r = client.post(f"/api/companies/{tef}/ai-summary", headers=analyst)
    assert r.status_code == 503 and "disabled" in r.json()["detail"]
    assert client.post(f"/api/companies/{tef}/ai-summary", headers=viewer).status_code == 403
    assert client.get(f"/api/companies/{tef}/ai-summary", headers=viewer).status_code == 404


@pytest.fixture
def anthropic_settings(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setenv("ANTHROPIC_MODEL", "test-model")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_ai_summary_uses_only_calculated_values_and_is_labelled(client, tef, analyst, viewer, anthropic_settings, monkeypatch):
    """The provider is a mock transport: this checks request shape, storage and labelling, not model quality (see docs/VERIFICATION.md)."""
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        import json

        seen["body"], seen["key"] = json.loads(req.content), req.headers["x-api-key"]
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Leverage is high."}]})

    real = ai.summarize
    monkeypatch.setattr("app.routers.companies.ai.summarize", lambda a, n: real(a, n, transport=httpx.MockTransport(handler)))
    r = client.post(f"/api/companies/{tef}/ai-summary", headers=analyst)
    assert r.status_code == 201 and r.json()["label"] == "AI interpretation (not a calculation)" and r.json()["provider"] == "anthropic"
    assert seen["key"] == "test-key-not-real" and "Do not give investment advice" in seen["body"]["system"]
    assert '"current_ratio"' in seen["body"]["messages"][0]["content"] and "ifrs-full" not in seen["body"]["messages"][0]["content"]
    h = client.get(f"/api/companies/{tef}/report", headers=viewer).text
    assert "Leverage is high." in h[h.index("class='ai'"):] and "Leverage is high." not in h[: h.index("class='ai'")]


def test_ai_provider_failure_is_503(client, tef, analyst, anthropic_settings, monkeypatch):
    real = ai.summarize
    monkeypatch.setattr("app.routers.companies.ai.summarize", lambda a, n: real(a, n, transport=httpx.MockTransport(lambda r: httpx.Response(401, json={}))))
    assert client.post(f"/api/companies/{tef}/ai-summary", headers=analyst).status_code == 503
