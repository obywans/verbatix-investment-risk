import csv
import io
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from app.deps import DB, CurrentUser, Writer, get_or_404
from app.models import ProjectCashLine, ProjectModel
from app.schemas import MAX_LINES, ProjectCreate, ProjectOut
from app.services.project_model import CATEGORIES, ProjectScenario, evaluate

router = APIRouter(prefix="/api/projects", tags=["projects"])

MAX_CSV_BYTES = 1_000_000
CSV_COLUMNS = {"period", "category", "label", "amount"}


def parse_csv(raw: bytes) -> list[dict]:
    """Validates every row and rejects the whole file with the row numbers (row 1 = header) when any row is bad."""
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(413, f"CSV larger than {MAX_CSV_BYTES} bytes")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must be UTF-8 text") from None
    reader = csv.DictReader(io.StringIO(text))
    if set(reader.fieldnames or []) != CSV_COLUMNS:
        raise HTTPException(422, f"CSV columns must be exactly: period,category,label,amount. Found: {','.join(reader.fieldnames or []) or 'none'}")
    rows, errors = [], []
    for n, r in enumerate(reader, start=2):
        if len(rows) + len(errors) >= MAX_LINES:
            raise HTTPException(422, f"CSV has more than {MAX_LINES} rows")
        problems = []
        period = r["period"].strip() if r["period"] else ""
        if not period.isascii() or not period.isdigit() or int(period) > 200:
            problems.append("period must be an integer from 0 to 200")
        if (r["category"] or "").strip() not in CATEGORIES:
            problems.append(f"category must be one of {', '.join(CATEGORIES)}")
        try:
            amount = Decimal((r["amount"] or "").strip())
            if not amount.is_finite() or abs(amount) >= Decimal("1e15"):
                raise InvalidOperation
        except InvalidOperation:
            problems.append("amount must be a finite number below 1e15")
        label = (r["label"] or "").strip()
        if len(label) > 200 or None in r:
            problems.append("label longer than 200 characters" if len(label) > 200 else "row has more fields than the header")
        if problems:
            errors.append(f"row {n}: " + "; ".join(problems))
        else:
            rows.append({"period": int(period), "category": r["category"].strip(), "label": label, "amount": amount})
    if errors:
        raise HTTPException(422, "CSV rejected, nothing stored. " + " | ".join(errors[:20]) + (f" | and {len(errors) - 20} more" if len(errors) > 20 else ""))
    if not rows:
        raise HTTPException(422, "CSV has no data rows")
    return rows


def _out(m: ProjectModel) -> ProjectOut:
    o = ProjectOut.model_validate(m)
    o.line_count = len(m.lines)
    return o


@router.post("", status_code=201, response_model=ProjectOut)
def create_project(body: ProjectCreate, db: DB, user: Writer):
    m = ProjectModel(name=body.name, currency=body.currency.upper(), discount_rate=body.discount_rate, created_by=user.id,
                     lines=[ProjectCashLine(**ln.model_dump()) for ln in body.lines])
    db.add(m)
    db.commit()
    return _out(m)


@router.post("/{project_id}/lines/csv", response_model=ProjectOut)
async def upload_lines(project_id: int, request: Request, db: DB, _: Writer):
    """Body = the CSV text (Content-Type text/csv). It REPLACES all lines of the model."""
    m = get_or_404(db, ProjectModel, project_id, "Project")
    raw = await request.body()  # shortcut: the size is checked after reading, fine for a 1 MB limit behind a proxy
    rows = parse_csv(raw)
    m.lines = [ProjectCashLine(**r) for r in rows]
    db.commit()
    return _out(m)


@router.get("", response_model=list[ProjectOut])
def list_projects(db: DB, _: CurrentUser):
    counts = dict(db.execute(select(ProjectCashLine.model_id, func.count()).group_by(ProjectCashLine.model_id)).all())
    out = []
    for m in db.scalars(select(ProjectModel).order_by(ProjectModel.id.desc())).all():
        out.append(ProjectOut(id=m.id, name=m.name, currency=m.currency, discount_rate=float(m.discount_rate), created_at=m.created_at, line_count=counts.get(m.id, 0)))
    return out


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: DB, _: CurrentUser):
    return _out(get_or_404(db, ProjectModel, project_id, "Project"))


@router.post("/{project_id}/evaluate")
def evaluate_project(project_id: int, db: DB, _: CurrentUser, body: ProjectScenario | None = None):
    m = get_or_404(db, ProjectModel, project_id, "Project")
    lines = [(ln.period, ln.category, float(ln.amount)) for ln in m.lines]
    rate = float(m.discount_rate)
    return {"project_id": m.id, "name": m.name, "base": evaluate(lines, rate, m.currency), "scenario": evaluate(lines, rate, m.currency, body or ProjectScenario())}


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, db: DB, _: Writer):
    db.delete(get_or_404(db, ProjectModel, project_id, "Project"))
    db.commit()
