"""Deterministic, bounded shape scores; no volume or sales inference."""
import logging
import math
from datetime import timedelta
from statistics import mean

from sqlalchemy import delete, select

from app.config import (BASELINE_FLOOR, CHANGE_CLIP, CONFIDENCE_DAYS,
                        FULL_SCORE_CHANGE, PERSISTENCE_STEP, WEIGHTS)
from app.db import upsert
from app.models import DailyTrend, TrendScore, utcnow
from app.services.collector import latest_run
from app.services.keywords import enabled_keywords

log = logging.getLogger(__name__)


def normalize(series):
    """Within-window per-keyword scaling makes the floor independent of batch peers.

    Stored API ratios stay untouched. Missing values remain None, never zero.
    This preserves shape, but cannot establish real demand size or reliability.
    """
    valid = {d: v for d, v in series.items() if v is not None and math.isfinite(v) and v >= 0}
    peak = max(valid.values(), default=0)
    return {d: (100 * v / peak if peak else 0.) for d, v in valid.items()}


def change(series, day, lag):
    """Endpoint relative change with a 5-point baseline floor, clipped to ±300%."""
    current, prior = series.get(day), series.get(day - timedelta(days=lag))
    if current is None or prior is None:
        return None
    return max(-CHANGE_CLIP, min(CHANGE_CLIP,
               100 * (current - prior) / max(prior, BASELINE_FLOOR)))


def momentum(series, day):
    """Recent 3-day mean vs previous 7-day mean; require all 10 calendar days."""
    values = [series.get(day - timedelta(days=i)) for i in range(10)]
    if any(v is None for v in values):
        return None
    current, prior = mean(values[:3]), mean(values[3:])
    return max(-CHANGE_CLIP, min(CHANGE_CLIP,
               100 * (current - prior) / max(prior, BASELINE_FLOOR)))


def confidence(series, day):
    # Contiguous ending history avoids granting high confidence to sparse data.
    count = 0
    for i in range(CONFIDENCE_DAYS):
        if day - timedelta(days=i) not in series:
            break
        count += 1
    return count / CONFIDENCE_DAYS


def metrics(search, shopping, day):
    """0..100 rise score, not demand size, probability, or a NAVER-provided metric.

    Weights: search 7d 40%, search 3d 25%, shopping momentum 25%, search
    persistence 10%. Each positive percentage component saturates at +100%.
    Missing components contribute zero WITHOUT redistributing their weights.
    Each source is discounted by contiguous history / 14 days. Flat high
    ratios score zero. Persistence requires all eight days and measures the
    fraction of seven daily steps that rise by at least one normalized point.
    """
    search, shopping = normalize(search), normalize(shopping)
    out = {f"change_{lag}d": change(search, day, lag) for lag in (1, 3, 7, 30)}
    out["search_momentum"] = momentum(search, day)
    out["shopping_momentum"] = momentum(shopping, day)
    available = [v for v in (out["search_momentum"], out["shopping_momentum"]) if v is not None]
    out["momentum"] = mean(available) if available else None
    last = [search.get(day - timedelta(days=i)) for i in range(8)]
    out["persistence"] = (sum(last[i] - last[i+1] >= PERSISTENCE_STEP for i in range(7)) / 7
                          if all(v is not None for v in last) else None)
    score = 0.
    for name, weight in WEIGHTS.items():
        value = out[name]
        component = ((value or 0) if name == "persistence"
                     else max(0, min(1, (value or 0) / FULL_SCORE_CHANGE)))
        source = shopping if name == "shopping_momentum" else search
        score += 100 * weight * component * confidence(source, day)
    out["trend_score"] = round(max(0, min(100, score)), 2)
    return out


def calculate(session):
    run = latest_run(session)
    if not run:
        raise ValueError("수집 데이터가 없습니다. collect 또는 sample을 먼저 실행하세요.")
    count = 0
    # Rebuild the latest score view. Older rolling windows are not backtested history.
    session.execute(delete(TrendScore))
    for keyword in enabled_keywords(session):
        rows = list(session.scalars(select(DailyTrend).where(
            DailyTrend.keyword_id == keyword.id, DailyTrend.run_id == run.id)))
        if not rows:
            continue
        search = {r.date: r.search_ratio for r in rows}
        shopping = {r.date: r.shopping_ratio for r in rows}
        if search.get(run.window_end) is None and shopping.get(run.window_end) is None:
            log.warning("%s: 기준일 관측치가 없어 순위에서 제외", keyword.keyword)
            continue
        if confidence(normalize(search), run.window_end) < 1:
            log.warning("%s: 검색 이력 부족/누락, 점수 감산", keyword.keyword)
        values = metrics(search, shopping, run.window_end)
        upsert(session, TrendScore, dict(date=run.window_end, keyword_id=keyword.id,
               run_id=run.id, calculated_at=utcnow(), **values), ["date", "keyword_id"])
        count += 1
    session.commit()
    log.info("calculated %s trend scores", count)
    return count
