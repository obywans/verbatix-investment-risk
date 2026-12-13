from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from app.deps import DB, CurrentUser, Writer, get_or_404
from app.models import IngestionRun, MacroObs, MacroSeries
from app.schemas import IngestMacroIn
from app.services import macro as svc
from app.services.filings import SourceError, SourceNotFound

router = APIRouter(prefix="/api", tags=["macro"])


def get_macro_client():
    c = svc.make_client()
    try:
        yield c
    finally:
        c.close()


MacroClient = Annotated[httpx.Client, Depends(get_macro_client)]


@router.post("/ingest/macro")
def ingest_macro(body: IngestMacroIn, db: DB, user: Writer, client: MacroClient):
    try:
        return svc.ingest_macro(db, client, body.source or "", body.key, body.country, body.indicator, body.preset, user.id)
    except SourceNotFound as e:
        raise HTTPException(404, f"Series not found at the source: {e}") from None
    except SourceError as e:
        raise HTTPException(502, str(e)) from None


@router.get("/macro/series")
def list_series(db: DB, _: CurrentUser):
    rows = db.execute(select(MacroSeries, func.count(MacroObs.id), func.max(MacroObs.obs_date)).outerjoin(MacroObs).group_by(MacroSeries.id).order_by(MacroSeries.source, MacroSeries.name)).all()
    return [{"id": s.id, "source": s.source, "series_key": s.series_key, "name": s.name, "unit": s.unit, "frequency": s.frequency, "area": s.area, "source_url": s.source_url,
             "last_retrieved_at": s.last_retrieved_at, "observations": n, "latest_period_start": last} for s, n, last in rows]


@router.get("/macro/series/{series_id}/observations")
def observations(series_id: int, db: DB, _: CurrentUser, limit: int = Query(240, ge=1, le=5000)):
    s = get_or_404(db, MacroSeries, series_id, "Series")
    obs = db.scalars(select(MacroObs).where(MacroObs.series_id == s.id).order_by(MacroObs.obs_date.desc()).limit(limit)).all()
    return {"series": {"id": s.id, "name": s.name, "unit": s.unit, "source": s.source, "source_url": s.source_url, "last_retrieved_at": s.last_retrieved_at},
            "observations": [{"period": o.period, "date": o.obs_date, "value": float(o.value), "retrieved_at": o.retrieved_at} for o in reversed(obs)]}


@router.get("/ingestions")
def ingestions(db: DB, _: CurrentUser, limit: int = Query(50, ge=1, le=500)):
    rows = db.scalars(select(IngestionRun).order_by(IngestionRun.id.desc()).limit(limit)).all()
    return [{"id": r.id, "kind": r.kind, "target": r.target, "status": r.status, "records": r.records, "detail": r.detail, "started_at": r.started_at, "finished_at": r.finished_at} for r in rows]
