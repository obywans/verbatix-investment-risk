"""Project cash-flow model. Expected values are computed by hand in the comments, then checked against the code."""
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.db import engine
from app.services.project_model import ProjectScenario, evaluate, irr, net_flows, npv, payback_years
from tests.conftest import ROOT

CSV_A = (Path(__file__).parent / "fixtures" / "projects" / "example_project_a.csv").read_bytes()
HDR = "period,category,label,amount\n"


def test_irr_and_npv_two_periods():
    # flows [-100, 110]: -100 + 110/(1+r) = 0 gives r = 10%. NPV at 10% = -100 + 110/1.1 = 0.
    assert irr([-100, 110])[0] == pytest.approx(0.10, abs=1e-9)
    assert npv(0.10, [-100, 110]) == pytest.approx(0, abs=1e-9)


def test_npv_known_value_and_t0_not_discounted():
    # flows [-100, 60, 60] at 10%: -100 + 60/1.1 + 60/1.21 = -100 + 54.545454 + 49.586777 = 4.132231
    assert npv(0.10, [-100, 60, 60]) == pytest.approx(4.132231, abs=1e-6)
    assert npv(0.10, [-100]) == -100  # t=0 undiscounted


def test_irr_no_sign_change_returns_null_with_reason():
    v, why = irr([-100, -5, -1])
    assert v is None and "never change sign" in why
    v, why = irr([100, 5])
    assert v is None and why


def test_payback_interpolation():
    # [-100, 60, 60]: cumulative -100, -40, +20. Recovered in period 2 after 40/60 of it: 1 + 40/60 = 1.666667
    assert payback_years([-100, 60, 60]) == pytest.approx(1.666667, abs=1e-6)
    assert payback_years([-100, 110]) == pytest.approx(100 / 110, abs=1e-6)
    assert payback_years([-100, 10, 10]) is None  # never recovered


def test_net_flow_sums_lines_and_fills_gaps():
    assert net_flows([(0, "capex", -100), (0, "other", 10), (2, "revenue", 50)]) == [-90, 0, 50]


def test_scenario_revenue_plus_10_percent():
    # revenue 110 at t=1 becomes 121. Flows [-100, 121]: NPV at 10% = -100 + 121/1.1 = 10; IRR = 21%.
    lines = [(0, "capex", -100.0), (1, "revenue", 110.0)]
    base = evaluate(lines, 0.10, "EUR")
    sc = evaluate(lines, 0.10, "EUR", ProjectScenario(revenue_pct=10))
    assert base["npv"] == pytest.approx(0, abs=1e-6) and base["irr"] == pytest.approx(0.10, abs=1e-6)
    assert sc["npv"] == pytest.approx(10, abs=1e-4) and sc["irr"] == pytest.approx(0.21, abs=1e-6)
    assert sc["scenario_applied"] == {"revenue_pct": 10} and base["scenario_applied"] == {}
    assert sc["total_outflow_t0"] == -100
    # capex +50% makes the t=0 outflow -150; discount override 0 gives NPV = -150 + 110
    s2 = evaluate(lines, 0.10, "EUR", ProjectScenario(capex_pct=50, discount_rate=0))
    assert s2["total_outflow_t0"] == -150 and s2["npv"] == pytest.approx(-40) and s2["inputs"]["discount_rate"] == 0


def _create(client, headers, lines=None, rate=0.10):
    r = client.post("/api/projects", json={"name": "Example Project A", "currency": "eur", "discount_rate": rate, "lines": lines or []}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _csv(client, headers, pid, data):
    return client.post(f"/api/projects/{pid}/lines/csv", content=data, headers={**headers, "Content-Type": "text/csv"})


def test_csv_upload_and_evaluate(client, analyst, viewer):
    p = _create(client, analyst)
    assert p["currency"] == "EUR" and p["line_count"] == 0
    r = _csv(client, analyst, p["id"], CSV_A)
    assert r.status_code == 200 and r.json()["line_count"] == 11
    # Example A net flows: t0 -1100, t1 600-250=350, t2 700-260-40=400, t3 750-270-50+300=730
    # NPV at 10% = -1100 + 350/1.1 + 400/1.21 + 730/1.331 = -1100 + 318.1818 + 330.5785 + 548.4598 = 97.2201
    ev = client.post(f"/api/projects/{p['id']}/evaluate", json={"revenue_pct": 10}, headers=viewer).json()
    assert [f["net_cash_flow"] for f in ev["base"]["flows"]] == [-1100, 350, 400, 730]
    assert ev["base"]["npv"] == pytest.approx(97.2201, abs=1e-3) and ev["base"]["total_outflow_t0"] == -1100
    assert ev["base"]["payback_years"] == pytest.approx(2 + 350 / 730, abs=1e-5)  # cumulative -1100, -750, -350, +380
    assert ev["scenario"]["npv"] > ev["base"]["npv"] and ev["scenario"]["scenario_applied"] == {"revenue_pct": 10}
    assert client.post(f"/api/projects/{p['id']}/evaluate", json={}, headers=viewer).json()["scenario"]["npv"] == ev["base"]["npv"]
    assert client.get("/api/projects", headers=viewer).json()[0]["line_count"] == 11
    assert len(client.get(f"/api/projects/{p['id']}", headers=viewer).json()["lines"]) == 11
    assert client.delete(f"/api/projects/{p['id']}", headers=analyst).status_code == 204
    assert client.get(f"/api/projects/{p['id']}", headers=viewer).status_code == 404


@pytest.mark.parametrize("data,expect", [
    ("period,type,label,amount\n0,capex,x,-1\n", "columns must be exactly"),
    (HDR + "0,capex,x,-1\n1,gifts,x,5\n", "row 3: category"),
    (HDR + "0,capex,x,-1\n1,revenue,x,12abc\n", "row 3: amount"),
    (HDR + "-1,revenue,x,5\n", "row 2: period"),
    (HDR + "1,revenue,x,NaN\n", "row 2: amount"),
    (HDR, "no data rows"),
])
def test_csv_rejects_bad_input_and_stores_nothing(client, analyst, data, expect):
    p = _create(client, analyst, [{"period": 0, "category": "capex", "label": "keep", "amount": -1}])
    r = _csv(client, analyst, p["id"], data.encode())
    assert r.status_code == 422 and expect in r.json()["detail"]
    assert client.get(f"/api/projects/{p['id']}", headers=analyst).json()["line_count"] == 1  # old lines kept


def test_csv_too_large(client, analyst):
    p = _create(client, analyst)
    assert _csv(client, analyst, p["id"], b"x" * 1_000_001).status_code == 413


def test_json_validation(client, analyst):
    bad = {"name": "Example Project A", "currency": "EUR", "discount_rate": 0.1, "lines": [{"period": 0, "category": "gifts", "label": "x", "amount": 1}]}
    assert client.post("/api/projects", json=bad, headers=analyst).status_code == 422
    assert client.post("/api/projects", json={**bad, "lines": [], "discount_rate": 5}, headers=analyst).status_code == 422


def test_auth_and_roles(client, analyst, viewer):
    body = {"name": "Example Project A", "currency": "EUR", "discount_rate": 0.1}
    assert client.get("/api/projects").status_code == 401
    assert client.post("/api/projects", json=body).status_code == 401
    assert client.post("/api/projects", json=body, headers=viewer).status_code == 403
    pid = _create(client, analyst)["id"]
    assert _csv(client, viewer, pid, CSV_A).status_code == 403
    assert client.delete(f"/api/projects/{pid}", headers=viewer).status_code == 403
    assert client.post(f"/api/projects/{pid}/evaluate", json={}).status_code == 401
    assert client.post(f"/api/projects/{pid}/evaluate", json={}, headers=viewer).status_code == 200
    assert client.post("/api/projects/9999/evaluate", json={}, headers=viewer).status_code == 404


def test_migration_upgrade_downgrade_upgrade():
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    has = lambda: {"project_model", "project_cash_line"} <= set(inspect(engine).get_table_names())  # noqa: E731
    assert has()
    command.downgrade(cfg, "0001")
    assert not (set(inspect(engine).get_table_names()) & {"project_model", "project_cash_line"})
    command.upgrade(cfg, "head")
    assert has()
    with engine.connect() as c:
        assert c.execute(text("select version_num from alembic_version")).scalar() == "0002"
