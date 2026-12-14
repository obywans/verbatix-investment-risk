"""Project cash-flow model: NPV, IRR and payback of ONE investment project from its signed cash-flow lines. A calculation, no AI.

The discount rate is an input stored on the model. The tool never chooses it. Formulas: docs/METHODOLOGY.md, section 9.
"""

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field

CATEGORIES = ("revenue", "operating_cost", "capex", "tax", "working_capital", "terminal_value", "other")
Category = Literal["revenue", "operating_cost", "capex", "tax", "working_capital", "terminal_value", "other"]
LABEL = "Calculation (not an AI interpretation)"


class ProjectScenario(BaseModel):
    revenue_pct: float = Field(0.0, ge=-100, le=500, description="Percent change applied to every revenue line")
    operating_cost_pct: float = Field(0.0, ge=-100, le=500, description="Percent change applied to every operating_cost line")
    capex_pct: float = Field(0.0, ge=-100, le=500, description="Percent change applied to every capex line")
    discount_rate: float | None = Field(None, ge=0, le=1, description="Replaces the stored discount rate (decimal: 0.10 = 10 percent)")


def scenario_applied(p: ProjectScenario | None) -> dict:
    return {k: v for k, v in (p.model_dump() if p else {}).items() if v not in (0, 0.0, None)}


def net_flows(lines: list[tuple[int, str, float]], p: ProjectScenario | None = None) -> list[float]:
    """Net cash flow per period 0..max period (periods without lines are 0). Lines are (period, category, signed amount)."""
    pct = {"revenue": p.revenue_pct, "operating_cost": p.operating_cost_pct, "capex": p.capex_pct} if p else {}
    acc: dict[int, float] = defaultdict(float)
    for period, cat, amount in lines:
        acc[period] += amount * (1 + pct.get(cat, 0.0) / 100)
    return [acc[t] for t in range(max(acc) + 1)] if acc else []


def npv(rate: float, flows: list[float]) -> float:
    """Sum of CF_t / (1+rate)^t. Period 0 is not discounted."""
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))


def irr(flows: list[float]) -> tuple[float | None, str | None]:
    """Rate where NPV = 0, found by bisection on [-99 percent, 1000 percent]. Returns (value, note); value is None when it cannot be found."""
    signs = [cf > 0 for cf in flows if cf != 0]
    changes = sum(a != b for a, b in zip(signs, signs[1:], strict=False))
    if changes == 0:
        return None, "IRR is undefined: the net cash flows never change sign (no investment outflow followed by inflows, or the reverse)."
    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo == 0:
        return lo, None
    if f_lo * f_hi > 0:
        return None, "IRR not found: NPV does not cross zero between -99 percent and 1000 percent."
    for _ in range(300):
        mid = (lo + hi) / 2
        f_mid = npv(mid, flows)
        if f_mid == 0 or hi - lo < 1e-13:
            break
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    note = f"The net cash flows change sign {changes} times, so more than one IRR can exist. The value shown is the one bisection found." if changes > 1 else None
    return (lo + hi) / 2, note


def payback_years(flows: list[float]) -> float | None:
    """Years until the cumulative net cash flow reaches 0, linear inside the period. None when it is not recovered within the horizon."""
    cum = 0.0
    for t, cf in enumerate(flows):
        if cum + cf >= 0 and (cum < 0 or t == 0):
            return float(t) if t == 0 else round((t - 1) + (-cum) / cf, 6)
        cum += cf
    return None


def evaluate(lines: list[tuple[int, str, float]], rate: float, currency: str, p: ProjectScenario | None = None) -> dict:
    rate = p.discount_rate if p is not None and p.discount_rate is not None else rate
    flows = net_flows(lines, p)
    pct = {"revenue": p.revenue_pct, "operating_cost": p.operating_cost_pct, "capex": p.capex_pct} if p else {}
    out_t0 = sum(a * (1 + pct.get(c, 0.0) / 100) for t, c, a in lines if t == 0 and a * (1 + pct.get(c, 0.0) / 100) < 0)
    i, note = irr(flows) if flows else (None, "No cash-flow lines.")
    return {
        "label": LABEL,
        "inputs": {"currency": currency, "discount_rate": rate, "periods": len(flows), "line_count": len(lines)},
        "flows": [{"period": t, "net_cash_flow": round(cf, 4)} for t, cf in enumerate(flows)],
        "total_outflow_t0": round(out_t0, 4),
        "npv": round(npv(rate, flows), 4) if flows else None,
        "irr": round(i, 8) if i is not None else None,
        "irr_reason": note,
        "payback_years": payback_years(flows),
        "scenario_applied": scenario_applied(p),
    }
