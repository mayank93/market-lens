"""Monthly portfolio accounting with explicit allocation and rebalancing."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .analytics import check_prices


@dataclass
class Portfolio:
    values: pd.DataFrame
    allocations: pd.DataFrame
    contributions: pd.DataFrame


def backtest(
    panel: pd.DataFrame,
    weights: dict[str, float],
    initial: float = 100000.0,
    rebalance_months: int = 0,
) -> Portfolio:
    if panel.empty or len(panel) < 2 or set(weights) != set(panel.columns):
        raise ValueError("Provide weights for every asset and at least two observed months")
    amounts = np.array([weights[name] for name in panel.columns], dtype=float)
    if (
        not np.isfinite(amounts).all()
        or (amounts < 0).any()
        or not np.isclose(amounts.sum(), 1, rtol=0, atol=1e-9)
        or not np.isfinite(initial)
        or initial <= 0
    ):
        raise ValueError(
            "Portfolio weights must be nonnegative and sum to one, with positive capital"
        )
    if type(rebalance_months) is not int or rebalance_months < 0:
        raise ValueError("Rebalance interval must be zero or a positive number of months")
    for asset in panel:
        check_prices(panel[asset])
    if not panel.index.is_month_end.all():
        raise ValueError("Portfolio prices must use completed month-end observations")
    if not panel.index.to_period("M").to_series().diff().iloc[1:].map(lambda x: x.n == 1).all():
        raise ValueError("Portfolio history contains a missing month")
    units = initial * amounts / panel.iloc[0].to_numpy()
    records, allocations, gains = [], [], []
    previous = panel.iloc[0].to_numpy()
    first = panel.index[0]
    for index, (date, prices) in enumerate(panel.iterrows()):
        current = prices.to_numpy()
        value_by_asset = units * current
        nav = float(value_by_asset.sum())
        period_gain = units * (current - previous)
        gains.extend(
            {"date": date, "asset": name, "gain": float(gain)}
            for name, gain in zip(panel.columns, period_gain)
        )
        elapsed = (date.year - first.year) * 12 + date.month - first.month
        turnover = 0.0
        if index and rebalance_months and elapsed % rebalance_months == 0:
            target = nav * amounts
            turnover = float(np.abs(target - value_by_asset).sum() / (2 * nav))
            units = target / current
            value_by_asset = target
        records.append({"date": date, "value": nav, "turnover": turnover})
        allocations.extend(
            {
                "date": date,
                "asset": name,
                "value": float(value),
                "weight": float(value / nav),
                "units": float(count),
            }
            for name, value, count in zip(panel.columns, value_by_asset, units)
        )
        previous = current
    values = pd.DataFrame(records).set_index("date")
    values["nav"] = values.value / initial * 100
    values["return"] = values.value.pct_change(fill_method=None)
    values["drawdown"] = values.value / values.value.cummax() - 1
    return Portfolio(values, pd.DataFrame(allocations), pd.DataFrame(gains))
