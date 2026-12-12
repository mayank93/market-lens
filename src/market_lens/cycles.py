"""Retrospective diagnostics on uniformly sampled monthly rolling returns."""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class CycleDiagnostics:
    sample: pd.DataFrame
    autocorrelation: pd.DataFrame
    spectrum: pd.DataFrame
    segments: pd.DataFrame


def diagnose(returns: pd.Series, threshold: float = 0.02) -> CycleDiagnostics:
    if (
        len(returns) < 4
        or not isinstance(returns.index, pd.DatetimeIndex)
        or not returns.index.is_monotonic_increasing
        or not returns.index.is_unique
        or not returns.index.is_month_end.all()
        or not np.isfinite(returns).all()
        or not np.isfinite(threshold)
        or threshold <= 0
    ):
        raise ValueError(
            "Provide at least four finite, sorted month-end returns and a positive threshold"
        )
    periods = returns.index.to_period("M")
    if not periods.equals(pd.period_range(periods[0], periods[-1], freq="M")):
        raise ValueError("Cycle diagnostics require consecutive months without gaps")
    values = returns.to_numpy(dtype=float)
    variance = np.var(values)
    lags = range(1, min(60, len(values) // 3) + 1)
    autocorrelation = pd.DataFrame(
        {
            "lag_months": list(lags),
            "correlation": [returns.autocorr(lag) if variance > 1e-20 else np.nan for lag in lags],
        }
    )
    if variance <= 1e-20:
        spectrum = pd.DataFrame(columns=["period_months", "power"])
    else:
        frequency = np.fft.rfftfreq(len(values), d=1)[1:]
        power = np.abs(np.fft.rfft(values - values.mean())[1:]) ** 2 / len(values)
        spectrum = pd.DataFrame({"period_months": 1 / frequency, "power": power})
        spectrum = spectrum.sort_values("power", ascending=False).reset_index(drop=True)
    sample = returns.rename("cagr").to_frame()
    sample["six_month_change"] = returns.diff(6)
    sample["regime"] = np.select(
        [sample.six_month_change > threshold, sample.six_month_change < -threshold],
        ["Expanding", "Contracting"],
        default="Stable",
    )
    sample.loc[sample.six_month_change.isna(), "regime"] = "Insufficient lookback"
    records = []
    labels = sample.regime
    for _, group in sample.groupby(labels.ne(labels.shift()).cumsum()):
        records.append(
            {
                "regime": group.regime.iloc[0],
                "start": group.index[0],
                "end": group.index[-1],
                "months": len(group),
                "mean_cagr": group.cagr.mean(),
            }
        )
    return CycleDiagnostics(sample, autocorrelation, spectrum, pd.DataFrame(records))
