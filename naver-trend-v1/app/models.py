"""Latest rolling values, plus their collection window provenance."""
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Keyword(Base):
    __tablename__ = "keywords"
    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String, unique=True)
    category: Mapped[str | None]
    category_id: Mapped[str | None]
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class CollectionRun(Base):
    __tablename__ = "collection_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String, index=True)
    source: Mapped[str]
    window_start: Mapped[date] = mapped_column(Date)
    window_end: Mapped[date] = mapped_column(Date)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    call_count: Mapped[int] = mapped_column(default=0)


class DailyTrend(Base):
    __tablename__ = "daily_trends"
    __table_args__ = (UniqueConstraint("date", "keyword_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    keyword_id: Mapped[int] = mapped_column(ForeignKey("keywords.id"))
    search_ratio: Mapped[float | None] = mapped_column(Float)
    shopping_ratio: Mapped[float | None] = mapped_column(Float)
    collected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"))


class TrendScore(Base):
    __tablename__ = "trend_scores"
    __table_args__ = (UniqueConstraint("date", "keyword_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    keyword_id: Mapped[int] = mapped_column(ForeignKey("keywords.id"))
    change_1d: Mapped[float | None] = mapped_column(Float)
    change_3d: Mapped[float | None] = mapped_column(Float)
    change_7d: Mapped[float | None] = mapped_column(Float)
    change_30d: Mapped[float | None] = mapped_column(Float)
    search_momentum: Mapped[float | None] = mapped_column(Float)
    shopping_momentum: Mapped[float | None] = mapped_column(Float)
    momentum: Mapped[float | None] = mapped_column(Float)
    persistence: Mapped[float | None] = mapped_column(Float)
    trend_score: Mapped[float] = mapped_column(Float)
    calculated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"))
