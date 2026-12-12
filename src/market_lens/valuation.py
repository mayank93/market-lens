"""Condition completed investment windows on historically available indicators."""

import numpy as np
import pandas as pd

from .analytics import statistics


def observations(table: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "available_date", "value"}
    if not required.issubset(table.columns) or table.empty:
        raise ValueError("Valuation CSV requires date, available_date and value columns")
    data = table[list(sorted(required))].copy()
    for column in ("date", "available_date"):
        data[column] = pd.to_datetime(data[column], format="ISO8601", errors="raise")
        if (
            data[column].isna().any()
            or data[column].dt.tz is not None
            or not data[column].eq(data[column].dt.normalize()).all()
        ):
            raise ValueError("Valuation dates must be dated, timezone-free calendar observations")
    data["value"] = pd.to_numeric(data.value, errors="raise")
    if not np.isfinite(data.value).all() or data.date.gt(data.available_date).any():
        raise ValueError("Values must be finite and available on or after their observation dates")
    if data.groupby(["date", "available_date"]).value.nunique().gt(1).any():
        raise ValueError("Conflicting values for the same observation and release")
    data = data.sort_values(["available_date", "date"]).drop_duplicates(
        "available_date", keep="last"
    )
    # A late revision of an older period must not supersede a newer observed period.
    return data.loc[data.date.ge(data.date.cummax())].reset_index(drop=True)


def condition(windows: pd.DataFrame, indicators: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if windows.empty:
        raise ValueError("No completed investment windows for this selection")
    data = observations(indicators).rename(
        columns={"date": "observation_date", "value": "indicator"}
    )
    matched = pd.merge_asof(
        windows.sort_values("start"),
        data.sort_values("available_date"),
        left_on="start",
        right_on="available_date",
        direction="backward",
    ).dropna(subset=["indicator"])
    if matched.empty:
        raise ValueError("No indicator releases were available by the selected investment dates")
    buckets = pd.qcut(matched.indicator, 4, labels=False, duplicates="drop")
    matched["quartile"] = buckets.fillna(0).astype(int) + 1
    matched["observation_age_days"] = (matched.start - matched.observation_date).dt.days
    summary = []
    for quartile, sample in matched.groupby("quartile"):
        summary.append(
            {
                "quartile": quartile,
                "indicator_min": sample.indicator.min(),
                "indicator_max": sample.indicator.max(),
                **statistics(sample),
            }
        )
    return matched, pd.DataFrame(summary)
