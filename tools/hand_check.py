"""Independent check of stored figures and ratios against the filing's own human-readable iXBRL report.

It reads the displayed numbers (ix:nonFraction: displayed text, scale, sign) straight from the report XHTML, recomputes the ratios with plain
arithmetic that shares no code with the application, and prints them next to the values returned by the running API.

Usage: python tools/hand_check.py REPORT_XHTML_URL PERIOD_END [--api URL --company-id N --token-file FILE]
"""

import argparse
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date

WANT = {
    "Assets": "I", "CurrentAssets": "I", "CurrentLiabilities": "I", "Equity": "I", "CashAndCashEquivalents": "I", "Inventories": "I",
    "CurrentFinancialLiabilities": "I", "NoncurrentFinancialLiabilities": "I", "CurrentLeaseLiabilities": "I", "NoncurrentLeaseLiabilities": "I",
    "Revenue": "D", "ProfitLossFromOperatingActivities": "D", "ProfitLoss": "D", "DepreciationAndAmortisationExpense": "D", "FinanceCosts": "D",
    "InterestExpense": "D", "CostOfSales": "D", "GrossProfit": "D",
}  # fmt: skip
IX = "{http://www.xbrl.org/2013/inlineXBRL}"
XB = "{http://www.xbrl.org/2003/instance}"
DASHES = ("", "-", chr(8211), chr(8212))


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": "*/*", "User-Agent": "vir-hand-check/0.1"})
    with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310
        return r.read()


def num(text: str, fmt: str) -> float:
    t = re.sub(r"[\s\xa0]", "", text)
    if "commadecimal" in fmt.replace("-", ""):  # 1.234,5 style
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    return float(t) if t not in DASHES else 0.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("report_url")
    ap.add_argument("period_end")
    ap.add_argument("--api")
    ap.add_argument("--company-id")
    ap.add_argument("--token-file")
    a = ap.parse_args()
    pend = date.fromisoformat(a.period_end)
    ctx: dict[str, tuple] = {}
    facts = []
    for _ev, el in ET.iterparse(io.BytesIO(get(a.report_url)), events=("end",)):
        if el.tag == XB + "context":
            per = el.find(XB + "period")
            has_dim = el.find(".//" + XB + "segment") is not None or el.find(".//" + XB + "scenario") is not None
            ctx[el.get("id")] = (per.findtext(XB + "instant"), per.findtext(XB + "startDate"), per.findtext(XB + "endDate"), has_dim)
        elif el.tag == IX + "nonFraction":
            facts.append((el.get("name"), el.get("contextRef"), el.get("scale") or "0", el.get("sign"), el.get("format") or "", "".join(el.itertext())))
    found: dict[str, tuple] = {}
    for name, cref, scale, sign, fmt, text in facts:
        local = name.split(":")[-1]
        if local not in WANT or cref not in ctx or not name.startswith("ifrs-full:"):
            continue
        inst, s, e, dim = ctx[cref]
        if dim:
            continue
        ok = (WANT[local] == "I" and inst and date.fromisoformat(inst) == pend) or (WANT[local] == "D" and e and s and date.fromisoformat(e) == pend and (pend - date.fromisoformat(s)).days > 350)
        if ok:
            found.setdefault(local, (text.strip(), scale, sign or "", num(text, fmt) * 10 ** int(scale) * (-1 if sign == "-" else 1)))
    print(f"{'concept':44} {'displayed':>14} {'scale':>5} {'sign':>4} {'value':>20}")
    for k in WANT:
        if k in found:
            t, sc, sg, v = found[k]
            print(f"{k:44} {t:>14} {sc:>5} {sg:>4} {v:>20,.0f}")
        else:
            print(f"{k:44} {'(not tagged without dimensions in this report)':>14}")
    f = {k: v[3] for k, v in found.items()}
    pct = lambda x, y: (f[x] / f[y] * 100 if x in f and y in f and f[y] else None)  # noqa: E731
    out: dict[str, float | None] = {
        "current_ratio": f["CurrentAssets"] / f["CurrentLiabilities"] if "CurrentAssets" in f and "CurrentLiabilities" in f else None,
        "equity_ratio": pct("Equity", "Assets"),
        "operating_margin": pct("ProfitLossFromOperatingActivities", "Revenue"),
        "net_margin": pct("ProfitLoss", "Revenue"),
        "roe": pct("ProfitLoss", "Equity"),
        "gross_margin": pct("GrossProfit", "Revenue"),
    }
    ie = f.get("InterestExpense", f.get("FinanceCosts"))
    if ie and "ProfitLossFromOperatingActivities" in f:
        out["interest_coverage"] = f["ProfitLossFromOperatingActivities"] / ie
    need = ("CurrentFinancialLiabilities", "NoncurrentFinancialLiabilities", "CashAndCashEquivalents", "DepreciationAndAmortisationExpense", "ProfitLossFromOperatingActivities")
    if all(k in f for k in need):
        debt = sum(f.get(k, 0) for k in need[:2] + ("CurrentLeaseLiabilities", "NoncurrentLeaseLiabilities"))
        out["net_debt_to_ebitda"] = (debt - f["CashAndCashEquivalents"]) / (f["ProfitLossFromOperatingActivities"] + f["DepreciationAndAmortisationExpense"])
    api: dict = {}
    if a.api:
        tok = open(a.token_file).read().strip()

        def call(path: str):
            return json.loads(urllib.request.urlopen(urllib.request.Request(a.api + path, headers={"Authorization": "Bearer " + tok})).read())  # noqa: S310

        fid = next(x["id"] for x in call(f"/api/companies/{a.company_id}/filings") if x["period_end"] == a.period_end)
        api = call(f"/api/companies/{a.company_id}/analysis?filing_id={fid}")["ratios"]
    print(f"\n{'ratio':24} {'hand (from report)':>20} {'application':>20} {'abs diff':>12}")
    for k, v in out.items():
        av = api.get(k, {}).get("value") if api else None
        d = abs(v - av) if v is not None and av is not None else None
        fv, fa, fd = (f"{v:.6f}" if v is not None else "n/a"), (f"{av:.6f}" if av is not None else "n/a"), (f"{d:.2e}" if d is not None else "")
        print(f"{k:24} {fv:>20} {fa:>20} {fd:>12}")


if __name__ == "__main__":
    main()
