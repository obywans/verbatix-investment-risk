"""Pro-forma stress scenarios applied to one filing's primary inputs. The assumptions are explicit parameters, echoed in the result."""

from copy import deepcopy

from pydantic import BaseModel, Field

from app.services.ratios import Item, finalize
from app.services.scoring import analyze


class ScenarioParams(BaseModel):
    revenue_change_pct: float = Field(0.0, ge=-100, le=500, description="Change of revenue in percent (negative = fall)")
    cost_offset_share: float = Field(0.0, ge=0, le=1, description="Share of a revenue change absorbed by lower/higher costs (0 = all costs fixed)")
    rate_shock_bp: float = Field(0.0, ge=-1000, le=2000, description="Parallel move of interest rates in basis points")
    floating_debt_share: float = Field(1.0, ge=0, le=1, description="Share of debt that reprices with rates")
    fx_depreciation_pct: float = Field(0.0, ge=-100, le=100, description="Depreciation of the reporting currency against foreign currencies, percent")
    foreign_debt_share: float = Field(0.0, ge=0, le=1, description="Share of debt denominated in foreign currency (not tagged in ESEF; declared by the analyst)")
    foreign_revenue_share: float = Field(0.0, ge=0, le=1, description="Share of revenue in foreign currency (declared by the analyst)")
    tax_rate: float = Field(0.0, ge=0, le=1, description="Tax shield on changes in profit (0 = none, conservative)")


def _set(items: dict[str, Item], name: str, delta: float, why: str) -> None:
    it = items.get(name)
    if it is not None:
        it.value += delta
        it.derived = (it.derived + "; " if it.derived else "") + f"scenario: {delta:+,.0f} ({why})"


def apply_scenario(base: dict[str, Item], p: ScenarioParams) -> tuple[dict[str, Item], list[str], list[str]]:
    """Returns (stressed primary items, applied effects, effects that could not be computed)."""
    it = deepcopy(base)
    applied: list[str] = []
    skipped: list[str] = []
    d_pre_tax = 0.0  # change in pre-tax profit
    d_rev = it["revenue"].value * p.revenue_change_pct / 100 if "revenue" in it else None
    if p.revenue_change_pct:
        if d_rev is None:
            skipped.append("revenue change: revenue is not reported")
        else:
            d_ebit = d_rev * (1 - p.cost_offset_share)
            _set(it, "revenue", d_rev, f"revenue {p.revenue_change_pct:+g}%")
            _set(it, "gross_profit", d_ebit, "gross profit follows revenue less offset costs")
            _set(it, "cost_of_sales", d_rev * p.cost_offset_share, "offset costs")
            _set(it, "operating_profit", d_ebit, "revenue shock")
            d_pre_tax += d_ebit
            applied.append(f"revenue {p.revenue_change_pct:+g}% with {p.cost_offset_share:.0%} of the change offset by costs: operating profit {d_ebit:+,.0f}")
    if p.rate_shock_bp:
        if "debt" not in it:
            skipped.append("rate shock: debt is not reported, so the interest effect is not computable")
        elif "interest_expense" not in it:
            skipped.append("rate shock: interest expense is not reported")
        else:
            d_int = it["debt"].value * p.floating_debt_share * p.rate_shock_bp / 10000
            _set(it, "interest_expense", d_int, f"{p.rate_shock_bp:+g} bp on {p.floating_debt_share:.0%} of debt")
            d_pre_tax -= d_int
            applied.append(f"rates {p.rate_shock_bp:+g} bp on {p.floating_debt_share:.0%} of debt: interest expense {d_int:+,.0f}")
    if p.fx_depreciation_pct:
        if not p.foreign_debt_share and not p.foreign_revenue_share:
            skipped.append("fx shock: no foreign-currency exposure declared; an FX move without exposure changes no ratio")
        else:
            if p.foreign_revenue_share:
                if d_rev is None:
                    skipped.append("fx shock on revenue: revenue is not reported")
                else:
                    base_rev = base["revenue"].value
                    d_fx = base_rev * p.foreign_revenue_share * p.fx_depreciation_pct / 100
                    _set(it, "revenue", d_fx, "FX translation of foreign revenue")
                    _set(it, "operating_profit", d_fx, "FX translation, costs held constant")
                    _set(it, "gross_profit", d_fx, "FX translation, costs held constant")
                    d_pre_tax += d_fx
                    applied.append(f"reporting currency {p.fx_depreciation_pct:+g}% on {p.foreign_revenue_share:.0%} foreign revenue: revenue and operating profit {d_fx:+,.0f}")
            if p.foreign_debt_share:
                if "debt" not in it:
                    skipped.append("fx shock on debt: debt is not reported")
                else:
                    d_debt = base["debt"].value * p.foreign_debt_share * p.fx_depreciation_pct / 100
                    _set(it, "debt", d_debt, "FX revaluation of foreign debt")
                    d_pre_tax -= d_debt  # revaluation loss; booked against equity and treated as pre-tax
                    applied.append(f"reporting currency {p.fx_depreciation_pct:+g}% on {p.foreign_debt_share:.0%} foreign debt: debt {d_debt:+,.0f}")
    d_ni = d_pre_tax * (1 - p.tax_rate)
    if d_pre_tax:
        _set(it, "profit_before_tax", d_pre_tax, "total pre-tax effect")
        _set(it, "net_income", d_ni, f"after tax rate {p.tax_rate:.0%}")
        # pro-forma balance sheet: the one-year result change moves equity, retained earnings and cash together
        for n in ("equity", "retained_earnings", "cash", "current_assets", "total_assets"):
            _set(it, n, d_ni, "pro-forma result effect")
        # a debt revaluation is not cash: undo the cash and asset effect of that part, keep it in equity
        if p.fx_depreciation_pct and p.foreign_debt_share and "debt" in base:
            reval = base["debt"].value * p.foreign_debt_share * p.fx_depreciation_pct / 100 * (1 - p.tax_rate)
            for n in ("cash", "current_assets", "total_assets"):
                _set(it, n, reval, "revaluation is not a cash flow")
    return it, applied, skipped


def run_scenario(base_items: dict[str, Item], sector_type: str, p: ScenarioParams) -> dict:
    # primary items only; derived ones (total_liabilities from Assets - Equity) are rebuilt from the stressed values
    primary = {k: v for k, v in base_items.items() if not (v.derived and k in ("total_liabilities", "gross_profit", "ebit", "ebitda", "net_debt"))}
    stressed, applied, skipped = apply_scenario(primary, p)
    stressed = {k: v for k, v in finalize(stressed).items()}
    b_ratios, b_score = analyze(base_items, sector_type)
    s_ratios, s_score = analyze(stressed, sector_type)
    deltas = {k: (None if b_ratios[k].value is None or s_ratios[k].value is None else s_ratios[k].value - b_ratios[k].value) for k in b_ratios}
    return {
        "params": p.model_dump(), "applied": applied, "not_computable": skipped,
        "base": {"score": b_score["score"], "rating": b_score["rating"], "confidence": b_score["confidence"], "ratios": {k: r.value for k, r in b_ratios.items()}},
        "stressed": {"score": s_score["score"], "rating": s_score["rating"], "confidence": s_score["confidence"], "ratios": {k: r.value for k, r in s_ratios.items()}, "detail": s_score},
        "deltas": deltas,
        "score_delta": None if b_score["score"] is None or s_score["score"] is None else round(s_score["score"] - b_score["score"], 2),
        "assumptions": ["Pro-forma on one year of reported figures; no second-order effects.", "FX exposure and floating-debt share are analyst inputs: ESEF does not tag them."],
    }
