"""Historical cash-flow simulations using observed execution prices."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .analytics import check_prices


@dataclass
class Simulation:
    transactions: pd.DataFrame
    values: pd.DataFrame
    summary: dict


def money_weighted_return(contributions: pd.Series, final_date: pd.Timestamp, final_value: float):
    """Unique conventional cash-flow root, annualized on an actual/365 basis."""
    years = (final_date - contributions.index).days.to_numpy() / 365.0
    if np.all(years == 0):
        return None

    def balance(log_rate):
        with np.errstate(over="ignore"):
            return (
                np.sum(contributions.to_numpy() * np.exp(np.clip(log_rate * years, -700, 700)))
                - final_value
            )

    low, high = -1.0, 1.0
    for _ in range(12):
        if balance(low) <= 0 <= balance(high):
            break
        low *= 2
        high *= 2
    else:
        raise ValueError("Unable to bracket the annualized cash-flow return")
    for _ in range(100):
        middle = (low + high) / 2
        if balance(middle) > 0:
            high = middle
        else:
            low = middle
    result = np.expm1((low + high) / 2)
    if not np.isfinite(result):
        raise ValueError("Annualized cash-flow return exceeds the numeric range")
    return float(result)


def simulate(
    prices: pd.Series,
    start: str,
    end: str,
    initial: float = 100000.0,
    monthly: float = 0.0,
    frequency: str = "daily",
) -> Simulation:
    check_prices(prices, allow_missing=True)
    if frequency not in {"daily", "monthly"}:
        raise ValueError("Unsupported observation frequency")
    if (
        not np.isfinite([initial, monthly]).all()
        or min(initial, monthly) < 0
        or initial + monthly <= 0
    ):
        raise ValueError("Provide nonnegative investments with a positive total")
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    if pd.isna(first) or pd.isna(last) or first >= last:
        raise ValueError("Investment start must precede the final valuation date")
    clean = prices.dropna()
    if clean.empty or first < clean.index[0] or last > clean.index[-1]:
        raise ValueError("Investment dates must fall within observed price coverage")
    tolerance = pd.Timedelta(days=7 if frequency == "daily" else 35)
    closing = clean.index.searchsorted(last, side="right") - 1
    if last - clean.index[closing] > tolerance:
        raise ValueError("Missing price near the final valuation date")
    final_date = clean.index[closing]
    if clean.loc[first:final_date].index.to_series().diff().gt(tolerance).any():
        raise ValueError("Investment period crosses a large price gap")
    schedule = []
    number = 0
    while True:
        scheduled = first + pd.DateOffset(months=number)
        if scheduled > final_date:
            break
        contribution = (initial if number == 0 else 0.0) + monthly
        if contribution:
            execution = clean.index.searchsorted(scheduled)
            if execution >= len(clean) or clean.index[execution] > final_date:
                raise ValueError("No execution price for a scheduled contribution")
            date = clean.index[execution]
            if date - scheduled > tolerance:
                raise ValueError("Missing price near a scheduled contribution")
            schedule.append(
                [
                    scheduled,
                    date,
                    contribution,
                    clean.iloc[execution],
                    contribution / clean.iloc[execution],
                ]
            )
        if not monthly:
            break
        number += 1
    if not schedule:
        raise ValueError("No completed contributions in this period")
    transactions = pd.DataFrame(
        schedule, columns=["scheduled", "date", "contribution", "price", "units"]
    )
    transactions["total_units"] = transactions.units.cumsum()
    transactions["total_contributed"] = transactions.contribution.cumsum()
    purchases = transactions.groupby("date").agg(
        units=("units", "sum"),
        contribution=("contribution", "sum"),
    )
    values = clean.loc[transactions.date.iloc[0] : final_date].to_frame("price")
    values["units"] = purchases.units.cumsum().reindex(values.index, method="ffill")
    values["contributed"] = purchases.contribution.cumsum().reindex(values.index, method="ffill")
    values["value"] = values.price * values.units
    values["gain"] = values.value - values.contributed
    final_value = float(values.value.iloc[-1])
    invested = float(transactions.contribution.sum())
    summary = {
        "invested": invested,
        "final_value": final_value,
        "gain": final_value - invested,
        "xirr": money_weighted_return(purchases.contribution, final_date, final_value),
        "first_execution": str(transactions.date.iloc[0].date()),
        "final_valuation": str(final_date.date()),
    }
    return Simulation(transactions, values, summary)
