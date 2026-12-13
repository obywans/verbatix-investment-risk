from tests.conftest import TEF


def test_ingest_company_stores_filings_facts_and_baseline(client, analyst, viewer):
    r = client.post("/api/ingest/company", json={"lei": TEF.lower(), "max_filings": 3}, headers=analyst)
    assert r.status_code == 201 and r.json()["name"] == "TELEFONICA SA" and r.json()["stored"] == ["2025-12-31", "2024-12-31", "2023-12-31"]
    cid = r.json()["company_id"]
    fil = client.get(f"/api/companies/{cid}/filings", headers=viewer).json()
    assert [f["period_end"] for f in fil] == ["2025-12-31", "2024-12-31", "2023-12-31"]
    assert all(f["source_url"].startswith("https://filings.xbrl.org/") and len(f["content_sha256"]) == 64 and f["accounting_standard"] == "IFRS" for f in fil)
    again = client.post("/api/ingest/company", json={"lei": TEF, "max_filings": 3}, headers=analyst).json()
    assert again["stored"] == [] and len(again["skipped_existing"]) == 3  # idempotent
    refreshed = client.post("/api/ingest/company", json={"lei": TEF, "max_filings": 1, "refresh": True}, headers=analyst).json()
    assert refreshed["stored"] == ["2025-12-31"]
    assert len(client.get("/api/companies", headers=viewer).json()) == 1


def test_ingest_errors(client, analyst):
    assert client.post("/api/ingest/company", json={"lei": "NOTALEI"}, headers=analyst).status_code == 422
    assert client.post("/api/ingest/company", json={"lei": "5493000000000000000X"}, headers=analyst).status_code == 404
    assert client.post("/api/ingest/company", json={"lei": TEF, "max_filings": 99}, headers=analyst).status_code == 422
    assert client.post("/api/ingest/company", json={"lei": TEF, "max_filings": 4}, headers=analyst).status_code == 502  # a 4th filing is not in the recorded fixtures
    runs = client.get("/api/ingestions", headers=analyst).json()
    assert [r["status"] for r in runs][:2] == ["error", "error"]


def test_company_patch_changes_altman_applicability(client, tef, analyst, viewer):
    a = client.get(f"/api/companies/{tef}/analysis", headers=viewer).json()
    assert a["ratios"]["altman_z"]["value"] is not None
    assert client.patch(f"/api/companies/{tef}", json={"sector_type": "financial"}, headers=viewer).status_code == 403
    assert client.patch(f"/api/companies/{tef}", json={"sector_type": "bank"}, headers=analyst).status_code == 422
    assert client.patch(f"/api/companies/{tef}", json={"sector_type": "financial"}, headers=analyst).status_code == 200
    a = client.get(f"/api/companies/{tef}/analysis", headers=viewer).json()
    assert a["ratios"]["altman_z"]["value"] is None and "not applicable" in a["ratios"]["altman_z"]["reason"]


def test_history_and_404s(client, tef, volvo, viewer, admin):
    h = client.get(f"/api/companies/{tef}/history", headers=viewer).json()
    assert h["periods"] == ["2023-12-31", "2024-12-31", "2025-12-31"] and len(h["score"]) == 3 and len(h["ratios"]["current_ratio"]["values"]) == 3
    assert client.get("/api/companies/9999", headers=viewer).status_code == 404
    assert client.get(f"/api/companies/{tef}/analysis?filing_id=9999", headers=viewer).status_code == 404
    other = client.get(f"/api/companies/{volvo}/filings", headers=viewer).json()[0]["id"]
    assert client.get(f"/api/companies/{tef}/analysis?filing_id={other}", headers=viewer).status_code == 404  # filing of another company
    assert client.delete(f"/api/companies/{tef}", headers=viewer).status_code == 403
    assert client.delete(f"/api/companies/{tef}", headers=admin).status_code == 204
    assert client.get(f"/api/companies/{tef}", headers=viewer).status_code == 404


def test_macro_ingest_and_observations(client, analyst, viewer):
    r = client.post("/api/ingest/macro", json={"source": "ECB", "key": "EXR/M.USD.EUR.SP00.A"}, headers=analyst)
    assert r.status_code == 200 and r.json()["observations"] > 100
    r = client.post("/api/ingest/macro", json={"source": "WORLDBANK", "country": "ES", "indicator": "FP.CPI.TOTL.ZG"}, headers=analyst)
    assert r.status_code == 200
    series = client.get("/api/macro/series", headers=viewer).json()
    assert {s["source"] for s in series} == {"ECB", "WORLDBANK"} and all(s["source_url"].startswith("https://") for s in series)
    ecb = next(s for s in series if s["source"] == "ECB")
    obs = client.get(f"/api/macro/series/{ecb['id']}/observations?limit=5", headers=viewer).json()
    assert len(obs["observations"]) == 5 and obs["observations"][-1]["date"] >= obs["observations"][0]["date"]
    n = ecb["observations"]
    client.post("/api/ingest/macro", json={"source": "ECB", "key": "EXR/M.USD.EUR.SP00.A"}, headers=analyst)
    assert next(s for s in client.get("/api/macro/series", headers=viewer).json() if s["source"] == "ECB")["observations"] == n  # upsert, no duplicates


def test_macro_errors_and_preset_partial_failure(client, analyst):
    assert client.post("/api/ingest/macro", json={"source": "ECB", "key": "EXR/M.XXX.EUR.SP00.A"}, headers=analyst).status_code == 404
    assert client.post("/api/ingest/macro", json={"source": "ECB"}, headers=analyst).status_code == 422
    assert client.post("/api/ingest/macro", json={}, headers=analyst).status_code == 422
    assert client.post("/api/ingest/macro", json={"source": "ECB", "key": "../../etc/passwd"}, headers=analyst).status_code == 422
    r = client.post("/api/ingest/macro", json={"preset": True}, headers=analyst)
    assert r.status_code == 200 and len(r.json()["series_ingested"]) == 6 and len(r.json()["failed"]) > 0  # fixtures cover only part of the preset
    assert client.get("/api/macro/series/9999/observations", headers=analyst).status_code == 404
