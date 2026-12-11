from datetime import date, timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select

from app.clients.naver_datalab import NaverError
from app.models import CollectionRun, DailyTrend, Keyword, TrendScore
from app.services.collector import collect
from app.services.keywords import edit, seed
from app.services.reporter import report
from app.services.sample import SampleClient
from app.services.trend_calculator import calculate

END = date(2026, 9, 7)


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_seed_upsert_recollect_and_scores(db):
    seed(db)
    seed(db)
    assert count(db, Keyword) == 6
    collect(db, SampleClient(), END, source="sample")
    assert count(db, DailyTrend) == 540
    calculate(db)
    calculate(db)
    assert count(db, TrendScore) == 6
    assert "SAMPLE" in report(db, 2)
    collect(db, SampleClient(), END, force=True, source="sample")
    assert count(db, DailyTrend) == 540
    assert count(db, TrendScore) == 0  # stale derived data invalidated
    calculate(db)
    assert count(db, TrendScore) == 6


def test_no_duplicate_calls_on_completed_latest_run(db):
    seed(db)
    collect(db, SampleClient(), END, source="sample")
    unused = Mock()
    collect(db, unused, END, source="sample")
    unused.fetch.assert_not_called()
    assert count(db, CollectionRun) == 1


def test_failures_are_atomic(db):
    seed(db)
    collect(db, SampleClient(), END, source="sample")
    broken = Mock(call_count=2)
    broken.fetch.side_effect = NaverError("simulated failure")
    with pytest.raises(NaverError):
        collect(db, broken, END + timedelta(days=1), source="hub")
    assert count(db, CollectionRun) == 1
    assert count(db, DailyTrend) == 540


def test_missing_observation_overwrites_old_value(db):
    seed(db)
    client = SampleClient()
    collect(db, client, END, source="sample")
    client.fetch = lambda kind, names, start, end: {n: {} for n in names}
    client.sample_shopping = lambda names, start, end: {n: {} for n in names}
    collect(db, client, END, True, "sample")
    assert db.scalar(select(DailyTrend.search_ratio).limit(1)) is None
    assert calculate(db) == 0


def test_rolling_run_boundary_not_mixed(db):
    seed(db)
    collect(db, SampleClient(), END - timedelta(days=1), source="sample")
    collect(db, SampleClient(), END, source="sample")
    assert count(db, DailyTrend) == 546  # 91 days, six words
    calculate(db)
    run_id = db.scalar(select(func.max(CollectionRun.id)))
    assert all(s.run_id == run_id for s in db.scalars(select(TrendScore)))
    assert all(s.date == END for s in db.scalars(select(TrendScore)))


def test_shopping_grouped_by_category_and_search_fives(db):
    for i in range(12):
        edit(db, f"word{i}", category_id="50000000" if i < 7 else "50000002")
    client = Mock(call_count=6)
    client.fetch.side_effect = lambda kind, names, start, end, *args: {n: {end: 10} for n in names}
    collect(db, client, END)
    calls = client.fetch.call_args_list
    assert [len(c.args[1]) for c in calls if c.args[0] == "search"] == [5, 5, 2]
    assert [len(c.args[1]) for c in calls if c.args[0] == "shopping"] == [5, 2, 5]


def test_disabled_keyword_and_category_change(db):
    seed(db)
    collect(db, SampleClient(), END, source="sample")
    calculate(db)
    edit(db, "냉감패드", enabled=False)
    assert "냉감패드" not in report(db)
    edit(db, "제습기", category_id="50000000")
    obj = db.scalar(select(Keyword).where(Keyword.keyword == "제습기"))
    assert not list(db.scalars(select(DailyTrend).where(DailyTrend.keyword_id == obj.id)))
