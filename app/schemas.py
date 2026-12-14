from datetime import date, datetime
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.services.alerts import METRIC_KEYS
from app.services.project_model import Category

MAX_LINES = 5000


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=200)
    role: Literal["admin", "analyst", "viewer"]


class UserOut(ORM):
    id: int
    email: str
    role: str
    created_at: datetime


class IngestCompanyIn(BaseModel):
    lei: str = Field(pattern=r"^[A-Za-z0-9]{20}$", description="20-character Legal Entity Identifier")
    max_filings: int = Field(4, ge=1, le=10)
    refresh: bool = False


class IngestMacroIn(BaseModel):
    source: Literal["ECB", "WORLDBANK"] | None = None
    key: str | None = Field(None, pattern=r"^[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-+]+$", description="ECB flow/key, e.g. EXR/M.USD.EUR.SP00.A")
    country: str | None = Field(None, pattern=r"^[A-Za-z]{2}$")
    indicator: str | None = Field(None, pattern=r"^[A-Za-z0-9_.]{3,40}$")
    preset: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.preset:
            return self
        if self.source == "ECB" and self.key:
            return self
        if self.source == "WORLDBANK" and self.country and self.indicator:
            return self
        raise ValueError("give preset=true, or source=ECB with key, or source=WORLDBANK with country and indicator")


class CompanyOut(ORM):
    id: int
    lei: str
    name: str
    country: str | None
    sector_type: str
    monitored: bool
    source_url: str
    created_at: datetime


class CompanyPatch(BaseModel):
    sector_type: Literal["non_financial", "financial"] | None = None
    monitored: bool | None = None


class FilingOut(ORM):
    id: int
    fxo_id: str
    period_end: date
    currency: str | None
    accounting_standard: str
    source_url: str
    report_url: str | None
    content_sha256: str
    fact_count_total: int
    conflicts: int
    retrieved_at: datetime


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    company_id: int | None = None
    metric: str
    kind: Literal["threshold", "change"]
    operator: Literal["lt", "gt", "lte", "gte", "up", "down", "any"]
    threshold: float = Field(allow_inf_nan=False)
    change_mode: Literal["absolute", "percent"] | None = None
    severity: Literal["low", "medium", "high"] = "medium"
    webhook_url: AnyHttpUrl | None = None
    active: bool = True

    @field_validator("metric")
    @classmethod
    def _metric(cls, v):
        if v not in METRIC_KEYS:
            raise ValueError(f"unknown metric; use one of {', '.join(METRIC_KEYS)}")
        return v

    @model_validator(mode="after")
    def _combo(self):
        if self.kind == "threshold" and self.operator not in ("lt", "gt", "lte", "gte"):
            raise ValueError("threshold rules need operator lt, gt, lte or gte")
        if self.kind == "change":
            if self.operator not in ("up", "down", "any"):
                raise ValueError("change rules need operator up, down or any")
            if self.change_mode is None:
                raise ValueError("change rules need change_mode absolute or percent")
            if self.threshold < 0:
                raise ValueError("change threshold must be >= 0")
        return self


class RulePatch(BaseModel):
    active: bool | None = None
    severity: Literal["low", "medium", "high"] | None = None


class RuleOut(ORM):
    id: int
    name: str
    company_id: int | None
    metric: str
    kind: str
    operator: str
    threshold: float
    change_mode: str | None
    severity: str
    webhook_url: str | None
    active: bool
    created_at: datetime


class AlertOut(ORM):
    id: int
    rule_id: int
    company_id: int
    filing_id: int
    status: str
    severity: str
    metric: str
    value: float | None
    previous_value: float | None
    message: str
    created_at: datetime
    acknowledged_at: datetime | None
    closed_at: datetime | None
    delivery_status: str
    delivery_attempts: int
    delivery_error: str | None
    delivered_at: datetime | None


class AlertPatch(BaseModel):
    status: Literal["acknowledged", "closed"]


class EvaluationOut(ORM):
    id: int
    trigger: str
    started_at: datetime
    finished_at: datetime | None
    companies_evaluated: int
    alerts_opened: int
    webhooks_delivered: int
    errors: int


class CashLineIn(BaseModel):
    period: int = Field(ge=0, le=200)
    category: Category
    label: str = Field(max_length=200)
    amount: float = Field(gt=-1e15, lt=1e15, description="Signed: inflow positive, outflow negative")


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    currency: str = Field(pattern=r"^[A-Za-z]{3}$")
    discount_rate: float = Field(ge=0, le=1, description="Decimal: 0.10 = 10 percent. Chosen by the user, never by the tool.")
    lines: list[CashLineIn] = Field(default_factory=list, max_length=MAX_LINES)


class CashLineOut(ORM):
    id: int
    period: int
    category: str
    label: str
    amount: float


class ProjectOut(ORM):
    id: int
    name: str
    currency: str
    discount_rate: float
    created_at: datetime
    line_count: int = 0
    lines: list[CashLineOut] | None = None
