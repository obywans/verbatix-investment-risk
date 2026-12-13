import pytest

from app.services.ratios import Item, compute_ratios
from app.services.scenarios import ScenarioParams, run_scenario
from app.services.scoring import analyze, subscore
from tests.conftest import TEF, VOLVO  # noqa: F401


def items(**kw) -> dict[str, Item]:
    return {k: Item(k, float(v), ["ifrs-full:" + k]) for k, v in kw.items()}


def test_real_telefonica_fy2024_ratios_match_hand_calculation(client, tef, analyst):
    """Inputs are the figures printed in the FY2024 filing (EUR millions): see docs/VERIFICATION.md."""
    r = client.get(f"/api/companies/{tef}/analysis", headers=analyst).json()
    assert r["period_end"] == "2025-12-31"  # latest ingested filing is FY2025; pick FY2024 explicitly
    fy24 = next(f for f in client.get(f"/api/companies/{tef}/filings", headers=analyst).json() if f["period_end"] == "2024-12-31")
    a = client.get(f"/api/companies/{tef}/analysis?filing_id={fy24['id']}", headers=analyst).json()
    v = {k: x["value"] for k, x in a["ratios"].items()}
    assert v["current_ratio"] == pytest.approx(22369 / 25734)
    assert v["equity_ratio"] == pytest.approx(22749 / 100502 * 100)
    assert v["operating_margin"] == pytest.approx(2395 / 41315 * 100)
    assert v["interest_coverage"] == pytest.approx(2395 / 2998)
    debt = 5590 + 33192 + 2226 + 6077
    assert a["items"]["debt"]["value"] == debt * 1e6
    assert v["net_debt_to_ebitda"] == pytest.approx((debt - 8062) / (2395 + 8799))
    assert v["net_margin"] == pytest.approx(209 / 41315 * 100)
    assert a["items"]["total_liabilities"]["derived"].startswith("Assets - Equity")
    assert a["ratios"]["interest_coverage"]["note"].startswith("interest expense is approximated by FinanceCosts")
    assert v["gross_margin"] is None and "missing inputs" in a["ratios"]["gross_margin"]["reason"]


def test_real_volvo_has_no_debt_so_leverage_is_missing_and_confidence_drops(client, volvo, analyst):
    fy24 = next(f for f in client.get(f"/api/companies/{volvo}/filings", headers=analyst).json() if f["period_end"] == "2024-12-31")
    a = client.get(f"/api/companies/{volvo}/analysis?filing_id={fy24['id']}", headers=analyst).json()
    assert a["ratios"]["debt_to_equity"]["value"] is None
    miss = {m["key"] for m in a["score"]["missing"]}
    assert {"debt_to_equity", "net_debt_to_ebitda"} <= miss
    assert a["score"]["confidence"] == pytest.approx(0.75)
    assert a["score"]["score"] is not None
    assert a["period_end"] == "2024-12-31" and a["ratios"]["interest_coverage"]["value"] == pytest.approx(66611 / 1592)  # InterestExpense is tagged by Volvo


def test_edge_cases_zero_and_negative_denominators():
    r = compute_ratios(items(current_assets=100, current_liabilities=0, equity=-50, debt=300, total_assets=500, cash=10, ebit=-5, interest_expense=0))
    assert r["current_ratio"].value is None and "zero or negative" in r["current_ratio"].reason
    assert r["debt_to_equity"].value is None and r["debt_to_equity"].extreme == "worst"
    assert r["interest_coverage"].value is None  # no interest expense: undefined, not infinite


def test_negative_ebitda_with_net_debt_is_worst_case():
    r = compute_ratios(items(operating_profit=-10, depreciation_amortisation=2, debt=100, cash=10))
    assert r["net_debt_to_ebitda"].value is None and r["net_debt_to_ebitda"].extreme == "worst"
    _, s = analyze(items(operating_profit=-10, depreciation_amortisation=2, debt=100, cash=10, equity=50, total_assets=300))
    assert any(m["key"] == "net_debt_to_ebitda" and m["subscore"] == 100 for m in s["metrics"])


def test_altman_skipped_for_financials_and_computed_otherwise():
    base = items(current_assets=200, current_liabilities=100, total_assets=1000, retained_earnings=300, operating_profit=100, equity=400, total_liabilities=600, revenue=800)
    assert compute_ratios(base, "financial")["altman_z"].reason == "not applicable to financial companies"
    z = compute_ratios(base)["altman_z"]
    x1, x2, x3, x4, x5 = 0.1, 0.3, 0.1, 400 / 600, 0.8
    assert z.value == pytest.approx(0.717 * x1 + 0.847 * x2 + 3.107 * x3 + 0.420 * x4 + 0.998 * x5)
    assert z.detail["zone"] == "grey"


def test_subscore_is_linear_and_clamped_in_both_directions():
    assert subscore(1.5, 1.5, 0.8) == 0 and subscore(0.8, 1.5, 0.8) == 100 and subscore(2.5, 1.5, 0.8) == 0 and subscore(0.1, 1.5, 0.8) == 100
    assert subscore(1.15, 1.5, 0.8) == 50
    assert subscore(30, 8.0, 1.5) == 0 and subscore(1.0, 8.0, 1.5) == 100  # lower-is-worse direction


def test_too_little_data_gives_no_score():
    _, s = analyze(items(current_assets=100, current_liabilities=80))
    assert s["score"] is None and s["rating"] == "insufficient_data" and s["confidence"] < 0.3
    assert "no score issued" in s["explanation"][0]


def test_scenario_revenue_shock_math():
    base = items(revenue=1000, operating_profit=100, profit_before_tax=90, net_income=70, equity=500, total_assets=1000, cash=100, current_assets=400,
                 current_liabilities=300, interest_expense=10, debt=200, retained_earnings=200, total_liabilities=500)
    res = run_scenario(base, "non_financial", ScenarioParams(revenue_change_pct=-10))
    assert res["base"]["ratios"]["operating_margin"] == pytest.approx(10.0)
    assert res["stressed"]["ratios"]["operating_margin"] == pytest.approx(0 / 900 * 100)  # all costs fixed: profit falls by 100
    assert res["stressed"]["ratios"]["interest_coverage"] == pytest.approx(0.0)
    assert res["stressed"]["ratios"]["equity_ratio"] == pytest.approx(400 / 900 * 100)  # equity and assets both fall by the lost profit
    res2 = run_scenario(base, "non_financial", ScenarioParams(revenue_change_pct=-10, cost_offset_share=0.5))
    assert res2["stressed"]["ratios"]["operating_margin"] == pytest.approx(50 / 900 * 100)


def test_scenario_rate_shock_and_missing_debt():
    base = items(revenue=1000, operating_profit=100, interest_expense=10, debt=200, equity=500, total_assets=1000, cash=50)
    res = run_scenario(base, "non_financial", ScenarioParams(rate_shock_bp=200, floating_debt_share=0.5))
    assert res["stressed"]["ratios"]["interest_coverage"] == pytest.approx(100 / (10 + 200 * 0.5 * 0.02))
    nodebt = items(revenue=1000, operating_profit=100, interest_expense=10)
    res = run_scenario(nodebt, "non_financial", ScenarioParams(rate_shock_bp=200))
    assert res["applied"] == [] and "debt is not reported" in res["not_computable"][0]
    assert res["stressed"]["ratios"]["interest_coverage"] == pytest.approx(10.0)


def test_scenario_fx_needs_declared_exposure_and_moves_debt():
    base = items(revenue=1000, operating_profit=100, interest_expense=10, debt=200, equity=500, total_assets=1000, cash=50, ebit=100, depreciation_amortisation=0)
    res = run_scenario(base, "non_financial", ScenarioParams(fx_depreciation_pct=10))
    assert "no foreign-currency exposure" in res["not_computable"][0] and res["score_delta"] == 0
    res = run_scenario(base, "non_financial", ScenarioParams(fx_depreciation_pct=10, foreign_debt_share=0.5))
    assert res["stressed"]["ratios"]["debt_to_equity"] == pytest.approx(210 / 490)  # debt +10, equity -10 (revaluation loss)


def test_scenario_api_persists_and_validates(client, tef, analyst, viewer):
    body = {"revenue_change_pct": -10, "rate_shock_bp": 200, "floating_debt_share": 0.5}
    assert client.post(f"/api/companies/{tef}/scenarios", json=body, headers=viewer).status_code == 403
    r = client.post(f"/api/companies/{tef}/scenarios", json=body, headers=analyst)
    assert r.status_code == 201 and r.json()["stressed"]["score"] >= r.json()["base"]["score"] and len(r.json()["applied"]) == 2
    assert len(client.get(f"/api/companies/{tef}/scenarios", headers=viewer).json()) == 1
    assert client.post(f"/api/companies/{tef}/scenarios", json={"revenue_change_pct": -500}, headers=analyst).status_code == 422
    assert client.post("/api/companies/999/scenarios", json=body, headers=analyst).status_code == 404
