"""Real network calls to the public sources. Run with: pytest -m live"""

import pytest

from app.services import filings as fsvc
from app.services import macro as msvc

pytestmark = pytest.mark.live


def test_live_filings_entity_and_listing():
    with fsvc.make_client() as c:
        ent = fsvc._get(c, "/api/entities/549300EEJH4FEPDBBR25").json()["data"]
        assert ent["attributes"]["name"] == "TELEFONICA SA"
        rows = fsvc._get(c, "/api/entities/549300EEJH4FEPDBBR25/filings", **{"page[size]": 200}).json()["data"]
        assert len(fsvc.choose_filings(rows, 3)) == 3


def test_live_ecb_and_worldbank():
    with msvc.make_client() as c:
        url, rows = msvc.fetch_ecb(c, "EXR/M.USD.EUR.SP00.A", "2024-01")
        assert url.startswith("https://data-api.ecb.europa.eu/") and len(rows) >= 12 and 0.5 < rows[-1][1] < 2.5
        url, rows = msvc.fetch_worldbank(c, "ES", "FP.CPI.TOTL.ZG")
        assert len(rows) > 20


def test_live_single_filing_parses():
    from app.services.xbrl import parse_xbrl_json

    with fsvc.make_client() as c:
        rows = fsvc._get(c, "/api/entities/549300EEJH4FEPDBBR25/filings", **{"page[size]": 200}).json()["data"]
        a = fsvc.choose_filings(rows, 1)[0]["attributes"]
        raw = fsvc._get(c, a["json_url"], accept="application/json").content
    p = parse_xbrl_json(raw, "549300EEJH4FEPDBBR25")
    assert p.standard == "IFRS" and p.currency == "EUR" and any(f.concept == "ifrs-full:Assets" for f in p.facts)
