"""Record REAL public API responses as test fixtures (run manually: python tools/record_fixtures.py).

xBRL-JSON files are 15-25 MB; the fixture keeps the documentInfo and only the facts the parser uses (a strict subset of the real file).
The original size and SHA-256 are written to tests/fixtures/MANIFEST.json.
"""

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.services.filings import choose_filings  # noqa: E402
from app.services.xbrl import accepted_concept  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
BASE = "https://filings.xbrl.org"
LEIS = ["549300EEJH4FEPDBBR25", "549300HGV012CNC8JD22"]
ECB = ["EXR/M.USD.EUR.SP00.A", "FM/B.U2.EUR.4F.KR.MRR_FR.LEV", "FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA", "ICP/M.U2.N.000000.4.ANR"]
WB = [("ES", "FP.CPI.TOTL.ZG"), ("ES", "NY.GDP.MKTP.KD.ZG")]


def main() -> None:
    manifest: dict = {"recorded_at": datetime.now(UTC).isoformat(), "files": {}}
    with httpx.Client(timeout=180, follow_redirects=True) as c:
        for lei in LEIS:
            d = OUT / "xbrl" / lei
            d.mkdir(parents=True, exist_ok=True)
            ent = c.get(f"{BASE}/api/entities/{lei}", headers={"Accept": "application/vnd.api+json"}).text
            lst = c.get(f"{BASE}/api/entities/{lei}/filings", params={"page[size]": 200}, headers={"Accept": "application/vnd.api+json"})
            (d / "entity.json").write_text(ent)
            (d / "filings.json").write_text(lst.text)
            for r in choose_filings(lst.json()["data"], 3):
                url = BASE + r["attributes"]["json_url"]
                raw = c.get(url, headers={"Accept": "application/json"}).content
                doc = json.loads(raw)
                keep = {k: v for k, v in doc["facts"].items() if accepted_concept(v["dimensions"], lei)}
                name = r["attributes"]["json_url"].rsplit("/", 1)[1]
                (d / name).write_text(json.dumps({"documentInfo": doc["documentInfo"], "facts": keep}, separators=(",", ":")))
                manifest["files"][f"xbrl/{lei}/{name}"] = {"source_url": url, "original_bytes": len(raw), "original_sha256": hashlib.sha256(raw).hexdigest(),
                                                            "original_fact_count": len(doc["facts"]), "kept_fact_count": len(keep)}
                print("recorded", name, len(raw), "->", len(keep), "facts")
        (OUT / "ecb").mkdir(exist_ok=True)
        for k in ECB:
            url = f"https://data-api.ecb.europa.eu/service/data/{k}"
            r = c.get(url, params={"format": "csvdata", "startPeriod": "2015-01"})
            (OUT / "ecb" / (k.replace("/", "__") + ".csv")).write_text(r.text)
            manifest["files"]["ecb/" + k] = {"source_url": str(r.url), "status": r.status_code}
        (OUT / "worldbank").mkdir(exist_ok=True)
        for cc, ind in WB:
            r = c.get(f"https://api.worldbank.org/v2/country/{cc}/indicator/{ind}", params={"format": "json", "per_page": 100, "page": 1})
            (OUT / "worldbank" / f"{cc}__{ind}.json").write_text(r.text)
            manifest["files"][f"worldbank/{cc}/{ind}"] = {"source_url": str(r.url), "status": r.status_code}
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
