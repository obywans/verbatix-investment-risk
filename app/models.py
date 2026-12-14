from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

ROLES = ("admin", "analyst", "viewer")
ALERT_STATES = ("open", "acknowledged", "closed")


class Base(DeclarativeBase):
    pass


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = _now()


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    lei: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(300))
    country: Mapped[str | None] = mapped_column(String(2))
    sector_type: Mapped[str] = mapped_column(String(20), default="non_financial")  # non_financial | financial
    monitored: Mapped[bool] = mapped_column(Boolean, default=True)
    source_url: Mapped[str] = mapped_column(String(500))  # entity record in the filings source
    created_at: Mapped[datetime] = _now()
    filings: Mapped[list["Filing"]] = relationship(back_populates="company", cascade="all, delete-orphan", order_by="Filing.period_end")


class Filing(Base):
    """One annual report (ESEF/IFRS) as published; one row per company and period end."""

    __tablename__ = "filings"
    __table_args__ = (UniqueConstraint("company_id", "period_end"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(40))
    fxo_id: Mapped[str] = mapped_column(String(200))
    period_end: Mapped[date] = mapped_column(Date)
    currency: Mapped[str | None] = mapped_column(String(3))
    accounting_standard: Mapped[str] = mapped_column(String(20))  # IFRS | OTHER
    source_url: Mapped[str] = mapped_column(String(600))  # xBRL-JSON file that was downloaded
    report_url: Mapped[str | None] = mapped_column(String(600))  # human-readable iXBRL report
    content_sha256: Mapped[str] = mapped_column(String(64))  # hash of the downloaded bytes
    fact_count_total: Mapped[int] = mapped_column(Integer)
    conflicts: Mapped[int] = mapped_column(Integer, default=0)  # same concept+period, different values
    retrieved_at: Mapped[datetime] = _now()
    company: Mapped[Company] = relationship(back_populates="filings")
    facts: Mapped[list["Fact"]] = relationship(back_populates="filing", cascade="all, delete-orphan")


class Fact(Base):
    __tablename__ = "facts"
    __table_args__ = (UniqueConstraint("filing_id", "concept", "start_date", "end_date"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="CASCADE"), index=True)
    concept: Mapped[str] = mapped_column(String(200))  # e.g. ifrs-full:Assets or ifrs-full:RetainedEarnings (equity component)
    start_date: Mapped[date | None] = mapped_column(Date)  # null for instants
    end_date: Mapped[date] = mapped_column(Date)  # last day covered (instant = balance date)
    value: Mapped[Decimal] = mapped_column(Numeric(30, 4))
    unit: Mapped[str] = mapped_column(String(20))
    decimals: Mapped[int | None] = mapped_column(Integer)
    filing: Mapped[Filing] = relationship(back_populates="facts")


class MacroSeries(Base):
    __tablename__ = "macro_series"
    __table_args__ = (UniqueConstraint("source", "series_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))  # ECB | WORLDBANK | EUROSTAT
    series_key: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str | None] = mapped_column(String(80))
    frequency: Mapped[str | None] = mapped_column(String(10))
    area: Mapped[str | None] = mapped_column(String(10))
    source_url: Mapped[str] = mapped_column(String(800))
    last_retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observations: Mapped[list["MacroObs"]] = relationship(back_populates="series", cascade="all, delete-orphan")


class MacroObs(Base):
    __tablename__ = "macro_obs"
    __table_args__ = (UniqueConstraint("series_id", "obs_date"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    series_id: Mapped[int] = mapped_column(ForeignKey("macro_series.id", ondelete="CASCADE"), index=True)
    period: Mapped[str] = mapped_column(String(12))  # as published: 2026-11, 2025, 2026-12-10
    obs_date: Mapped[date] = mapped_column(Date)  # first day of the period
    value: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    retrieved_at: Mapped[datetime] = _now()
    series: Mapped[MacroSeries] = relationship(back_populates="observations")


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # filings | macro
    target: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))  # ok | error
    records: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[dict | None] = mapped_column(JSON)
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ScoreRun(Base):
    """A computed risk score with its full explanation. kind=baseline (one per filing and methodology) or scenario."""

    __tablename__ = "score_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    methodology_version: Mapped[str] = mapped_column(String(10))
    score: Mapped[float | None] = mapped_column(Numeric(6, 2))
    rating: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Numeric(4, 3))
    result: Mapped[dict] = mapped_column(JSON)
    params: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = _now()
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class AlertRule(Base):
    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))  # null = every monitored company
    metric: Mapped[str] = mapped_column(String(60))  # score | confidence | a ratio key
    kind: Mapped[str] = mapped_column(String(10))  # threshold | change
    operator: Mapped[str] = mapped_column(String(5))  # lt gt lte gte (threshold) | up down any (change)
    threshold: Mapped[float] = mapped_column(Numeric(20, 6))
    change_mode: Mapped[str | None] = mapped_column(String(10))  # absolute | percent
    severity: Mapped[str] = mapped_column(String(10), default="medium")
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _now()
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("rule_id", "company_id", "filing_id", name="uq_alert_rule_company_filing"),)  # one alert per rule and period
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("alert_rules.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(15), default="open")
    severity: Mapped[str] = mapped_column(String(10))
    metric: Mapped[str] = mapped_column(String(60))
    value: Mapped[float | None] = mapped_column(Numeric(20, 6))
    previous_value: Mapped[float | None] = mapped_column(Numeric(20, 6))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_status: Mapped[str] = mapped_column(String(15), default="none")  # none | pending | delivered | failed
    delivery_attempts: Mapped[int] = mapped_column(Integer, default=0)
    delivery_error: Mapped[str | None] = mapped_column(String(500))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(12))  # scheduled | manual
    started_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    companies_evaluated: Mapped[int] = mapped_column(Integer, default=0)
    alerts_opened: Mapped[int] = mapped_column(Integer, default=0)
    webhooks_delivered: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)


class AiSummary(Base):
    __tablename__ = "ai_summaries"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ProjectModel(Base):
    """Cash-flow model of ONE investment project. The discount rate is declared by the user."""

    __tablename__ = "project_model"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3))
    discount_rate: Mapped[float] = mapped_column(Numeric(9, 6))  # decimal: 0.10 = 10 percent
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    lines: Mapped[list["ProjectCashLine"]] = relationship(back_populates="model", cascade="all, delete-orphan", passive_deletes=True, order_by="ProjectCashLine.id")


class ProjectCashLine(Base):
    __tablename__ = "project_cash_line"
    __table_args__ = (CheckConstraint("period >= 0", name="ck_project_cash_line_period"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("project_model.id", ondelete="CASCADE"), index=True)
    period: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(20))  # revenue | operating_cost | capex | tax | working_capital | terminal_value | other
    label: Mapped[str] = mapped_column(String(200))
    amount: Mapped[float] = mapped_column(Numeric(20, 4))  # signed: inflow +, outflow -
    model: Mapped[ProjectModel] = relationship(back_populates="lines")
