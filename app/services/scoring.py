"""Risk score: weighted average of linear sub-scores, renormalised over the metrics that could be computed.

0 = lowest risk, 100 = highest risk. Missing metrics lower the confidence and are listed; they are never guessed.
"""

from dataclasses import dataclass

from app.services.ratios import Item, Ratio, compute_ratios

METHODOLOGY_VERSION = "1.0"
MIN_WEIGHT_FOR_SCORE = 30.0  # below this share of the total weight no score is issued


@dataclass(frozen=True)
class Metric:
    key: str
    component: str
    weight: float
    good: float  # value that earns sub-score 0
    bad: float  # value that earns sub-score 100 (linear in between, clamped)


METRICS = [
    Metric("current_ratio", "liquidity", 12, 1.5, 0.8),
    Metric("quick_ratio", "liquidity", 8, 1.0, 0.5),
    Metric("net_debt_to_ebitda", "leverage", 15, 1.0, 5.0),
    Metric("debt_to_equity", "leverage", 10, 0.5, 3.0),
    Metric("equity_ratio", "leverage", 5, 40.0, 10.0),
    Metric("interest_coverage", "coverage", 20, 8.0, 1.5),
    Metric("operating_margin", "profitability", 8, 15.0, 0.0),
    Metric("roa", "profitability", 6, 6.0, 0.0),
    Metric("net_margin", "profitability", 6, 10.0, 0.0),
    Metric("altman_z", "distress", 10, 2.90, 1.23),
]
TOTAL_WEIGHT = sum(m.weight for m in METRICS)
BANDS = [(25, "low"), (50, "moderate"), (75, "elevated"), (100.01, "high")]
LIMITATIONS = [
    "Annual statements only: values can be up to a year old.",
    "Thresholds are fixed analyst conventions, not calibrated on default data.",
    "Year-end balances are used for returns and turnovers; no averaging.",
    "Altman Z' was calibrated on manufacturing firms and book values; it is a screening aid, not a default probability.",
]


def subscore(value: float, good: float, bad: float) -> float:
    t = (value - good) / (bad - good)
    return round(100.0 * min(1.0, max(0.0, t)), 2)


def rating(score: float | None) -> str:
    if score is None:
        return "insufficient_data"
    return next(name for limit, name in BANDS if score < limit)


def confidence_label(c: float) -> str:
    return "high" if c >= 0.8 else "medium" if c >= 0.5 else "low"


def score_ratios(ratios: dict[str, Ratio]) -> dict:
    used, missing = [], []
    for m in METRICS:
        r = ratios.get(m.key)
        if r is None:
            missing.append({"key": m.key, "weight": m.weight, "reason": "ratio not computed"})
        elif r.value is not None:
            used.append({"key": m.key, "component": m.component, "weight": m.weight, "value": r.value, "good": m.good, "bad": m.bad,
                         "subscore": subscore(r.value, m.good, m.bad), "extreme": None, "formula": r.formula, "inputs": r.inputs})
        elif r.extreme == "worst":
            used.append({"key": m.key, "component": m.component, "weight": m.weight, "value": None, "good": m.good, "bad": m.bad,
                         "subscore": 100.0, "extreme": "worst", "formula": r.formula, "inputs": r.inputs, "reason": r.reason})
        else:
            missing.append({"key": m.key, "weight": m.weight, "reason": r.reason or "not computable"})
    wsum = sum(u["weight"] for u in used)
    conf = round(wsum / TOTAL_WEIGHT, 3)
    score = round(sum(u["weight"] * u["subscore"] for u in used) / wsum, 2) if wsum >= MIN_WEIGHT_FOR_SCORE else None
    for u in used:
        u["contribution"] = round(u["weight"] * u["subscore"] / wsum, 2) if score is not None else None
    comps: dict[str, dict] = {}
    for u in used:
        c = comps.setdefault(u["component"], {"weight": 0.0, "weighted": 0.0})
        c["weight"] += u["weight"]
        c["weighted"] += u["weight"] * u["subscore"]
    components = {k: {"weight_used": v["weight"], "subscore": round(v["weighted"] / v["weight"], 2)} for k, v in comps.items()}
    expl = []
    if score is None:
        expl.append(f"Only {wsum:.0f} of {TOTAL_WEIGHT:.0f} weight points could be computed (minimum {MIN_WEIGHT_FOR_SCORE:.0f}): no score issued.")
    else:
        top = sorted(used, key=lambda u: u["contribution"], reverse=True)[:3]
        expl.append(f"Score {score} ({rating(score)}) from {len(used)} of {len(METRICS)} metrics covering {wsum:.0f}/{TOTAL_WEIGHT:.0f} weight points.")
        expl.append("Largest contributions: " + "; ".join(f"{t['key']} {t['contribution']}" for t in top) + ".")
    if missing:
        expl.append("Not computed: " + ", ".join(m["key"] for m in missing) + ". Confidence is reduced accordingly.")
    return {
        "methodology_version": METHODOLOGY_VERSION, "score": score, "rating": rating(score), "confidence": conf, "confidence_label": confidence_label(conf),
        "metrics": used, "missing": missing, "components": components, "explanation": expl, "limitations": LIMITATIONS,
    }


def analyze(items: dict[str, Item], sector_type: str = "non_financial") -> tuple[dict[str, Ratio], dict]:
    ratios = compute_ratios(items, sector_type)
    return ratios, score_ratios(ratios)
