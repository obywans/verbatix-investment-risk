from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from app.deps import DB, Admin, CurrentUser, Writer, get_or_404
from app.models import Alert, AlertRule, Company, EvaluationRun
from app.schemas import AlertOut, AlertPatch, EvaluationOut, RuleIn, RuleOut, RulePatch
from app.services.alerts import METRIC_KEYS, evaluate_all

router = APIRouter(prefix="/api", tags=["monitoring"])


def get_webhook_client():
    with httpx.Client() as c:
        yield c


WebhookClient = Annotated[httpx.Client, Depends(get_webhook_client)]


@router.get("/alerts/metrics")
def metrics(_: CurrentUser):
    return METRIC_KEYS


@router.post("/alert-rules", response_model=RuleOut, status_code=201)
def create_rule(body: RuleIn, db: DB, user: Writer):
    if body.company_id is not None:
        get_or_404(db, Company, body.company_id, "Company")
    if body.webhook_url and user.role != "admin":
        raise HTTPException(403, "Only an admin may set a webhook URL on a rule")
    data = body.model_dump()
    data["webhook_url"] = str(body.webhook_url) if body.webhook_url else None
    if body.kind == "threshold":
        data["change_mode"] = None
    rule = AlertRule(**data, created_by=user.id)
    db.add(rule)
    db.commit()
    return rule


@router.get("/alert-rules", response_model=list[RuleOut])
def list_rules(db: DB, _: CurrentUser):
    return db.scalars(select(AlertRule).order_by(AlertRule.id)).all()


@router.patch("/alert-rules/{rule_id}", response_model=RuleOut)
def patch_rule(rule_id: int, body: RulePatch, db: DB, _: Writer):
    r = get_or_404(db, AlertRule, rule_id, "Rule")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(r, k, v)
    db.commit()
    return r


@router.delete("/alert-rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, db: DB, _: Admin):
    db.delete(get_or_404(db, AlertRule, rule_id, "Rule"))
    db.commit()


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(db: DB, _: CurrentUser, status: str | None = Query(None, pattern="^(open|acknowledged|closed)$"), company_id: int | None = None):
    q = select(Alert).order_by(Alert.id.desc()).limit(500)
    if status:
        q = q.where(Alert.status == status)
    if company_id:
        q = q.where(Alert.company_id == company_id)
    return db.scalars(q).all()


@router.patch("/alerts/{alert_id}", response_model=AlertOut)
def patch_alert(alert_id: int, body: AlertPatch, db: DB, user: Writer):
    a = get_or_404(db, Alert, alert_id, "Alert")
    allowed = {"open": ("acknowledged", "closed"), "acknowledged": ("closed",), "closed": ()}
    if body.status not in allowed[a.status]:
        raise HTTPException(409, f"Cannot move an alert from {a.status} to {body.status}")
    now = datetime.now(UTC)
    a.status = body.status
    if body.status == "acknowledged":
        a.acknowledged_by, a.acknowledged_at = user.id, now
    else:
        a.closed_by, a.closed_at = user.id, now
    db.commit()
    return a


@router.post("/evaluations", response_model=EvaluationOut, status_code=201)
def run_evaluation(db: DB, _: Writer, client: WebhookClient):
    return evaluate_all(db, "manual", client)


@router.get("/evaluations", response_model=list[EvaluationOut])
def list_evaluations(db: DB, _: CurrentUser, limit: int = Query(20, ge=1, le=200)):
    return db.scalars(select(EvaluationRun).order_by(EvaluationRun.id.desc()).limit(limit)).all()
