"""Evidence-based report: every figure shows its concept, period, source filing, source URL and retrieval date."""

from datetime import UTC, datetime
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AiSummary, Alert, Company, Filing, MacroObs, MacroSeries, ScoreRun
from app.services.ai import LABEL as AI_LABEL

HTML_CSS = (
    "body{font:14px/1.45 system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#1a2230}"
    "table{border-collapse:collapse;width:100%;margin:.5em 0 1.2em}th,td{border:1px solid #cfd6e0;padding:4px 7px;text-align:left;vertical-align:top;font-size:12.5px}"
    "th{background:#eef2f7}.calc{border-left:5px solid #1f6f43;padding-left:.8em}.ai{border-left:5px solid #b3541e;padding:.2em .8em;background:#fff7f0}"
    ".tag{display:inline-block;font-size:11px;font-weight:700;padding:1px 7px;border-radius:9px;color:#fff}.tag.calc{background:#1f6f43;border:0;padding:1px 7px}.tag.ai{background:#b3541e}"
    "code{font-size:12px}"
)


def fmt(v, unit: str = "") -> str:
    if v is None:
        return "n/a"
    if isinstance(v, (int, float)):
        if abs(v) >= 1e6:
            return f"{v:,.0f}"
        return f"{v:,.4g}" + (" " + unit if unit in ("%", "x", "days") else "")
    return str(v)


def build_blocks(db: Session, company: Company, filing: Filing, now: datetime | None = None) -> list[tuple]:
    from app.services.analysis import analyze_filing

    res = analyze_filing(db, company, filing)
    sc = res["score"]
    B: list[tuple] = [("h1", f"Investment risk report: {company.name}")]
    B.append(("p", f"LEI {company.lei} | country {company.country or 'n/a'} | sector type {company.sector_type} | period end {filing.period_end} | currency {filing.currency or 'n/a'} | "
                   f"generated {(now or datetime.now(UTC)).strftime('%Y-%m-%d %H:%M UTC')} | methodology {sc['methodology_version']}"))
    B.append(("calc_start", "Calculated"))
    B.append(("h2", "1. Risk score"))
    B.append(("p", f"Score: {fmt(sc['score'])} / 100 (0 = lowest risk) | rating: {sc['rating']} | confidence: {sc['confidence']} ({sc['confidence_label']})"))
    B.append(("ul", sc["explanation"]))
    B.append(("table", ["Metric", "Component", "Value", "Good at", "Bad at", "Sub-score", "Weight", "Contribution", "Formula"],
              [[m["key"], m["component"], fmt(m["value"]) if m["value"] is not None else f"undefined ({m['extreme']} case)", m["good"], m["bad"], m["subscore"], m["weight"],
                m["contribution"], m["formula"]] for m in sc["metrics"]]))
    if sc["missing"]:
        B.append(("h3", "Missing data (reduces confidence)"))
        B.append(("table", ["Metric", "Weight", "Reason"], [[m["key"], m["weight"], m["reason"]] for m in sc["missing"]]))
    B.append(("h2", "2. Ratios"))
    B.append(("table", ["Ratio", "Value", "Formula", "Inputs", "Note"],
              [[r["label"], fmt(r["value"], r["unit"]) if r["value"] is not None else f"n/a ({r['reason']})", r["formula"],
                ", ".join(f"{k}={v:,.4g}" for k, v in r["inputs"].items()), r["note"] or ""] for r in res["ratios"].values()]))
    B.append(("h2", "3. Evidence: source figures"))
    B.append(("p", f"Source filing {filing.fxo_id} (ESEF, xBRL-JSON) downloaded from {filing.source_url} on {filing.retrieved_at:%Y-%m-%d %H:%M UTC}; SHA-256 of the file: {filing.content_sha256}. "
                   f"Human-readable report: {filing.report_url or 'n/a'}."))
    B.append(("table", ["Input", f"Value ({filing.currency})", "IFRS concept(s)", "Derivation", "Period", "Source filing", "Retrieved"],
              [[k, f"{i['value']:,.0f}", ", ".join(c.replace("ifrs-full:", "") for c in i["concepts"]), (i["derived"] or "") + (" | " + i["note"] if i["note"] else ""),
                f"{i['start'] + ' to ' if i['start'] else ''}{i['end'] or ''}", filing.fxo_id, f"{filing.retrieved_at:%Y-%m-%d}"] for k, i in res["items"].items()]))
    if res["warnings"]:
        B.append(("ul", ["Warning: " + w for w in res["warnings"]]))
    hist = db.scalars(select(ScoreRun).where(ScoreRun.company_id == company.id, ScoreRun.kind == "baseline").order_by(ScoreRun.created_at)).all()
    fper = {f.id: f for f in db.scalars(select(Filing).where(Filing.company_id == company.id)).all()}
    B.append(("h2", "4. Score history (one value per filing)"))
    B.append(("table", ["Period end", "Score", "Rating", "Confidence", "Source filing"],
              [[fper[h.filing_id].period_end, fmt(float(h.score)) if h.score is not None else "n/a", h.rating, float(h.confidence), fper[h.filing_id].fxo_id]
               for h in sorted(hist, key=lambda h: fper[h.filing_id].period_end)]))
    B.append(("h2", "5. Macro context (not part of the score)"))
    rows = []
    for s in db.scalars(select(MacroSeries).where((MacroSeries.source == "ECB") | (MacroSeries.area == company.country)).order_by(MacroSeries.source, MacroSeries.name)).all():
        o = db.scalar(select(MacroObs).where(MacroObs.series_id == s.id).order_by(MacroObs.obs_date.desc()).limit(1))
        if o:
            rows.append([s.source, s.name, o.period, f"{float(o.value):.4g} {s.unit or ''}", s.source_url, f"{s.last_retrieved_at:%Y-%m-%d}"])
    B.append(("table", ["Source", "Series", "Period", "Latest value", "URL", "Retrieved"], rows) if rows else ("p", "No macro series ingested."))
    sc_run = db.scalar(select(ScoreRun).where(ScoreRun.filing_id == filing.id, ScoreRun.kind == "scenario").order_by(ScoreRun.created_at.desc()).limit(1))
    B.append(("h2", "6. Latest stress scenario"))
    if sc_run:
        r = sc_run.result
        B.append(("p", f"Parameters: {sc_run.params}. Score {r['base']['score']} -> {r['stressed']['score']} (delta {r['score_delta']}). Run {sc_run.created_at:%Y-%m-%d %H:%M UTC}."))
        B.append(("ul", r["applied"] + ["Not computable: " + x for x in r["not_computable"]]))
    else:
        B.append(("p", "No scenario run for this filing."))
    alerts = db.scalars(select(Alert).where(Alert.company_id == company.id, Alert.status != "closed").order_by(Alert.created_at.desc())).all()
    B.append(("h2", "7. Open alerts"))
    B.append(("table", ["Created", "Severity", "Status", "Message"], [[a.created_at.strftime("%Y-%m-%d %H:%M"), a.severity, a.status, a.message] for a in alerts]) if alerts else ("p", "None."))
    B.append(("h2", "8. Limitations"))
    B.append(("ul", sc["limitations"]))
    B.append(("calc_end", ""))
    ai = db.scalar(select(AiSummary).where(AiSummary.filing_id == filing.id).order_by(AiSummary.created_at.desc()).limit(1))
    B.append(("ai_start", AI_LABEL))
    B.append(("h2", "9. " + AI_LABEL))
    B.append(("p", f"{ai.text}\n\nProvider {ai.provider}, model {ai.model}, {ai.created_at:%Y-%m-%d %H:%M UTC}. Generated text: verify against the calculated sections above." if ai else "No AI interpretation stored for this filing."))
    B.append(("ai_end", ""))
    return B


def render_html(blocks: list[tuple]) -> str:
    out = ["<!doctype html><html><head><meta charset='utf-8'><title>Investment risk report</title><style>" + HTML_CSS + "</style></head><body>"]
    for b in blocks:
        t = b[0]
        if t in ("h1", "h2", "h3"):
            out.append(f"<{t}>{escape(b[1])}</{t}>")
        elif t == "p":
            out.append("<p>" + escape(b[1]).replace("\n", "<br>") + "</p>")
        elif t == "ul":
            out.append("<ul>" + "".join(f"<li>{escape(str(x))}</li>" for x in b[1]) + "</ul>")
        elif t == "table":
            out.append("<table><tr>" + "".join(f"<th>{escape(str(h))}</th>" for h in b[1]) + "</tr>"
                       + "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in row) + "</tr>" for row in b[2]) + "</table>")
        elif t == "calc_start":
            out.append(f"<div class='calc'><span class='tag calc'>{escape(b[1])}</span>")
        elif t == "ai_start":
            out.append(f"<div class='ai'><span class='tag ai'>{escape(b[1])}</span>")
        elif t in ("calc_end", "ai_end"):
            out.append("</div>")
    out.append("</body></html>")
    return "\n".join(out)


def render_markdown(blocks: list[tuple]) -> str:
    cell = lambda c: str(c).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    out = []
    for b in blocks:
        t = b[0]
        if t in ("h1", "h2", "h3"):
            out.append("#" * int(t[1]) + " " + b[1])
        elif t == "p":
            out.append(b[1])
        elif t == "ul":
            out.append("\n".join(f"- {x}" for x in b[1]))
        elif t == "table":
            out.append("| " + " | ".join(cell(h) for h in b[1]) + " |\n|" + "---|" * len(b[1]) + "\n" + "\n".join("| " + " | ".join(cell(c) for c in row) + " |" for row in b[2]))
        elif t in ("calc_start", "ai_start"):
            out.append(f"> **[{b[1]}]**" + (" Deterministic figures below." if t == "calc_start" else " Everything in this section is generated text, not a calculation."))
    return "\n\n".join(out) + "\n"
