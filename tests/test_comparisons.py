import numpy as np
import pandas as pd
import pytest

from market_lens.comparisons import monthly_panel, rotation


def test_correlated_and_inverse_returns():
    dates = pd.date_range("2000-01-31", periods=36, freq="ME")
    changes = 0.02 + 0.01 * np.sin(np.arange(36))
    panel = pd.DataFrame(
        {
            "a": np.cumprod(1 + changes),
            "b": 10 * np.cumprod(1 + changes),
            "c": np.cumprod(1 - changes),
        },
        index=dates,
    )
    result = rotation(panel, 12)
    assert result.correlations.loc["a", "b"] == pytest.approx(1)
    assert result.correlations.loc["a", "c"] == pytest.approx(-1)
    assert result.ratios["a / b"].iloc[0] == pytest.approx(0.1)
    assert not result.leadership.empty


def test_monthly_panel_preserves_missing_months_and_final_coverage():
    dates = pd.date_range("2000-01-31", periods=5, freq="ME")
    a = pd.Series([100.0, 110.0, 130.0, 140.0], index=dates.delete(2))
    b = pd.Series(100.0, index=dates)
    result = monthly_panel({"a": a, "b": b}, {"a": "monthly", "b": "monthly"})
    assert pd.isna(result.loc[dates[2], "a"])
    assert result.index[-1] == dates[-1]
    with pytest.raises(ValueError):
        rotation(result, 12)
