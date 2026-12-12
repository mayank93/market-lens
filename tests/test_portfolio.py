import pandas as pd
import pytest

from market_lens.portfolio import backtest


def example():
    return pd.DataFrame(
        {"a": [100.0, 200.0, 100.0], "b": [100.0, 100.0, 100.0]},
        index=pd.date_range("2000-01-31", periods=3, freq="ME"),
    )


def test_buy_hold_and_rebalancing_accounting():
    weights = {"a": 0.5, "b": 0.5}
    held = backtest(example(), weights, 100)
    assert held.values.value.tolist() == [100, 150, 100]
    balanced = backtest(example(), weights, 100, 1)
    assert balanced.values.value.tolist() == [100, 150, 112.5]
    assert balanced.values.turnover.iloc[1] == pytest.approx(1 / 6)
    assert balanced.contributions.gain.sum() == pytest.approx(12.5)
    assert balanced.allocations.groupby("date").weight.sum().eq(1).all()


def test_weight_validation_and_missing_months():
    with pytest.raises(ValueError, match="sum to one"):
        backtest(example(), {"a": 0.4, "b": 0.4})
    with pytest.raises(ValueError, match="missing month"):
        backtest(example().drop(example().index[1]), {"a": 0.5, "b": 0.5})
