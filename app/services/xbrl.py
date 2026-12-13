"""Parse xBRL-JSON (OIM) documents published by filings.xbrl.org into plain facts.

Only facts of the filer itself, without extra dimensions, with an IFRS concept from CONCEPTS and a monetary unit are kept.
One exception: Equity restricted to the retained-earnings component is kept as ifrs-full:RetainedEarnings.
"""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

CONCEPTS = {
    "Assets", "CurrentAssets", "NoncurrentAssets", "CashAndCashEquivalents", "Inventories",
    "TradeAndOtherCurrentReceivables", "CurrentTradeReceivables", "TradeAndOtherCurrentPayables", "CurrentTradePayables",
    "Liabilities", "CurrentLiabilities", "NoncurrentLiabilities", "Equity", "EquityAndLiabilities", "RetainedEarnings",
    "Borrowings", "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "NoncurrentPortionOfNoncurrentBorrowings",
    "CurrentFinancialLiabilities", "NoncurrentFinancialLiabilities", "CurrentLeaseLiabilities", "NoncurrentLeaseLiabilities",
    "Revenue", "CostOfSales", "GrossProfit", "ProfitLossFromOperatingActivities", "ProfitLossBeforeTax", "ProfitLoss",
    "FinanceCosts", "FinanceIncome", "InterestExpense", "DepreciationAndAmortisationExpense",
    "CashFlowsFromUsedInOperatingActivities",
}  # fmt: skip
RE_AXIS, RE_MEMBER = "ifrs-full:ComponentsOfEquityAxis", "ifrs-full:RetainedEarningsMember"


class ParseError(ValueError):
    pass


@dataclass
class ParsedFact:
    concept: str
    start: date | None
    end: date
    value: Decimal
    unit: str
    decimals: int | None


@dataclass
class ParsedFiling:
    standard: str
    currency: str | None
    total_facts: int
    facts: list[ParsedFact] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


def _day(ts: str) -> date:
    """xBRL-JSON writes an end-of-day boundary as the next midnight: 2025-01-01T00:00:00 means 31 Dec 2024."""
    dt = datetime.fromisoformat(ts)
    d = dt.date()
    return d - timedelta(days=1) if dt.time() == datetime.min.time() else d


def parse_period(p: str) -> tuple[date | None, date]:
    if "/" in p:
        a, b = p.split("/", 1)
        return datetime.fromisoformat(a).date(), _day(b)
    return None, _day(p)


def accepted_concept(dm: dict, lei: str) -> str | None:
    """Concept name to store for a fact, or None when the fact is not used."""
    concept, unit = dm.get("concept", ""), dm.get("unit") or ""
    if not concept.startswith("ifrs-full:") or not unit.startswith("iso4217:") or not dm.get("entity", "").endswith(":" + lei):
        return None
    extra = set(dm) - {"concept", "entity", "period", "unit"}
    if extra:
        return "ifrs-full:RetainedEarnings" if concept == "ifrs-full:Equity" and extra == {RE_AXIS} and dm[RE_AXIS] == RE_MEMBER else None
    return concept if concept.split(":", 1)[1] in CONCEPTS else None


def parse_xbrl_json(raw: bytes | str, lei: str) -> ParsedFiling:
    try:
        doc = json.loads(raw)
        facts, ns = doc["facts"], doc["documentInfo"]["namespaces"]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError(f"not an xBRL-JSON document: {e}") from e
    standard = "IFRS" if "xbrl.ifrs.org/taxonomy" in ns.get("ifrs-full", "") else "OTHER"
    out = ParsedFiling(standard=standard, currency=None, total_facts=len(facts))
    seen: dict[tuple, ParsedFact] = {}
    bad: set[tuple] = set()
    for f in facts.values():
        dm = f.get("dimensions", {})
        concept = accepted_concept(dm, lei)
        if concept is None:
            continue
        unit = dm["unit"]
        try:
            val = Decimal(str(f["value"]))
            start, end = parse_period(dm["period"])
        except (InvalidOperation, KeyError, ValueError, TypeError):
            continue
        key = (concept, start, end)
        if key in bad:
            continue
        old = seen.get(key)
        if old is None:
            seen[key] = ParsedFact(concept, start, end, val, unit[8:], f.get("decimals") if isinstance(f.get("decimals"), int) else None)
        elif old.value != val:  # same concept and period, different numbers: unusable, do not guess
            bad.add(key)
            del seen[key]
            out.conflicts.append(f"{concept} {start or ''}..{end}")
    out.facts = list(seen.values())
    ccy = [x.unit for x in out.facts if x.concept == "ifrs-full:Assets"]
    out.currency = max(set(ccy), key=ccy.count) if ccy else None
    return out
