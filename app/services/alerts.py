"""Alert evaluation (scheduled and on demand) and webhook delivery."""

import asyncio
import logging
import operator
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Alert, AlertRule, Company, EvaluationRun, Filing
from app.services.analysis import save_baseline

log = logging.getLogger("app.alerts")

METRIC_KEYS = [
    "score", "confidence", "current_ratio", "quick_ratio", "cash_ratio", "debt_to_equity", "equity_ratio", "liabilities_to_assets",
    "net_debt_to_ebitda", "interest_coverage", "gross_margin", "operating_margin", "ebitda_margin", "net_margin", "roe", "roa",
    "asset_turnover", "inventory_turnover", "receivable_days", "payable_days", "cfo_to_debt", "altman_z",
]  # fmt: skip
OPS = {"lt": operator.lt, "gt": operator.gt, "lte": operator.le, "gte": operator.ge}
MAX_ATTEMPTS = 3


def metric_value(result: dict, metric: str) -> float | None:
    if metric == "score":
        return result["score"]["score"]
    if metric == "confidence":
        return result["score"]["confidence"]
    return result["ratios"].get(metric, {}).get("value")


def check_rule(rule: AlertRule, latest: float | None, previous: float | None) -> tuple[bool, str]:
    thr = float(rule.threshold)
    if latest is None:
        return False, ""
    if rule.kind == "threshold":
        hit = OPS[rule.operator](latest, thr)
        return hit, f"{rule.metric} = {latest:.4g} is {rule.operator} {thr:g}"
    if previous is None:
        return False, ""
    delta = latest - previous
    if rule.change_mode == "percent":
        if previous == 0:
            return False, ""
        delta = delta / abs(previous) * 100
    unit = "%" if rule.change_mode == "percent" else ""
    hit = (rule.operator == "up" and delta >= thr) or (rule.operator == "down" and delta <= -thr) or (rule.operator == "any" and abs(delta) >= thr)
    return hit, f"{rule.metric} moved {previous:.4g} -> {latest:.4g} ({delta:+.4g}{unit}) against a {rule.operator} limit of {thr:g}{unit}"


def alert_payload(a: Alert, company: Company, rule: AlertRule) -> dict:
    return {
        "event": "alert.opened", "alert_id": a.id, "severity": a.severity, "rule": rule.name, "company": {"id": company.id, "lei": company.lei, "name": company.name},
        "metric": a.metric, "value": None if a.value is None else float(a.value), "previous_value": None if a.previous_value is None else float(a.previous_value),
        "message": a.message, "created_at": a.created_at.isoformat() if a.created_at else None,
    }


def deliver(db: Session, a: Alert, client: httpx.Client) -> bool:
    rule, company = db.get(AlertRule, a.rule_id), db.get(Company, a.company_id)
    url = rule.webhook_url or get_settings().alert_webhook_url
    if not url:
        a.delivery_status = "none"
        return False
    a.delivery_attempts += 1
    try:
        r = client.post(url, json=alert_payload(a, company, rule), timeout=get_settings().webhook_timeout_seconds)
        r.raise_for_status()
        a.delivery_status, a.delivered_at, a.delivery_error = "delivered", datetime.now(UTC), None
        log.info("alert delivered", extra={"alert_id": a.id, "url": url, "status": r.status_code})
        return True
    except httpx.HTTPError as e:
        a.delivery_status, a.delivery_error = "failed", f"{e.__class__.__name__}: {e}"[:500]
        log.warning("alert delivery failed", extra={"alert_id": a.id, "url": url, "error": a.delivery_error})
        return False


def evaluate_all(db: Session, trigger: str, client: httpx.Client | None = None) -> EvaluationRun:
    run = EvaluationRun(trigger=trigger)
    db.add(run)
    db.flush()
    own = client is None
    client = client or httpx.Client()
    try:
        rules = db.scalars(select(AlertRule).where(AlertRule.active)).all()
        for company in db.scalars(select(Company).where(Company.monitored).order_by(Company.id)).all():
            try:
                filings = db.scalars(select(Filing).where(Filing.company_id == company.id).order_by(Filing.period_end)).all()
                if not filings:
                    continue
                results = [save_baseline(db, company, f)[1] for f in filings]
                latest, previous, lf = results[-1], (results[-2] if len(results) > 1 else None), filings[-1]
                run.companies_evaluated += 1
                for rule in rules:
                    if rule.company_id not in (None, company.id):
                        continue
                    lv = metric_value(latest, rule.metric)
                    pv = metric_value(previous, rule.metric) if previous else None
                    hit, msg = check_rule(rule, lv, pv)
                    if not hit or db.scalar(select(Alert.id).where(Alert.rule_id == rule.id, Alert.company_id == company.id, Alert.filing_id == lf.id)):
                        continue
                    db.add(Alert(rule_id=rule.id, company_id=company.id, filing_id=lf.id, severity=rule.severity, metric=rule.metric, value=lv, previous_value=pv,
                                 message=f"{company.name}, period {lf.period_end}: {msg}", delivery_status="pending" if (rule.webhook_url or get_settings().alert_webhook_url) else "none"))
                    run.alerts_opened += 1
                db.commit()
            except Exception:
                db.rollback()
                run.errors += 1
                log.exception("evaluation failed for company", extra={"company_id": company.id})
        for a in db.scalars(select(Alert).where(Alert.delivery_status.in_(("pending", "failed")), Alert.delivery_attempts < MAX_ATTEMPTS)).all():
            run.webhooks_delivered += deliver(db, a, client)
            db.commit()
    finally:
        if own:
            client.close()
    run.finished_at = datetime.now(UTC)
    db.commit()
    log.info("evaluation finished", extra={"trigger": trigger, "companies": run.companies_evaluated, "alerts": run.alerts_opened, "delivered": run.webhooks_delivered, "errors": run.errors})
    return run


def _scheduled() -> None:
    with SessionLocal() as db:
        evaluate_all(db, "scheduled")


async def scheduler_loop(interval: int) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(_scheduled)
        except Exception:
            log.exception("scheduled evaluation crashed")
