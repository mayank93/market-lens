import numpy as np
import pandas as pd
import pytest

from market_lens.analytics import (
    Analysis,
    Averaging,
    drawdown_episodes,
    regimes,
    rolling_returns,
    statistics,
    transform,
)


def growth():
    dates = pd.date_range("2000-01-01", "2020-12-31", freq="D")
    return pd.Series(100 * 1.1 ** ((dates - dates[0]).days / 365.2425), index=dates)


def test_calendar_windows_match_known_growth():
    results = rolling_returns(
        growth(), "10y", entry=Averaging(method="close"), exit=Averaging(method="close")
    )
    assert len(results) > 100
    assert np.allclose(results.cagr, 0.1)
    assert results.end.max() <= growth().index[-1]
    assert statistics(results)["positive"] == 1


def test_independent_averaging_changes_returns():
    prices = growth()
    baseline = rolling_returns(prices, "5y")
    result = rolling_returns(prices, "5y", entry=Averaging("1y"), exit=Averaging("1m"))
    assert result.cagr.median() > baseline.cagr.median()


def test_missing_interior_observations_exclude_windows():
    prices = growth()
    prices.loc["2007-01-01":"2008-01-01"] = np.nan
    windows = rolling_returns(prices, "10y")
    assert not windows.empty
    assert (windows.start > pd.Timestamp("2008-01-01")).all()


def test_missing_dates_are_detected():
    prices = growth().drop(growth().loc["2007":"2008"].index)
    windows = rolling_returns(prices, "10y")
    assert not windows.empty
    assert (windows.start > pd.Timestamp("2008-12-31")).all()


def test_monthly_frequency_rejects_daily_steps_and_averages():
    prices = growth().resample("ME").last()
    with pytest.raises(ValueError, match="rolling step"):
        rolling_returns(prices, "1y", step="1d", frequency="monthly")
    with pytest.raises(ValueError, match="averaging"):
        rolling_returns(prices, "1y", entry=Averaging("1w"), frequency="monthly")
    assert not rolling_returns(prices, "1y", frequency="monthly").empty


def test_currency_and_inflation_use_past_observations():
    prices = pd.Series(
        [100.0, 110.0, 120.0], index=pd.to_datetime(["2000-01-01", "2000-01-02", "2000-01-03"])
    )
    fx = pd.Series([50.0, 60.0], index=pd.to_datetime(["2000-01-01", "2000-01-03"]))
    result = transform(prices, "USD", "INR", fx)
    assert result.tolist() == [5000, 5500, 7200]
    assert np.allclose(transform(result, "INR", "USD", fx), prices)
    cpi = pd.Series([100.0, 110.0], index=pd.to_datetime(["2000-01-01", "2000-01-02"]))
    real = transform(prices, "USD", "USD", cpi=cpi)
    assert real.iloc[1] == pytest.approx(100)
    assert np.isnan(real.iloc[2])


def test_drawdown_recovery_and_unrecovered_episode():
    prices = pd.Series([100, 80, 90, 100, 95, 70], index=pd.date_range("2000-01-01", periods=6))
    episodes = drawdown_episodes(prices)
    assert len(episodes) == 2
    assert episodes.iloc[0].drawdown == pytest.approx(-0.2)
    assert episodes.iloc[0].underwater_days == 3
    assert pd.isna(episodes.iloc[1].recovery)
    assert "Bear" in set(regimes(prices).regime)


def test_settings_round_trip_and_validation():
    settings = Analysis(horizons=("6m", "10y"), entry=Averaging("1y", "median"))
    assert Analysis.from_dict(settings.to_dict()) == settings
    with pytest.raises(ValueError):
        Analysis(horizons=("0y",))


@pytest.mark.parametrize(
    "config",
    [
        {"assets": "nifty50"},
        {"assets": ["nifty50", "nifty50"]},
        {"horizons": ["5y", "5y"]},
        {"entry": None},
        {"real": "false"},
        {"start": "NaT"},
        {"end": "01/02/2020"},
    ],
)
def test_malformed_settings_are_rejected(config):
    with pytest.raises((ValueError, TypeError)):
        Analysis.from_dict(config)


@pytest.mark.parametrize("values", [[100, 0], [100, -1], [100, np.inf]])
def test_invalid_prices_cannot_produce_returns(values):
    prices = pd.Series(values, index=pd.date_range("2000-01-01", periods=2))
    with pytest.raises(ValueError, match="positive"):
        rolling_returns(prices, "1d", step="1d")


def test_exact_reversal_threshold_changes_regime():
    prices = pd.Series([100, 80], index=pd.date_range("2000-01-01", periods=2))
    assert regimes(prices, 0.2).iloc[-1].regime == "Bear"


def test_monthly_averaging_uses_exactly_one_month():
    from market_lens.analytics import average_prices

    dates = pd.date_range("2000-01-31", periods=4, freq="ME")
    prices = pd.Series([100.0, 200.0, 400.0, 800.0], index=dates)
    averages = average_prices(prices, Averaging("1m"), "monthly")
    assert averages.iloc[1:].tolist() == [200.0, 400.0, 800.0]


@pytest.mark.parametrize("horizon", ["1m", "1y"])
def test_month_end_windows_preserve_month_end_in_leap_years(horizon):
    dates = pd.date_range("1999-01-31", "2002-12-31", freq="ME")
    prices = pd.Series(range(100, 100 + len(dates)), index=dates, dtype=float)
    result = rolling_returns(
        prices,
        horizon,
        entry=Averaging(method="close"),
        exit=Averaging(method="close"),
        frequency="monthly",
    )
    february = result.loc[result.anchor.eq(pd.Timestamp("1999-02-28"))].iloc[0]
    expected = pd.Timestamp("1999-03-31" if horizon == "1m" else "2000-02-29")
    assert february.end == expected
    assert len(result) == len(dates) - (1 if horizon == "1m" else 12)


@pytest.mark.parametrize(
    "prices",
    [
        pd.Series(["100", "110"], index=pd.date_range("2000-01-01", periods=2)),
        pd.Series([True, True], index=pd.date_range("2000-01-01", periods=2)),
        pd.Series([100.0, 110.0], index=pd.date_range("2000-01-01 12:00", periods=2)),
    ],
)
def test_price_validation_rejects_non_numeric_or_intraday_history(prices):
    from market_lens.analytics import check_prices

    with pytest.raises(ValueError):
        check_prices(prices)


def test_nullable_missing_prices_cannot_enter_the_cache():
    from market_lens.analytics import check_prices

    prices = pd.Series(
        [100.0, pd.NA], dtype="Float64", index=pd.date_range("2000-01-01", periods=2)
    )
    with pytest.raises(ValueError):
        check_prices(prices)
    check_prices(prices, allow_missing=True)
