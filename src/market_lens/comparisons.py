"""Common-calendar research across assets."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

from .analytics import check_prices


def monthly_panel(prices: dict[str, pd.Series], frequencies: dict[str, str]) -> pd.DataFrame:
    if not prices:
        raise ValueError("Select assets for comparison")
    for series in prices.values():
        check_prices(series, allow_missing=True)
    first = max(series.index[0] for series in prices.values())
    last = min(series.index[-1] for series in prices.values())
    dates = pd.date_range(first, last, freq="ME")
    return pd.DataFrame(
        {
            name: (
                series.reindex(dates)
                if frequencies[name] == "monthly"
                else series.reindex(dates, method="ffill", tolerance=pd.Timedelta(days=7))
            )
            for name, series in prices.items()
        },
        index=dates,
    ).rename_axis("date")


@dataclass
class Rotation:
    returns: pd.DataFrame
    correlations: pd.DataFrame
    rolling_correlations: pd.DataFrame
    ratios: pd.DataFrame
    leadership: pd.DataFrame


def rotation(panel: pd.DataFrame, window: int = 12) -> Rotation:
    if type(window) is not int or window < 2:
        raise ValueError("Correlation window must contain at least two months")
    if panel.shape[1] < 2 or len(panel) <= window:
        raise ValueError("Select two assets with more history than the correlation window")
    returns = panel.pct_change(fill_method=None)
    ratio = {}
    rolling = []
    for left, right in combinations(panel.columns, 2):
        key = f"{left} / {right}"
        ratio[key] = panel[left] / panel[right]
        rolling.append(
            pd.DataFrame(
                {
                    "date": panel.index,
                    "pair": key,
                    "correlation": returns[left]
                    .rolling(window, min_periods=window)
                    .corr(returns[right]),
                }
            )
        )
    trailing = panel.pct_change(window, fill_method=None).dropna()
    if trailing.empty:
        leadership = pd.DataFrame(columns=["date", "leader", "return", "changed"])
    else:
        leaders = trailing.idxmax(axis=1)
        leadership = pd.DataFrame(
            {
                "date": trailing.index,
                "leader": leaders.to_numpy(),
                "return": trailing.max(axis=1).to_numpy(),
                "changed": leaders.ne(leaders.shift()).to_numpy(),
            }
        )
    correlations = returns.corr(min_periods=window).clip(-1, 1)
    correlations = correlations.where(np.isfinite(correlations))
    return Rotation(
        returns,
        correlations,
        pd.concat(rolling, ignore_index=True),
        pd.DataFrame(ratio, index=panel.index),
        leadership,
    )


def comparison_panel(result, config):
    currencies = {
        history.source.currency for key, history in result.histories.items() if key in config.assets
    }
    if config.currency == "native" and len(currencies) > 1:
        raise ValueError("Select INR or USD to compare these assets in a common currency")
    frequencies = {key: result.histories[key].source.frequency for key in config.assets}
    return monthly_panel(result.prices, frequencies)
