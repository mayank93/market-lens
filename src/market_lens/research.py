"""Shared orchestration for CLI and dashboard."""

from dataclasses import dataclass

import pandas as pd

from .analytics import COLUMNS, Analysis, rolling_returns, statistics, transform
from .registry import Asset
from .storage import Cache, History


@dataclass
class Result:
    windows: pd.DataFrame
    summaries: pd.DataFrame
    prices: dict[str, pd.Series]
    histories: dict[str, History]
    warnings: list[str]


def analyze(config: Analysis, registry: dict[str, Asset], cache: Cache) -> Result:
    histories, prices, warnings = {}, {}, []
    frames = []
    for asset_id in config.assets:
        if asset_id not in registry:
            raise ValueError(f"Unknown asset {asset_id}")
        asset = registry[asset_id]
        if asset.basis not in {"price", "total", "adjusted"}:
            raise ValueError(f"{asset.name} is a reference series, select an investable asset")
        if config.total_return and asset.basis == "price":
            if not asset.total_return_id:
                raise ValueError(f"{asset.name} has no configured total-return history")
            asset = registry[asset.total_return_id]
        history = cache.read(asset)
        if history is None:
            raise ValueError(f"No cached history for {asset.id}. Download or import it first.")
        histories[asset_id] = history
        target = asset.currency if config.currency == "native" else config.currency
        fx = None
        if target != asset.currency:
            fx_history = cache.read(registry["usdinr"])
            if fx_history is None:
                raise ValueError("Download usdinr before converting currencies")
            fx = fx_history.prices
            histories["usdinr"] = fx_history
        cpi = None
        if config.real:
            cpi_id = config.inflation_asset or f"cpi_{target.lower()}"
            cpi_asset = registry.get(cpi_id)
            if cpi_asset is None or cpi_asset.basis != "cpi" or cpi_asset.currency != target:
                raise ValueError(f"{cpi_id} must be a CPI series in {target}")
            cpi_history = cache.read(cpi_asset)
            if cpi_history is None:
                raise ValueError(f"Download {cpi_id} before adjusting for inflation")
            cpi = cpi_history.prices
            histories[cpi_id] = cpi_history
        converted = transform(history.prices, asset.currency, target, fx, cpi)
        if not converted.notna().any():
            raise ValueError(f"{asset.name}: no usable FX or CPI coverage for this history")
        prices[asset_id] = converted
        if converted.isna().any():
            warnings.append(f"{asset.name}: missing FX or CPI coverage excludes affected windows.")
        gaps = history.prices.index.to_series().diff().dt.days
        gap_count = gaps.gt(7 if asset.frequency == "daily" else 35).sum()
        if gap_count:
            warnings.append(f"{asset.name}: {gap_count} large observation gaps detected.")
        warnings.append(
            f"{asset.name}: {history.source.basis} returns from {history.source.provider}, "
            f"{history.prices.index[0].date()} to {history.prices.index[-1].date()}."
        )
    common_start, common_end = config.start, config.end
    if config.common_period:
        common_start = str(
            max(
                *[series.first_valid_index() for series in prices.values()],
                pd.Timestamp(config.start) if config.start else pd.Timestamp.min,
            ).date()
        )
        common_end = str(
            min(
                *[series.last_valid_index() for series in prices.values()],
                pd.Timestamp(config.end) if config.end else pd.Timestamp.max,
            ).date()
        )
    for asset_id, series in prices.items():
        for horizon in config.horizons:
            windows = rolling_returns(
                series,
                horizon,
                config.step,
                config.entry,
                config.exit,
                histories[asset_id].source.frequency,
                common_start,
                common_end,
            )
            if windows.empty:
                warnings.append(f"{asset_id} · {horizon}: no completed windows match the settings.")
            windows["asset"] = asset_id
            windows["horizon"] = horizon
            if not windows.empty:
                frames.append(windows)
    combined = (
        pd.concat(frames, ignore_index=True)
        if frames
        else pd.DataFrame(columns=[*COLUMNS, "asset", "horizon"])
    )
    if config.common_period and not combined.empty:
        complete = combined.groupby(["horizon", "anchor"]).asset.transform("nunique")
        combined = combined.loc[complete.eq(len(config.assets))].reset_index(drop=True)
    summaries = []
    for (asset_id, horizon), group in combined.groupby(["asset", "horizon"], sort=False):
        summaries.append({"asset": asset_id, "horizon": horizon, **statistics(group)})
    summary_columns = [
        "asset",
        "horizon",
        "windows",
        "mean",
        "median",
        "worst",
        "best",
        "p10",
        "p90",
        "positive",
        "above_target",
    ]
    visible_prices = {
        asset_id: series.loc[common_start:common_end] for asset_id, series in prices.items()
    }
    return Result(
        combined,
        pd.DataFrame(summaries, columns=summary_columns),
        visible_prices,
        histories,
        warnings,
    )


def insights(windows: pd.DataFrame) -> list[str]:
    messages = []
    for (asset, horizon), sample in windows.groupby(["asset", "horizon"], sort=False):
        stats = statistics(sample)
        worst = sample.loc[sample.cagr.idxmin()]
        messages.append(
            f"{asset} · {horizon}: {stats['positive']:.1%} of {stats['windows']:,} completed "
            f"windows gained value. Median CAGR was {stats['median']:.2%}. "
            f"The lowest CAGR was {stats['worst']:.2%}, from {worst.start.date()} "
            f"to {worst.end.date()}. Sample entry dates run from "
            f"{sample.start.min().date()} to {sample.start.max().date()}."
        )
    return messages


def missing_history(config: Analysis, registry: dict[str, Asset], cache: Cache) -> list[Asset]:
    """Find unavailable asset and reference histories for a pending analysis."""
    required = {}
    for asset_id in config.assets:
        asset = registry.get(asset_id)
        if asset is None or asset.basis not in {"price", "total", "adjusted"}:
            raise ValueError(f"Unknown investment asset {asset_id}")
        if config.total_return and asset.basis == "price":
            if not asset.total_return_id:
                raise ValueError(f"{asset.name} has no configured total-return history")
            asset = registry[asset.total_return_id]
        required[asset.id] = asset
        target = asset.currency if config.currency == "native" else config.currency
        if target != asset.currency:
            required["usdinr"] = registry["usdinr"]
        if config.real:
            cpi_id = config.inflation_asset or f"cpi_{target.lower()}"
            cpi = registry.get(cpi_id)
            if cpi is None or cpi.basis != "cpi" or cpi.currency != target:
                raise ValueError(f"{cpi_id} must be a CPI series in {target}")
            required[cpi_id] = cpi
    return [asset for asset in required.values() if cache.read(asset) is None]
