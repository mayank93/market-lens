"""Calendar-based historical analytics, independent of providers and presentation."""

import re
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from pandas.api.types import is_bool_dtype, is_complex_dtype, is_numeric_dtype

DURATION = re.compile(r"([1-9][0-9]*)([dwmy])")
COLUMNS = ["anchor", "start", "end", "entry_price", "exit_price", "years", "total_return", "cagr"]


def offset(value: str) -> pd.DateOffset:
    match = DURATION.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError("Use a positive calendar duration such as 1d, 1w, 6m or 10y")
    count, unit = match.groups()
    return pd.DateOffset(**{dict(d="days", w="weeks", m="months", y="years")[unit]: int(count)})


@dataclass(frozen=True)
class Averaging:
    period: str = "1m"
    method: str = "mean"

    def __post_init__(self):
        offset(self.period)
        if self.method not in {"close", "mean", "median", "geometric"}:
            raise ValueError("Unknown averaging method")


@dataclass(frozen=True)
class Analysis:
    assets: tuple[str, ...] = ("nifty50", "nasdaq_composite", "gold")
    horizons: tuple[str, ...] = ("5y", "10y")
    step: str = "1m"
    entry: Averaging = Averaging()
    exit: Averaging = Averaging()
    currency: str = "INR"
    real: bool = False
    inflation_asset: str | None = None
    total_return: bool = False
    common_period: bool = True
    start: str | None = None
    end: str | None = None

    def __post_init__(self):
        for name, items in (("assets", self.assets), ("horizons", self.horizons)):
            if (
                not isinstance(items, (tuple, list))
                or not items
                or not all(isinstance(item, str) and item.strip() for item in items)
                or len(items) != len(set(items))
            ):
                raise ValueError(f"{name} must be a nonempty list of unique strings")
        if not isinstance(self.entry, Averaging) or not isinstance(self.exit, Averaging):
            raise ValueError("Entry and exit settings must be averaging configurations")
        for name in ("real", "total_return", "common_period"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be true or false")
        if self.inflation_asset is not None and (
            not isinstance(self.inflation_asset, str)
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", self.inflation_asset)
        ):
            raise ValueError("Inflation asset must be a configured asset identifier")
        for duration in (*self.horizons, self.step):
            offset(duration)
        if self.currency not in {"INR", "USD", "native"}:
            raise ValueError("Currency must be INR, USD or native")
        for value in (self.start, self.end):
            if value is not None:
                if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    raise ValueError("Dates must use YYYY-MM-DD")
                pd.Timestamp(value)
        if self.start and self.end and pd.Timestamp(self.start) > pd.Timestamp(self.end):
            raise ValueError("Start date must precede end date")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict):
        if not isinstance(value, dict):
            raise ValueError("Analysis settings must be a mapping")
        settings = dict(value)
        for key in ("assets", "horizons"):
            if key in settings:
                if not isinstance(settings[key], (list, tuple)):
                    raise ValueError(f"{key} must be a list")
                settings[key] = tuple(settings[key])
        for key in ("entry", "exit"):
            if key in settings:
                if not isinstance(settings[key], dict):
                    raise ValueError(f"{key} must be a mapping")
                settings[key] = Averaging(**settings[key])
        return cls(**settings)


def check_prices(prices: pd.Series, *, allow_missing: bool = False):
    if (
        prices.empty
        or not isinstance(prices.index, pd.DatetimeIndex)
        or prices.index.hasnans
        or prices.index.tz is not None
        or not prices.index.equals(prices.index.normalize())
        or not is_numeric_dtype(prices.dtype)
        or is_bool_dtype(prices.dtype)
        or is_complex_dtype(prices.dtype)
        or not prices.index.is_monotonic_increasing
        or not prices.index.is_unique
        or (not allow_missing and prices.isna().any())
        or not np.isfinite(prices.dropna() if allow_missing else prices).all()
        or prices.le(0).any()
    ):
        raise ValueError("Prices must be positive, finite and sorted on unique dates")


def align_backward(reference: pd.Series, dates: pd.DatetimeIndex, tolerance: int) -> pd.Series:
    """Use only observations dated on or before each target date."""
    check_prices(reference)
    return reference.reindex(dates, method="ffill", tolerance=pd.Timedelta(days=tolerance))


def transform(
    prices: pd.Series,
    source_currency: str,
    target_currency: str,
    fx: pd.Series | None = None,
    cpi: pd.Series | None = None,
) -> pd.Series:
    check_prices(prices)
    if source_currency not in {"INR", "USD"} or target_currency not in {"INR", "USD", "native"}:
        raise ValueError("Unsupported currency")
    converted = prices.copy()
    if target_currency != "native" and source_currency != target_currency:
        if fx is None:
            raise ValueError("USD/INR history is required for currency conversion")
        rate = align_backward(fx, prices.index, 7)
        converted = prices * rate if source_currency == "USD" else prices / rate
    if cpi is not None:
        # Monthly CPI is an ex-post purchasing-power adjustment.
        inflation = align_backward(cpi, prices.index, 62)
        # End coverage is bounded by the latest observed CPI month.
        inflation.loc[inflation.index > cpi.index[-1]] = np.nan
        converted = converted / inflation * cpi.iloc[0]
    return converted


def average_prices(prices: pd.Series, config: Averaging, frequency: str) -> pd.Series:
    if frequency not in {"daily", "monthly"}:
        raise ValueError("Unsupported observation frequency")
    if frequency == "monthly" and config.method != "close" and config.period[-1] in "dw":
        raise ValueError("Monthly data requires monthly or longer averaging")
    if config.method == "close":
        return prices.copy()
    duration = offset(config.period)
    starts = pd.DatetimeIndex([date - duration for date in prices.index])
    if frequency == "monthly":
        # Monthly observations represent whole months, including February and leap years.
        starts = starts + pd.offsets.MonthEnd(0)
    left = prices.index.searchsorted(starts, side="right")
    right = np.arange(len(prices)) + 1
    values = prices.to_numpy()
    valid = np.isfinite(values)
    counts = np.r_[0, np.cumsum(valid.astype(int))]
    sums = np.r_[0.0, np.cumsum(np.where(valid, values, 0))]
    logs = np.r_[0.0, np.cumsum(np.where(valid, np.log(values), 0))]
    result = np.full(len(values), np.nan)
    for i, (lo, hi) in enumerate(zip(left, right)):
        # Require a full period of available history and all observations within it.
        if starts[i] < prices.index[0] or counts[hi] - counts[lo] != hi - lo:
            continue
        if config.method == "median":
            result[i] = np.median(values[lo:hi])
        elif config.method == "geometric":
            result[i] = np.exp((logs[hi] - logs[lo]) / (hi - lo))
        else:
            result[i] = (sums[hi] - sums[lo]) / (hi - lo)
    return pd.Series(result, index=prices.index)


def rolling_returns(
    prices: pd.Series,
    horizon: str,
    step: str = "1m",
    entry: Averaging = Averaging(),
    exit: Averaging = Averaging(),
    frequency: str = "daily",
    start: str | None = None,
    end: str | None = None,
) -> pd.DataFrame:
    check_prices(prices, allow_missing=True)
    duration, stride = offset(horizon), offset(step)
    if frequency == "monthly" and step[-1] in "dw":
        raise ValueError("Monthly data requires a monthly or longer rolling step")
    if not prices.index.is_monotonic_increasing or not prices.index.is_unique:
        raise ValueError("Prices must have sorted unique dates")
    opening = average_prices(prices, entry, frequency)
    closing = average_prices(prices, exit, frequency)
    # End-of-month anchors give daily and monthly series the same comparison calendar.
    first = max(prices.index[0], pd.Timestamp(start)) if start else prices.index[0]
    last = min(prices.index[-1], pd.Timestamp(end)) if end else prices.index[-1]
    anchor = first
    if step[-1] in "my":
        anchor = first + pd.offsets.MonthEnd(0)
    tolerance = pd.Timedelta(days=7 if frequency == "daily" else 35)
    gaps = prices.index.to_series().diff().gt(tolerance)
    bad = prices.isna() | gaps.to_numpy()
    bad_prefix = np.r_[0, np.cumsum(bad)]
    records = []
    number = 0
    while anchor <= last:
        target = anchor + duration
        if anchor.is_month_end and horizon[-1] in "my":
            target += pd.offsets.MonthEnd(0)
        if target > last:
            break
        # Resolve each anchor backward with bounded staleness.
        a = prices.index.searchsorted(anchor, side="right") - 1
        b = prices.index.searchsorted(target, side="right") - 1
        if a >= 0 and b > a:
            first_average = min(
                prices.index[a] - offset(entry.period)
                if entry.method != "close"
                else prices.index[a],
                prices.index[b] - offset(exit.period)
                if exit.method != "close"
                else prices.index[b],
            )
            lo = prices.index.searchsorted(first_average, side="right")
            if (
                anchor - prices.index[a] <= tolerance
                and target - prices.index[b] <= tolerance
                and bad_prefix[b + 1] == bad_prefix[lo]
                and np.isfinite(opening.iloc[a])
                and np.isfinite(closing.iloc[b])
                and prices.iloc[max(0, lo) : b + 1].notna().all()
            ):
                years = (prices.index[b] - prices.index[a]).days / 365.2425
                ratio = closing.iloc[b] / opening.iloc[a]
                records.append(
                    [
                        anchor,
                        prices.index[a],
                        prices.index[b],
                        opening.iloc[a],
                        closing.iloc[b],
                        years,
                        ratio - 1,
                        ratio ** (1 / years) - 1,
                    ]
                )
        number += 1
        anchor = first + number * stride
        if step[-1] in "my":
            anchor += pd.offsets.MonthEnd(0)
    return pd.DataFrame(records, columns=COLUMNS)


def statistics(windows: pd.DataFrame, threshold: float = 0.12) -> dict:
    returns = windows["cagr"]
    if returns.empty:
        return {"windows": 0}
    return {
        "windows": len(returns),
        "mean": returns.mean(),
        "median": returns.median(),
        "worst": returns.min(),
        "best": returns.max(),
        "p10": returns.quantile(0.1),
        "p90": returns.quantile(0.9),
        "positive": returns.gt(0).mean(),
        "above_target": returns.gt(threshold).mean(),
    }


def drawdown_episodes(prices: pd.Series) -> pd.DataFrame:
    clean = prices.dropna()
    records = []
    if clean.empty:
        return pd.DataFrame()
    peak_date, peak = clean.index[0], clean.iloc[0]
    trough_date, trough = peak_date, peak
    for date, price in clean.items():
        if price >= peak:
            if trough < peak:
                records.append(
                    [peak_date, trough_date, date, trough / peak - 1, (date - peak_date).days]
                )
            peak_date, peak = date, price
            trough_date, trough = date, price
        elif price < trough:
            trough_date, trough = date, price
    if trough < peak:
        records.append(
            [peak_date, trough_date, pd.NaT, trough / peak - 1, (clean.index[-1] - peak_date).days]
        )
    return pd.DataFrame(
        records, columns=["peak", "trough", "recovery", "drawdown", "underwater_days"]
    )


def regimes(prices: pd.Series, threshold: float = 0.2, method: str = "drawdown") -> pd.DataFrame:
    if not 0 < threshold < 1:
        raise ValueError("Reversal threshold must be between zero and one")
    clean = prices.dropna()
    if clean.empty:
        return pd.DataFrame()
    if method == "moving_average":
        fast = clean.rolling("50D").mean()
        slow = clean.rolling("200D", min_periods=2).mean()
        spread = fast / slow - 1
        labels = pd.Series(
            np.select([spread > 0.02, spread < -0.02], ["Bull", "Bear"], default="Sideways"),
            index=clean.index,
        )
    elif method == "drawdown":
        state, peak, trough = "Sideways", clean.iloc[0], clean.iloc[0]
        states = []
        for price in clean:
            peak, trough = max(peak, price), min(trough, price)
            if state != "Bear" and price <= peak * (1 - threshold):
                state, trough = "Bear", price
            elif state != "Bull" and price >= trough * (1 + threshold):
                state, peak = "Bull", price
            states.append(state)
        labels = pd.Series(states, index=clean.index)
    else:
        raise ValueError("Choose drawdown or moving_average")
    records = []
    for _, group in labels.groupby(labels.ne(labels.shift()).cumsum()):
        chunk = clean.loc[group.index]
        years = (chunk.index[-1] - chunk.index[0]).days / 365.2425
        change = chunk.iloc[-1] / chunk.iloc[0] - 1
        records.append(
            {
                "regime": group.iloc[0],
                "start": chunk.index[0],
                "end": chunk.index[-1],
                "return": change,
                "cagr": (1 + change) ** (1 / years) - 1 if years else np.nan,
                "max_drawdown": (chunk / chunk.cummax() - 1).min(),
            }
        )
    return pd.DataFrame(records)
