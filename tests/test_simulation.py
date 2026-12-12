import pandas as pd
import pytest

from market_lens.simulation import money_weighted_return, simulate


def test_lump_sum_growth_and_actual_365_return():
    prices = pd.Series([100.0, 110.0], index=pd.to_datetime(["2021-01-01", "2022-01-01"]))
    # Use daily observations to avoid a missing-history gap.
    prices = prices.reindex(pd.date_range("2021-01-01", "2022-01-01")).interpolate()
    result = simulate(prices, "2021-01-01", "2022-01-01", 1000)
    assert result.summary["final_value"] == pytest.approx(1100)
    assert result.summary["xirr"] == pytest.approx(0.1)


def test_monthly_cashflows_and_holiday_execution():
    dates = pd.date_range("2021-01-01", "2021-04-30", freq="B")
    result = simulate(
        pd.Series(100.0, index=dates), "2021-01-01", "2021-04-30", initial=1000, monthly=100
    )
    assert result.transactions.contribution.tolist() == [1100, 100, 100, 100]
    assert result.summary["invested"] == 1400
    assert result.summary["final_value"] == pytest.approx(1400)
    assert result.summary["xirr"] == pytest.approx(0, abs=1e-12)
    assert result.transactions.date.iloc[2] == pd.Timestamp("2021-03-01")


def test_irregular_cashflow_hand_calculation():
    # At a 10% rate, an initial 100 and another 100 one year later compound to 231.
    contributions = pd.Series([100.0, 100.0], index=pd.to_datetime(["2021-01-01", "2022-01-01"]))
    assert money_weighted_return(contributions, pd.Timestamp("2023-01-01"), 231) == pytest.approx(
        0.1
    )


def test_simulation_rejects_large_gaps_and_invalid_contributions():
    prices = pd.Series([100.0, 110.0], index=pd.to_datetime(["2021-01-01", "2021-04-30"]))
    with pytest.raises(ValueError, match="large price gap"):
        simulate(prices, "2021-01-01", "2021-04-30")
    with pytest.raises(ValueError, match="nonnegative"):
        simulate(prices, "2021-01-01", "2021-04-30", initial=-1)
