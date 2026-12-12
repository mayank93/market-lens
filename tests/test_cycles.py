import numpy as np
import pandas as pd
import pytest

from market_lens.cycles import diagnose


def test_periodic_series_has_expected_spectral_peak():
    dates = pd.date_range("2000-01-31", periods=120, freq="ME")
    returns = pd.Series(0.1 + 0.05 * np.sin(2 * np.pi * np.arange(120) / 12), index=dates)
    result = diagnose(returns)
    assert result.spectrum.period_months.iloc[0] == pytest.approx(12)
    assert result.autocorrelation.set_index("lag_months").loc[12, "correlation"] == pytest.approx(1)
    assert {"Expanding", "Contracting"}.issubset(result.segments.regime)


def test_constant_and_insufficient_samples():
    dates = pd.date_range("2000-01-31", periods=24, freq="ME")
    result = diagnose(pd.Series(0.1, index=dates))
    assert result.spectrum.empty
    assert result.autocorrelation.correlation.isna().all()
    with pytest.raises(ValueError):
        diagnose(pd.Series(0.1, index=dates[:3]))
    with pytest.raises(ValueError, match="consecutive"):
        diagnose(pd.Series(0.1, index=dates.delete(3)))
