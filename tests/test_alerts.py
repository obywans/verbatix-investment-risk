import asyncio

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Alert, EvaluationRun
from app.services import alerts as asvc

THRESH = {"name": "High risk score", "metric": "score", "kind": "threshold", "operator": "gt", "threshold": 50, "severity": "high"}


def test_rule_validation(client, analyst, viewer, tef):
    assert client.post("/api/alert-rules", json=THRESH, headers=viewer).status_code == 403
    for bad in (
        {**THRESH, "metric": "nonsense"},
        {**THRESH, "operator": "up"},
        {**THRESH, "kind": "change", "operator": "sideways", "change_mode": "absolute"},
        {**THRESH, "kind": "change", "operator": "up"},  # change_mode missing
        {**THRESH, "threshold": "NaN"},
        {**THRESH, "severity": "apocalyptic"},
        {**THRESH, "webhook_url": "ftp://x"},
    ):
        assert client.post("/api/alert-rules", json=bad, headers=analyst).status_code == 422, bad
    assert client.post("/api/alert-rules", json={**THRESH, "company_id": 9999}, headers=analyst).status_code == 404
    assert client.post("/api/alert-rules", json={**THRESH, "webhook_url": "http://hook.test/x"}, headers=analyst).status_code == 403  # only admins pick webhook targets
    assert client.post("/api/alert-rules", json=THRESH, headers=analyst).status_code == 201


def test_threshold_alert_is_opened_once_and_has_lifecycle(client, tef, analyst, viewer):
    client.post("/api/alert-rules", json=THRESH, headers=analyst)
    first = client.post("/api/evaluations", headers=analyst).json()
    assert first["companies_evaluated"] == 1 and first["alerts_opened"] == 1 and first["trigger"] == "manual"
    second = client.post("/api/evaluations", headers=analyst).json()
    assert second["alerts_opened"] == 0  # same rule, company and period: no duplicate
    al = client.get("/api/alerts", headers=viewer).json()
    assert len(al) == 1 and al[0]["status"] == "open" and al[0]["metric"] == "score" and al[0]["value"] > 50 and "TELEFONICA" in al[0]["message"]
    aid = al[0]["id"]
    assert client.patch(f"/api/alerts/{aid}", json={"status": "acknowledged"}, headers=viewer).status_code == 403
    assert client.patch(f"/api/alerts/{aid}", json={"status": "acknowledged"}, headers=analyst).json()["status"] == "acknowledged"
    assert client.patch(f"/api/alerts/{aid}", json={"status": "acknowledged"}, headers=analyst).status_code == 409
    assert client.patch(f"/api/alerts/{aid}", json={"status": "closed"}, headers=analyst).json()["closed_at"] is not None
    assert client.patch(f"/api/alerts/{aid}", json={"status": "acknowledged"}, headers=analyst).status_code == 409
    assert client.patch(f"/api/alerts/{aid}", json={"status": "open"}, headers=analyst).status_code == 422
    assert client.patch("/api/alerts/9999", json={"status": "closed"}, headers=analyst).status_code == 404
    client.post("/api/evaluations", headers=analyst)
    assert len(client.get("/api/alerts", headers=viewer).json()) == 1  # a closed alert is not reopened for the same period
    assert client.get("/api/alerts?status=bogus", headers=viewer).status_code == 422
    assert len(client.get("/api/evaluations", headers=viewer).json()) == 3


def test_no_alert_when_condition_is_false(client, tef, analyst):
    client.post("/api/alert-rules", json={**THRESH, "threshold": 99}, headers=analyst)
    assert client.post("/api/evaluations", headers=analyst).json()["alerts_opened"] == 0


def test_change_rule_compares_with_previous_filing(client, tef, analyst, viewer):
    # Telefonica score moves 78.39 -> 83.28 between FY2024 and FY2025
    rule = {"name": "score jump", "metric": "score", "kind": "change", "operator": "up", "threshold": 3, "change_mode": "absolute"}
    client.post("/api/alert-rules", json=rule, headers=analyst)
    client.post("/api/alert-rules", json={**rule, "name": "too big", "threshold": 10}, headers=analyst)
    client.post("/api/alert-rules", json={**rule, "name": "pct", "metric": "interest_coverage", "operator": "down", "threshold": 20, "change_mode": "percent"}, headers=analyst)
    assert client.post("/api/evaluations", headers=analyst).json()["alerts_opened"] == 2
    msgs = sorted(a["message"] for a in client.get("/api/alerts", headers=viewer).json())
    assert "score moved" in msgs[1] and "interest_coverage moved" in msgs[0]


def test_company_scoped_rule_and_inactive_rule(client, tef, volvo, analyst):
    client.post("/api/alert-rules", json={**THRESH, "company_id": volvo, "threshold": 0}, headers=analyst)
    r = client.post("/api/alert-rules", json={**THRESH, "name": "off", "threshold": 0}, headers=analyst).json()
    client.patch(f"/api/alert-rules/{r['id']}", json={"active": False}, headers=analyst)
    res = client.post("/api/evaluations", headers=analyst).json()
    assert res["companies_evaluated"] == 2 and res["alerts_opened"] == 1
    assert client.get("/api/alerts", headers=analyst).json()[0]["company_id"] == volvo


def test_unmonitored_company_is_skipped(client, tef, analyst):
    client.patch(f"/api/companies/{tef}", json={"monitored": False}, headers=analyst)
    client.post("/api/alert-rules", json=THRESH, headers=analyst)
    res = client.post("/api/evaluations", headers=analyst).json()
    assert res["companies_evaluated"] == 0 and res["alerts_opened"] == 0


def test_webhook_delivery_payload_and_retry(client, tef, admin, analyst, webhook_calls):
    client.post("/api/alert-rules", json={**THRESH, "webhook_url": "http://hook.test/ok"}, headers=admin)
    res = client.post("/api/evaluations", headers=analyst).json()
    assert res["alerts_opened"] == 1 and res["webhooks_delivered"] == 1
    p = webhook_calls[0]["json"]
    assert webhook_calls[0]["url"] == "http://hook.test/ok" and p["event"] == "alert.opened" and p["company"]["lei"] == "549300EEJH4FEPDBBR25" and p["severity"] == "high"
    a = client.get("/api/alerts", headers=analyst).json()[0]
    assert a["delivery_status"] == "delivered" and a["delivery_attempts"] == 1
    client.post("/api/evaluations", headers=analyst)
    assert len(webhook_calls) == 1  # delivered alerts are not sent again


def test_failed_webhook_is_retried_up_to_three_times(client, tef, admin, analyst, webhook_calls):
    client.post("/api/alert-rules", json={**THRESH, "webhook_url": "http://hook.test/fail"}, headers=admin)
    for _ in range(5):
        client.post("/api/evaluations", headers=analyst)
    a = client.get("/api/alerts", headers=analyst).json()[0]
    assert a["delivery_status"] == "failed" and a["delivery_attempts"] == 3 and "HTTPStatusError" in a["delivery_error"] and len(webhook_calls) == 3


def test_scheduler_loop_runs_evaluations_on_its_own(client, tef, analyst):
    client.post("/api/alert-rules", json=THRESH, headers=analyst)

    async def run():
        t = asyncio.create_task(asvc.scheduler_loop(0.2))
        await asyncio.sleep(1.0)
        t.cancel()

    asyncio.run(run())
    with SessionLocal() as db:
        runs = db.scalars(select(EvaluationRun)).all()
        assert runs and all(r.trigger == "scheduled" for r in runs) and runs[0].alerts_opened == 1
        assert db.scalar(select(Alert.id)) is not None


def test_check_rule_unit():
    from types import SimpleNamespace as NS

    r = NS(kind="threshold", operator="lt", threshold=1.0, metric="m", change_mode=None)
    assert asvc.check_rule(r, 0.5, None)[0] and not asvc.check_rule(r, 1.5, None)[0] and not asvc.check_rule(r, None, None)[0]
    c = NS(kind="change", operator="any", threshold=10.0, metric="m", change_mode="percent")
    assert asvc.check_rule(c, 120, 100)[0] and asvc.check_rule(c, 80, 100)[0] and not asvc.check_rule(c, 105, 100)[0] and not asvc.check_rule(c, 5, 0)[0] and not asvc.check_rule(c, 5, None)[0]
    with pytest.raises(KeyError):
        asvc.check_rule(NS(kind="threshold", operator="zz", threshold=1.0, metric="m", change_mode=None), 1, None)
