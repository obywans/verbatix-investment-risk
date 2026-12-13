"""Financial inputs and ratios. Pure functions: no database, no network. Formulas are documented in docs/METHODOLOGY.md."""

from dataclasses import asdict, dataclass, field
from datetime import date

MIN_PERIOD_DAYS = 350

# canonical input -> (kind, IFRS concepts in priority order). I = instant (balance sheet), D = duration (P&L, cash flow)
PRIMARY = {
    "total_assets": ("I", ["Assets"]),
    "current_assets": ("I", ["CurrentAssets"]),
    "current_liabilities": ("I", ["CurrentLiabilities"]),
    "equity": ("I", ["Equity"]),
    "cash": ("I", ["CashAndCashEquivalents"]),
    "inventories": ("I", ["Inventories"]),
    "receivables": ("I", ["TradeAndOtherCurrentReceivables", "CurrentTradeReceivables"]),
    "payables": ("I", ["TradeAndOtherCurrentPayables", "CurrentTradePayables"]),
    "retained_earnings": ("I", ["RetainedEarnings"]),
    "total_liabilities": ("I", ["Liabilities"]),
    "revenue": ("D", ["Revenue"]),
    "cost_of_sales": ("D", ["CostOfSales"]),
    "gross_profit": ("D", ["GrossProfit"]),
    "operating_profit": ("D", ["ProfitLossFromOperatingActivities"]),
    "profit_before_tax": ("D", ["ProfitLossBeforeTax"]),
    "net_income": ("D", ["ProfitLoss"]),
    "depreciation_amortisation": ("D", ["DepreciationAndAmortisationExpense"]),
    "interest_expense": ("D", ["InterestExpense", "FinanceCosts"]),
    "operating_cash_flow": ("D", ["CashFlowsFromUsedInOperatingActivities"]),
}  # fmt: skip
DEBT_OPTIONS = [  # first complete option wins: (label, concepts that are summed)
    ("Borrowings", ["Borrowings"]),
    ("Current + non-current borrowings", ["CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "NoncurrentPortionOfNoncurrentBorrowings"]),
    ("Current + non-current financial liabilities", ["CurrentFinancialLiabilities", "NoncurrentFinancialLiabilities"]),
]
LEASES = ["CurrentLeaseLiabilities", "NoncurrentLeaseLiabilities"]


@dataclass
class Item:
    name: str
    value: float
    concepts: list[str]
    derived: str | None = None  # formula when the value is not a single reported fact
    note: str | None = None
    start: str | None = None
    end: str | None = None


@dataclass
class Ratio:
    key: str
    label: str
    formula: str
    unit: str  # x | % | days | score
    value: float | None
    inputs: dict[str, float] = field(default_factory=dict)
    reason: str | None = None  # why value is None
    extreme: str | None = None  # "worst": value undefined but the situation is the worst case for scoring
    detail: dict | None = None
    note: str | None = None


def _pick(facts: list, concept: str, kind: str, period_end: date):
    full = "ifrs-full:" + concept
    cands = [f for f in facts if f.concept == full and f.end_date == period_end]
    if kind == "I":
        cands = [f for f in cands if f.start_date is None]
    else:
        cands = [f for f in cands if f.start_date is not None]
        cands.sort(key=lambda f: (f.end_date - f.start_date).days, reverse=True)  # longest period ending at the balance date
    return cands[0] if cands else None


def build_items(facts: list, period_end: date) -> tuple[dict[str, Item], list[str]]:
    """Select, per canonical input, the fact that belongs to this filing's own period. Returns (items, warnings)."""
    items: dict[str, Item] = {}
    warnings: list[str] = []
    for name, (kind, concepts) in PRIMARY.items():
        for i, c in enumerate(concepts):
            f = _pick(facts, c, kind, period_end)
            if f is None:
                continue
            days = (f.end_date - f.start_date).days + 1 if f.start_date else None
            note = None
            if i > 0:
                note = f"proxy: {c} used because {concepts[0]} is not reported"
            if days is not None and days < MIN_PERIOD_DAYS:
                warnings.append(f"{name} covers {days} days, not a full year")
            items[name] = Item(name, float(f.value), ["ifrs-full:" + c], None, note, f.start_date.isoformat() if f.start_date else None, f.end_date.isoformat())
            break
    # debt: sum of the first option for which every concept is reported; leases are added when tagged separately
    for label, cs in DEBT_OPTIONS:
        got = [(_pick(facts, c, "I", period_end), c) for c in cs]
        if all(f for f, _ in got):
            val = sum(float(f.value) for f, _ in got)
            concepts = ["ifrs-full:" + c for _, c in got]
            formula = " + ".join(cs)
            lease = [(_pick(facts, c, "I", period_end), c) for c in LEASES]
            note = "lease liabilities not reported separately: debt excludes them or includes them inside the line above"
            if all(f for f, _ in lease):
                val += sum(float(f.value) for f, _ in lease)
                concepts += ["ifrs-full:" + c for _, c in lease]
                formula += " + " + " + ".join(LEASES)
                note = "lease liabilities are added; if the issuer already includes them in the financial-liabilities line, debt is overstated"
            items["debt"] = Item("debt", val, concepts, derived=f"{label}: {formula}", note=note, end=period_end.isoformat())
            break
    return items, warnings


def finalize(items: dict[str, Item]) -> dict[str, Item]:
    """Add derived inputs (never overrides a reported value). Returns a new dict."""
    it = dict(items)
    v = lambda n: it[n].value if n in it else None  # noqa: E731
    if "total_liabilities" not in it and v("total_assets") is not None and v("equity") is not None:
        it["total_liabilities"] = Item("total_liabilities", v("total_assets") - v("equity"), ["ifrs-full:Assets", "ifrs-full:Equity"], "Assets - Equity (Liabilities is not tagged)", end=it["total_assets"].end)
    if "gross_profit" not in it and v("revenue") is not None and v("cost_of_sales") is not None:
        it["gross_profit"] = Item("gross_profit", v("revenue") - v("cost_of_sales"), ["ifrs-full:Revenue", "ifrs-full:CostOfSales"], "Revenue - CostOfSales (GrossProfit is not tagged)", start=it["revenue"].start, end=it["revenue"].end)
    if v("operating_profit") is not None:
        it["ebit"] = Item("ebit", v("operating_profit"), it["operating_profit"].concepts, "= operating profit (ProfitLossFromOperatingActivities)", start=it["operating_profit"].start, end=it["operating_profit"].end)
        if v("depreciation_amortisation") is not None:
            it["ebitda"] = Item(
                "ebitda", v("operating_profit") + v("depreciation_amortisation"),
                ["ifrs-full:ProfitLossFromOperatingActivities", "ifrs-full:DepreciationAndAmortisationExpense"],
                "operating profit + depreciation and amortisation", start=it["operating_profit"].start, end=it["operating_profit"].end,
            )
    if v("debt") is not None and v("cash") is not None:
        it["net_debt"] = Item("net_debt", v("debt") - v("cash"), it["debt"].concepts + it["cash"].concepts, "debt - cash and cash equivalents", end=it["debt"].end)
    return it


def _div(items, key, label, formula, unit, num, den, scale=1.0, positive_den=True, note=None) -> Ratio:
    """num and den are input names (strings) or callables returning a value. Missing inputs and bad denominators give value=None with a reason."""
    names = [n for n in (num, den) if isinstance(n, str)]
    missing = [n for n in names if n not in items]
    if missing:
        return Ratio(key, label, formula, unit, None, reason="missing inputs: " + ", ".join(missing), note=note)
    a, b = items[num].value, items[den].value
    inputs = {num: a, den: b}
    if (b <= 0) if positive_den else (b == 0):
        return Ratio(key, label, formula, unit, None, inputs, reason=f"{den} is zero or negative", note=note)
    return Ratio(key, label, formula, unit, a / b * scale, inputs, note=note)


def altman_z(items: dict[str, Item], sector_type: str) -> Ratio:
    label, unit = "Altman Z' (1983, private-firm version)", "score"
    formula = "0.717*X1 + 0.847*X2 + 3.107*X3 + 0.420*X4 + 0.998*X5; X1=(CA-CL)/TA, X2=RE/TA, X3=EBIT/TA, X4=Equity/Liabilities, X5=Revenue/TA"
    if sector_type == "financial":
        return Ratio("altman_z", label, formula, unit, None, reason="not applicable to financial companies")
    need = ["current_assets", "current_liabilities", "total_assets", "retained_earnings", "ebit", "equity", "total_liabilities", "revenue"]
    missing = [n for n in need if n not in items]
    if missing:
        return Ratio("altman_z", label, formula, unit, None, reason="missing inputs: " + ", ".join(missing))
    v = {n: items[n].value for n in need}
    if v["total_assets"] <= 0 or v["total_liabilities"] <= 0:
        return Ratio("altman_z", label, formula, unit, None, v, reason="total assets or liabilities not positive")
    x = {
        "X1": (v["current_assets"] - v["current_liabilities"]) / v["total_assets"],
        "X2": v["retained_earnings"] / v["total_assets"],
        "X3": v["ebit"] / v["total_assets"],
        "X4": v["equity"] / v["total_liabilities"],
        "X5": v["revenue"] / v["total_assets"],
    }
    z = 0.717 * x["X1"] + 0.847 * x["X2"] + 3.107 * x["X3"] + 0.420 * x["X4"] + 0.998 * x["X5"]
    zone = "distress" if z < 1.23 else "grey" if z <= 2.90 else "safe"
    return Ratio("altman_z", label, formula, unit, z, v, detail={"components": x, "zone": zone, "cutoffs": {"distress_below": 1.23, "safe_above": 2.90}},
                 note="Calibrated on manufacturing firms; book values; indicative only.")


def compute_ratios(items: dict[str, Item], sector_type: str = "non_financial") -> dict[str, Ratio]:
    it = finalize(items)
    R: dict[str, Ratio] = {}

    def add(r: Ratio) -> None:
        R[r.key] = r

    d = lambda *a, **k: add(_div(it, *a, **k))  # noqa: E731
    # liquidity
    d("current_ratio", "Current ratio", "current assets / current liabilities", "x", "current_assets", "current_liabilities")
    if all(n in it for n in ("current_assets", "inventories", "current_liabilities")) and it["current_liabilities"].value > 0:
        a, i, c = it["current_assets"].value, it["inventories"].value, it["current_liabilities"].value
        add(Ratio("quick_ratio", "Quick ratio", "(current assets - inventories) / current liabilities", "x", (a - i) / c, {"current_assets": a, "inventories": i, "current_liabilities": c}))
    else:
        miss = [n for n in ("current_assets", "inventories", "current_liabilities") if n not in it]
        add(Ratio("quick_ratio", "Quick ratio", "(current assets - inventories) / current liabilities", "x", None, reason=("missing inputs: " + ", ".join(miss)) if miss else "current_liabilities is zero or negative"))
    d("cash_ratio", "Cash ratio", "cash and equivalents / current liabilities", "x", "cash", "current_liabilities")
    # leverage
    d("debt_to_equity", "Debt to equity", "debt / equity", "x", "debt", "equity")
    if "equity" in it and it["equity"].value <= 0 and "debt" in it:
        R["debt_to_equity"].extreme = "worst"
    d("equity_ratio", "Equity ratio", "equity / total assets", "%", "equity", "total_assets", 100.0)
    d("liabilities_to_assets", "Liabilities to assets", "total liabilities / total assets", "%", "total_liabilities", "total_assets", 100.0)
    nd = _div(it, "net_debt_to_ebitda", "Net debt to EBITDA", "(debt - cash) / EBITDA", "x", "net_debt", "ebitda")
    if nd.value is None and "net_debt" in it and "ebitda" in it and it["ebitda"].value <= 0 and it["net_debt"].value > 0:
        nd.extreme = "worst"
    add(nd)
    # coverage
    ic = _div(it, "interest_coverage", "Interest coverage", "EBIT / interest expense", "x", "ebit", "interest_expense")
    if "interest_expense" in it and it["interest_expense"].concepts == ["ifrs-full:FinanceCosts"]:
        ic.note = "interest expense is approximated by FinanceCosts, which is broader than interest"
    add(ic)
    # margins and returns
    d("gross_margin", "Gross margin", "gross profit / revenue", "%", "gross_profit", "revenue", 100.0)
    d("operating_margin", "Operating margin", "operating profit / revenue", "%", "operating_profit", "revenue", 100.0)
    d("ebitda_margin", "EBITDA margin", "EBITDA / revenue", "%", "ebitda", "revenue", 100.0)
    d("net_margin", "Net margin", "net income / revenue", "%", "net_income", "revenue", 100.0)
    d("roe", "Return on equity", "net income / equity (year-end)", "%", "net_income", "equity", 100.0)
    d("roa", "Return on assets", "net income / total assets (year-end)", "%", "net_income", "total_assets", 100.0)
    # activity
    d("asset_turnover", "Asset turnover", "revenue / total assets", "x", "revenue", "total_assets")
    d("inventory_turnover", "Inventory turnover", "cost of sales / inventories", "x", "cost_of_sales", "inventories")
    d("receivable_days", "Receivable days", "receivables / revenue * 365", "days", "receivables", "revenue", 365.0)
    d("payable_days", "Payable days", "payables / cost of sales * 365", "days", "payables", "cost_of_sales", 365.0)
    d("cfo_to_debt", "Operating cash flow to debt", "operating cash flow / debt", "%", "operating_cash_flow", "debt", 100.0)
    add(altman_z(it, sector_type))
    return R


def items_to_dict(items: dict[str, Item]) -> dict:
    return {k: asdict(v) for k, v in items.items()}


def ratios_to_dict(r: dict[str, Ratio]) -> dict:
    return {k: asdict(v) for k, v in r.items()}
