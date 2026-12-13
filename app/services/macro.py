"""Macro series from public statistical APIs: ECB Data Portal and World Bank Indicators. All free, no key."""

import csv
import io
import logging
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import IngestionRun, MacroObs, MacroSeries
from app.services.filings import SourceError, SourceNotFound

log = logging.getLogger("app.macro")

# preset: (source, key, name, unit, frequency, area)
ECB_PRESET = [
    ("EXR/M.USD.EUR.SP00.A", "EUR/USD exchange rate, monthly average", "USD per EUR", "M", "U2"),
    ("EXR/M.GBP.EUR.SP00.A", "EUR/GBP exchange rate, monthly average", "GBP per EUR", "M", "U2"),
    ("EXR/M.SEK.EUR.SP00.A", "EUR/SEK exchange rate, monthly average", "SEK per EUR", "M", "U2"),
    ("EXR/M.CNY.EUR.SP00.A", "EUR/CNY exchange rate, monthly average", "CNY per EUR", "M", "U2"),
    ("FM/B.U2.EUR.4F.KR.MRR_FR.LEV", "ECB main refinancing operations rate (date of change)", "% p.a.", "B", "U2"),
    ("FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA", "Euribor 3-month, monthly average", "% p.a.", "M", "U2"),
    ("ICP/M.U2.N.000000.4.ANR", "Euro area HICP inflation, annual rate", "% y/y", "M", "U2"),
]
WB_INDICATORS = {"FP.CPI.TOTL.ZG": ("Inflation, consumer prices (annual %)", "% y/y"), "NY.GDP.MKTP.KD.ZG": ("GDP growth (annual %)", "% y/y")}
WB_COUNTRIES = ["ES", "SE", "FR", "GB", "CN", "IN", "ZA", "NG"]


def make_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(timeout=get_settings().http_timeout_seconds, transport=transport, follow_redirects=True)


def _period_date(p: str) -> date:
    if len(p) == 4:
        return date(int(p), 1, 1)
    if len(p) == 7:
        return date(int(p[:4]), int(p[5:7]), 1)
    return date.fromisoformat(p)


def _fetch(client: httpx.Client, url: str, **params) -> httpx.Response:
    try:
        r = client.get(url, params=params)
    except httpx.HTTPError as e:
        raise SourceError(f"macro source unreachable: {e.__class__.__name__}") from e
    if r.status_code == 404:
        raise SourceNotFound(url)
    if r.status_code >= 400:
        raise SourceError(f"macro source returned HTTP {r.status_code} for {url}")
    return r


def fetch_ecb(client: httpx.Client, key: str, start: str = "2015-01") -> tuple[str, list[tuple[str, float]]]:
    url = f"{get_settings().ecb_base_url}/{key}"
    r = _fetch(client, url, format="csvdata", startPeriod=start)
    rows = [(row["TIME_PERIOD"], float(row["OBS_VALUE"])) for row in csv.DictReader(io.StringIO(r.text)) if row.get("OBS_VALUE") not in (None, "")]
    return str(r.url), rows


def fetch_worldbank(client: httpx.Client, country: str, indicator: str) -> tuple[str, list[tuple[str, float]]]:
    url = f"{get_settings().worldbank_base_url}/country/{country}/indicator/{indicator}"
    rows, page, final_url = [], 1, url
    while True:
        r = _fetch(client, url, format="json", per_page=100, page=page)
        body = r.json()
        if not isinstance(body, list) or len(body) < 2 or body[1] is None:
            msg = body[0].get("message") if isinstance(body, list) and body and isinstance(body[0], dict) else None
            if page == 1:
                raise SourceNotFound(f"{country}/{indicator}: {msg or 'no data'}")
            break
        if page == 1:
            final_url = str(r.url)
        rows += [(x["date"], float(x["value"])) for x in body[1] if x.get("value") is not None]
        if page >= int(body[0].get("pages", 1)):
            break
        page += 1
    return final_url, rows


def store_series(db: Session, source: str, key: str, name: str, unit: str, freq: str | None, area: str | None, url: str, rows: list[tuple[str, float]]) -> MacroSeries:
    s = db.scalar(select(MacroSeries).where(MacroSeries.source == source, MacroSeries.series_key == key))
    now = datetime.now(UTC)
    if s is None:
        s = MacroSeries(source=source, series_key=key, name=name, unit=unit, frequency=freq, area=area, source_url=url, last_retrieved_at=now)
        db.add(s)
        db.flush()
    else:
        s.source_url, s.last_retrieved_at = url, now
    if rows:
        stmt = insert(MacroObs).values([{"series_id": s.id, "period": p, "obs_date": _period_date(p), "value": v, "retrieved_at": now} for p, v in rows])
        db.execute(stmt.on_conflict_do_update(index_elements=["series_id", "obs_date"], set_={"value": stmt.excluded.value, "period": stmt.excluded.period, "retrieved_at": now}))
    return s


def ingest_macro(db: Session, client: httpx.Client, source: str, key: str | None = None, country: str | None = None, indicator: str | None = None,
                 preset: bool = False, user_id: int | None = None) -> dict:
    jobs: list[tuple] = []
    if preset:
        jobs += [("ECB", k, n, u, f, a) for k, n, u, f, a in ECB_PRESET]
        jobs += [("WORLDBANK", f"{c}/{i}", f"{WB_INDICATORS[i][0]} - {c}", WB_INDICATORS[i][1], "A", c) for c in WB_COUNTRIES for i in WB_INDICATORS]
    elif source == "ECB":
        jobs.append(("ECB", key, f"ECB series {key}", "as published", None, None))
    else:
        nm, un = WB_INDICATORS.get(indicator, (f"World Bank indicator {indicator}", "as published"))
        jobs.append(("WORLDBANK", f"{country}/{indicator}", f"{nm} - {country}", un, "A", country))
    done, failed, obs = [], [], 0
    for src, k, name, unit, freq, area in jobs:
        try:
            url, rows = fetch_ecb(client, k) if src == "ECB" else fetch_worldbank(client, *k.split("/", 1))
            if not rows:
                raise SourceNotFound(f"{k}: no observations")
            store_series(db, src, k, name, unit, freq, area, url, rows)
            db.commit()
            done.append(k)
            obs += len(rows)
        except (SourceNotFound, SourceError) as e:
            db.rollback()
            if not preset:
                db.add(IngestionRun(kind="macro", target=f"{src}:{k}", status="error", detail={"error": str(e)}, finished_at=datetime.now(UTC), user_id=user_id))
                db.commit()
                raise
            failed.append({"series": k, "error": str(e)})
    db.add(IngestionRun(kind="macro", target="preset" if preset else f"{jobs[0][0]}:{jobs[0][1]}", status="ok" if done else "error", records=obs,
                        detail={"series": done, "failed": failed}, finished_at=datetime.now(UTC), user_id=user_id))
    db.commit()
    log.info("macro ingested", extra={"series": len(done), "failed": len(failed), "observations": obs})
    return {"series_ingested": done, "failed": failed, "observations": obs}
