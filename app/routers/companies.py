from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy import select

from app.deps import DB, Admin, CurrentUser, Writer, get_or_404
from app.models import AiSummary, Company, Filing, ScoreRun
from app.schemas import CompanyOut, CompanyPatch, FilingOut, IngestCompanyIn
from app.services import ai
from app.services import filings as fsvc
from app.services.analysis import analyze_filing, filing_items, save_baseline
from app.services.report import build_blocks, render_html, render_markdown
from app.services.scenarios import ScenarioParams, run_scenario
from app.services.scoring import METHODOLOGY_VERSION

router = APIRouter(prefix="/api", tags=["companies"])


def get_filings_client():
    c = fsvc.make_client()
    try:
        yield c
    finally:
        c.close()


FilingsClient = Annotated[httpx.Client, Depends(get_filings_client)]


def _filing(db, company: Company, filing_id: int | None) -> Filing:
    if filing_id is not None:
        f = get_or_404(db, Filing, filing_id, "Filing")
        if f.company_id != company.id:
            raise HTTPException(404, f"Filing {filing_id} not found for this company")
        return f
    f = db.scalar(select(Filing).where(Filing.company_id == company.id).order_by(Filing.period_end.desc()).limit(1))
    if f is None:
        raise HTTPException(404, "Company has no filings")
    return f


@router.post("/ingest/company", status_code=201)
def ingest_company(body: IngestCompanyIn, db: DB, user: Writer, client: FilingsClient):
    try:
        out = fsvc.ingest_company(db, body.lei, client, body.max_filings, body.refresh, user.id)
    except fsvc.SourceNotFound as e:
        raise HTTPException(404, f"Not found at the filings source: {e}") from None
    except fsvc.SourceError as e:
        raise HTTPException(502, str(e)) from None
    company = db.get(Company, out["company_id"])
    for f in db.scalars(select(Filing).where(Filing.company_id == company.id)).all():
        save_baseline(db, company, f, user.id)
    db.commit()
    return out


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(db: DB, _: CurrentUser):
    return db.scalars(select(Company).order_by(Company.name)).all()


@router.get("/companies/{company_id}", response_model=CompanyOut)
def get_company(company_id: int, db: DB, _: CurrentUser):
    return get_or_404(db, Company, company_id, "Company")


@router.patch("/companies/{company_id}", response_model=CompanyOut)
def patch_company(company_id: int, body: CompanyPatch, db: DB, user: Writer):
    c = get_or_404(db, Company, company_id, "Company")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    db.flush()
    for f in db.scalars(select(Filing).where(Filing.company_id == c.id)).all():
        save_baseline(db, c, f, user.id)  # sector type changes the Altman applicability
    db.commit()
    return c


@router.delete("/companies/{company_id}", status_code=204)
def delete_company(company_id: int, db: DB, _: Admin):
    db.delete(get_or_404(db, Company, company_id, "Company"))
    db.commit()


@router.get("/companies/{company_id}/filings", response_model=list[FilingOut])
def company_filings(company_id: int, db: DB, _: CurrentUser):
    get_or_404(db, Company, company_id, "Company")
    return db.scalars(select(Filing).where(Filing.company_id == company_id).order_by(Filing.period_end.desc())).all()


@router.get("/companies/{company_id}/analysis")
def analysis(company_id: int, db: DB, _: CurrentUser, filing_id: int | None = None):
    c = get_or_404(db, Company, company_id, "Company")
    f = _filing(db, c, filing_id)
    out = analyze_filing(db, c, f)
    out["filing"] = FilingOut.model_validate(f).model_dump(mode="json")
    return out


@router.get("/companies/{company_id}/history")
def history(company_id: int, db: DB, _: CurrentUser):
    c = get_or_404(db, Company, company_id, "Company")
    fs = db.scalars(select(Filing).where(Filing.company_id == c.id).order_by(Filing.period_end)).all()
    rs = [analyze_filing(db, c, f) for f in fs]
    keys = list(rs[0]["ratios"]) if rs else []
    return {
        "periods": [r["period_end"] for r in rs], "currency": fs[0].currency if fs else None,
        "score": [r["score"]["score"] for r in rs], "confidence": [r["score"]["confidence"] for r in rs], "rating": [r["score"]["rating"] for r in rs],
        "ratios": {k: {"label": rs[0]["ratios"][k]["label"], "unit": rs[0]["ratios"][k]["unit"], "values": [r["ratios"][k]["value"] for r in rs]} for k in keys},
    }


@router.post("/companies/{company_id}/scenarios", status_code=201)
def create_scenario(company_id: int, body: ScenarioParams, db: DB, user: Writer, filing_id: int | None = None):
    c = get_or_404(db, Company, company_id, "Company")
    f = _filing(db, c, filing_id)
    items, _w = filing_items(db, f)
    res = run_scenario(items, c.sector_type, body)
    st = res["stressed"]
    run = ScoreRun(company_id=c.id, filing_id=f.id, kind="scenario", methodology_version=METHODOLOGY_VERSION, score=st["score"], rating=st["rating"],
                   confidence=st["confidence"], result=res, params=body.model_dump(), user_id=user.id)
    db.add(run)
    db.commit()
    return {"id": run.id, "filing_id": f.id, "period_end": f.period_end.isoformat(), **res}


@router.get("/companies/{company_id}/scenarios")
def list_scenarios(company_id: int, db: DB, _: CurrentUser):
    get_or_404(db, Company, company_id, "Company")
    rows = db.scalars(select(ScoreRun).where(ScoreRun.company_id == company_id, ScoreRun.kind == "scenario").order_by(ScoreRun.id.desc()).limit(50)).all()
    return [{"id": r.id, "filing_id": r.filing_id, "created_at": r.created_at, "params": r.params, "base_score": r.result["base"]["score"], "stressed_score": r.result["stressed"]["score"],
             "score_delta": r.result["score_delta"], "applied": r.result["applied"], "not_computable": r.result["not_computable"]} for r in rows]


@router.get("/ai/status")
def ai_status(_: CurrentUser):
    return ai.status()


@router.post("/companies/{company_id}/ai-summary", status_code=201)
def ai_summary(company_id: int, db: DB, user: Writer, filing_id: int | None = None):
    c = get_or_404(db, Company, company_id, "Company")
    f = _filing(db, c, filing_id)
    try:
        provider, model, text = ai.summarize(analyze_filing(db, c, f), c.name)
    except ai.AiUnavailable as e:
        raise HTTPException(503, f"AI interpretation is disabled or unavailable: {e}") from None
    row = AiSummary(company_id=c.id, filing_id=f.id, provider=provider, model=model, text=text, user_id=user.id)
    db.add(row)
    db.commit()
    return {"label": ai.LABEL, "provider": provider, "model": model, "text": text, "filing_id": f.id, "created_at": row.created_at}


@router.get("/companies/{company_id}/ai-summary")
def latest_ai_summary(company_id: int, db: DB, _: CurrentUser):
    get_or_404(db, Company, company_id, "Company")
    row = db.scalar(select(AiSummary).where(AiSummary.company_id == company_id).order_by(AiSummary.id.desc()).limit(1))
    if row is None:
        raise HTTPException(404, "No AI interpretation stored")
    return {"label": ai.LABEL, "provider": row.provider, "model": row.model, "text": row.text, "filing_id": row.filing_id, "created_at": row.created_at}


@router.get("/companies/{company_id}/report")
def report(company_id: int, db: DB, _: CurrentUser, format: Literal["html", "markdown"] = Query("html"), filing_id: int | None = None):
    c = get_or_404(db, Company, company_id, "Company")
    blocks = build_blocks(db, c, _filing(db, c, filing_id))
    if format == "html":
        return HTMLResponse(render_html(blocks))
    return PlainTextResponse(render_markdown(blocks), media_type="text/markdown; charset=utf-8")
