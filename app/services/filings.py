"""Download and store annual filings (ESEF, xBRL-JSON) from the public filings.xbrl.org API."""

import hashlib
import logging
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Company, Fact, Filing, IngestionRun
from app.services.xbrl import ParseError, parse_xbrl_json

log = logging.getLogger("app.filings")


class SourceNotFound(Exception):
    pass


class SourceError(Exception):
    pass


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    s = get_settings()
    return httpx.Client(base_url=s.xbrl_filings_url, timeout=s.http_timeout_seconds, transport=transport, headers={"Accept": "application/vnd.api+json"})


def _get(client: httpx.Client, path: str, accept: str | None = None, **params) -> httpx.Response:
    try:
        r = client.get(path, params=params or None, headers={"Accept": accept} if accept else None)
    except httpx.HTTPError as e:
        raise SourceError(f"filings source unreachable: {e.__class__.__name__}") from e
    if r.status_code == 404:
        raise SourceNotFound(path)
    if r.status_code >= 400:
        raise SourceError(f"filings source returned HTTP {r.status_code} for {path}")
    return r


def choose_filings(rows: list[dict], max_filings: int) -> list[dict]:
    """One filing per period end (lowest validation error count, then lowest id); newest periods first."""
    best: dict[str, dict] = {}
    for r in rows:
        a = r["attributes"]
        if not a.get("json_url"):
            continue
        k = a["period_end"]
        cur = best.get(k)
        if cur is None or (a["error_count"], int(r["id"])) < (cur["attributes"]["error_count"], int(cur["id"])):
            best[k] = r
    return [best[k] for k in sorted(best, reverse=True)[:max_filings]]


def ingest_company(db: Session, lei: str, client: httpx.Client, max_filings: int = 4, refresh: bool = False, user_id: int | None = None) -> dict:
    lei = lei.upper()
    run = IngestionRun(kind="filings", target=lei, status="error", records=0, user_id=user_id)
    db.add(run)
    db.flush()
    try:
        base = str(client.base_url).rstrip("/")
        ent = _get(client, f"/api/entities/{lei}").json()["data"]
        rows = _get(client, f"/api/entities/{lei}/filings", **{"page[size]": 200}).json()["data"]
        chosen = choose_filings(rows, max_filings)
        if not chosen:
            raise SourceNotFound(f"no downloadable filing for {lei}")
        company = db.scalar(select(Company).where(Company.lei == lei))
        if company is None:
            company = Company(lei=lei, name=ent["attributes"]["name"], country=chosen[0]["attributes"].get("country"), source_url=f"{base}/api/entities/{lei}")
            db.add(company)
            db.flush()
        stored, skipped, details = [], [], []
        for r in chosen:
            a = r["attributes"]
            pend = date.fromisoformat(a["period_end"])
            if not refresh and db.scalar(select(Filing.id).where(Filing.company_id == company.id, Filing.period_end == pend)):
                skipped.append(a["period_end"])
                continue
            url = base + a["json_url"]
            try:
                resp = _get(client, a["json_url"], accept="application/json")
            except SourceNotFound:
                raise SourceError(f"filing file listed but not downloadable: {a['json_url']}") from None
            try:
                parsed = parse_xbrl_json(resp.content, lei)
            except ParseError as e:
                raise SourceError(f"{a['fxo_id']}: {e}") from e
            old = db.scalar(select(Filing).where(Filing.company_id == company.id, Filing.period_end == pend))
            if old:
                db.delete(old)
                db.flush()
            f = Filing(
                company_id=company.id, external_id=r["id"], fxo_id=a["fxo_id"], period_end=pend, currency=parsed.currency,
                accounting_standard=parsed.standard, source_url=url, report_url=(base + a["report_url"]) if a.get("report_url") else None,
                content_sha256=hashlib.sha256(resp.content).hexdigest(), fact_count_total=parsed.total_facts, conflicts=len(parsed.conflicts),
                retrieved_at=datetime.now(UTC),
            )
            db.add(f)
            db.flush()
            db.add_all(Fact(filing_id=f.id, concept=x.concept, start_date=x.start, end_date=x.end, value=x.value, unit=x.unit, decimals=x.decimals) for x in parsed.facts)
            stored.append(a["period_end"])
            details.append({"period_end": a["period_end"], "fxo_id": a["fxo_id"], "facts_kept": len(parsed.facts), "facts_total": parsed.total_facts, "conflicts": parsed.conflicts})
        run.status, run.records, run.detail = "ok", len(stored), {"stored": stored, "skipped_existing": skipped, "filings": details}
        run.finished_at = datetime.now(UTC)
        db.commit()
        log.info("filings ingested", extra={"lei": lei, "stored": stored, "skipped": skipped})
        return {"company_id": company.id, "lei": lei, "name": company.name, "stored": stored, "skipped_existing": skipped, "run_id": run.id}
    except (SourceNotFound, SourceError) as e:
        db.rollback()
        db.add(IngestionRun(kind="filings", target=lei, status="error", detail={"error": str(e)}, finished_at=datetime.now(UTC), user_id=user_id))
        db.commit()
        raise
