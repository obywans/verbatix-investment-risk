"""Glue between stored filings and the pure analytics: load facts, compute, persist baseline score runs."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Company, Fact, Filing, ScoreRun
from app.services.ratios import Item, build_items, finalize, items_to_dict, ratios_to_dict
from app.services.scoring import METHODOLOGY_VERSION, analyze


def filing_items(db: Session, filing: Filing) -> tuple[dict[str, Item], list[str]]:
    facts = db.scalars(select(Fact).where(Fact.filing_id == filing.id)).all()
    items, warnings = build_items(facts, filing.period_end)
    if filing.accounting_standard != "IFRS":
        warnings.append("filing does not use the IFRS taxonomy: standard concepts are not available")
    if filing.conflicts:
        warnings.append(f"{filing.conflicts} fact(s) with conflicting values were dropped at ingestion")
    return items, warnings


def analyze_filing(db: Session, company: Company, filing: Filing) -> dict:
    items, warnings = filing_items(db, filing)
    ratios, score = analyze(items, company.sector_type)
    full = finalize(items)
    return {
        "company_id": company.id, "filing_id": filing.id, "period_end": filing.period_end.isoformat(), "currency": filing.currency,
        "sector_type": company.sector_type, "warnings": warnings, "items": items_to_dict(full), "ratios": ratios_to_dict(ratios), "score": score,
    }


def save_baseline(db: Session, company: Company, filing: Filing, user_id: int | None = None) -> tuple[ScoreRun, dict]:
    res = analyze_filing(db, company, filing)
    sc = res["score"]
    db.execute(delete(ScoreRun).where(ScoreRun.filing_id == filing.id, ScoreRun.kind == "baseline", ScoreRun.methodology_version == METHODOLOGY_VERSION))
    run = ScoreRun(company_id=company.id, filing_id=filing.id, kind="baseline", methodology_version=METHODOLOGY_VERSION, score=sc["score"],
                   rating=sc["rating"], confidence=sc["confidence"], result=res, user_id=user_id)
    db.add(run)
    db.flush()
    return run, res
