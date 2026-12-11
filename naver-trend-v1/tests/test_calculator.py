from datetime import date, timedelta

import pytest

from app.services.trend_calculator import change, metrics, normalize

DAY = date(2026, 9, 7)


def series(values):
    return {DAY - timedelta(days=len(values) - 1 - i): v for i, v in enumerate(values)}


@pytest.mark.parametrize("lag", [1, 3, 7, 30])
def test_changes(lag):
    data = {DAY: 75., DAY - timedelta(days=lag): 50.}
    assert change(data, DAY, lag) == 50.


def test_flat_high_and_zero_do_not_score():
    for level in [0, 95, 100]:
        data = series([level] * 40)
        result = metrics(data, data, DAY)
        assert result["trend_score"] == 0
        assert result["change_30d"] == 0


def test_rising_beats_flat_and_falling():
    rising = series([20.] * 30 + [30, 40, 50, 60, 70, 80, 90, 100])
    result = metrics(rising, rising, DAY)
    assert 80 < result["trend_score"] <= 100
    falling = series(list(reversed(list(rising.values()))))
    assert metrics(falling, falling, DAY)["trend_score"] == 0


def test_null_missing_sparse_data():
    assert metrics({}, {}, DAY)["trend_score"] == 0
    data = series([None] * 30 + [5, 10, 100])
    out = metrics(data, data, DAY)
    assert out["change_30d"] is None
    assert out["shopping_momentum"] is None
    assert out["trend_score"] < 10
    assert out["persistence"] is None


def test_zero_extreme_clipped_and_not_infinite():
    data = series([0] * 35 + [100])
    out = metrics(data, data, DAY)
    assert out["change_1d"] == 300
    assert 0 <= out["trend_score"] <= 100


def test_batch_scale_invariance_and_missing_source_penalty():
    data = series([20.] * 30 + [30, 40, 50, 60, 70, 80, 90, 100])
    small = {d: v / 1000 for d, v in data.items()}
    assert metrics(data, data, DAY) == metrics(small, small, DAY)
    assert metrics(data, {}, DAY)["trend_score"] <= 75
    assert metrics({}, data, DAY)["trend_score"] <= 25


def test_calendar_lags_not_row_offsets():
    data = {DAY: 100, DAY - timedelta(days=2): 30}
    assert metrics(data, {}, DAY)["change_1d"] is None


def test_nonfinite_values_excluded():
    assert normalize({DAY: float("nan")}) == {}
