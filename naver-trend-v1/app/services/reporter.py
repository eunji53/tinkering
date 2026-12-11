from sqlalchemy import select

from app.config import yesterday
from app.models import DailyTrend, Keyword, TrendScore
from app.services.collector import latest_run


def fmt(value, percentage=False):
    if value is None:
        return "N/A"
    return f"{value:+.1f}%" if percentage else f"{value:.1f}"


def report(session, top=10):
    if top < 1:
        raise ValueError("--top은 1 이상이어야 합니다.")
    run = latest_run(session)
    if not run:
        raise ValueError("수집 데이터가 없습니다.")
    rows = session.execute(select(Keyword, DailyTrend, TrendScore)
        .join(DailyTrend, DailyTrend.keyword_id == Keyword.id)
        .join(TrendScore, (TrendScore.keyword_id == Keyword.id) & (TrendScore.date == DailyTrend.date))
        .where(Keyword.enabled.is_(True), DailyTrend.run_id == run.id,
               TrendScore.run_id == run.id, TrendScore.date == run.window_end)
        .order_by(TrendScore.trend_score.desc(), Keyword.id).limit(top)).all()
    label = "SAMPLE / 인공 데이터 — 실제 네이버 데이터 아님" if run.source == "sample" else f"NAVER {run.source} / 상대지수"
    lines = [label, f"기준일 {run.window_end} | 조회 {run.window_start} ~ {run.window_end}",
             "변화율: 키워드별 정규화 + baseline floor + clipping 적용 (단순 검색량 증감률 아님)"]
    if run.window_end < yesterday():
        lines.append("WARNING 과거 기준일 리포트입니다. 최신 수집 상태를 확인하세요.")
    if not rows:
        lines.append("표시할 점수가 없습니다. calculate 실행 및 기준일 관측치를 확인하세요.")
    for rank, (keyword, trend, score) in enumerate(rows, 1):
        changes = " | ".join(f"{d}D {fmt(getattr(score, f'change_{d}d'), True)}" for d in (1, 3, 7, 30))
        lines.extend([f"{rank}. {keyword.keyword} | Trend Score {score.trend_score:.2f}",
                      f"   Search {fmt(trend.search_ratio)} | Shopping {fmt(trend.shopping_ratio)}",
                      f"   {changes}",
                      f"   Momentum {fmt(score.momentum, True)} | Search momentum {fmt(score.search_momentum, True)} | Shopping momentum {fmt(score.shopping_momentum, True)}",
                      f"   Persistence {fmt(None if score.persistence is None else score.persistence * 100)}%"])
    return "\n".join(lines)
