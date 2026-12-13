import fcntl
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from .analytics import check_prices
from .providers import FETCH, location
from .registry import ASSET_ID, Asset, Source


@dataclass(frozen=True)
class Provenance:
    provider: str
    symbol: str
    url: str
    currency: str
    frequency: str
    basis: str
    refreshed_at: str
    reconciled_at: str
    attempts: tuple[str, ...] = ()

    def __post_init__(self):
        refreshed = datetime.fromisoformat(self.refreshed_at)
        reconciled = datetime.fromisoformat(self.reconciled_at)
        if refreshed.tzinfo is None or reconciled.tzinfo is None or reconciled > refreshed:
            raise ValueError("Cache refresh timestamps must be ordered and timezone-aware")

    @property
    def elapsed_days(self) -> int:
        return (datetime.now(UTC) - datetime.fromisoformat(self.reconciled_at)).days


@dataclass(frozen=True)
class History:
    prices: pd.Series
    source: Provenance


class Cache:
    def __init__(self, root: Path, *, offline: bool = False):
        self.root = root
        self.offline = offline

    def _path(self, asset_id: str) -> Path:
        if not ASSET_ID.fullmatch(asset_id):
            raise ValueError("Invalid asset identifier")
        return self.root / f"{asset_id}.parquet"

    def read(self, asset: Asset) -> History | None:
        path = self._path(asset.id)
        if not path.is_file():
            return None
        try:
            with duckdb.connect(config={"threads": 1}) as connection:
                table = connection.execute(
                    "SELECT date, price, provenance FROM read_parquet(?) ORDER BY date",
                    [str(path)],
                ).df()
            if table.empty or table["provenance"].nunique() != 1:
                raise ValueError("Inconsistent or empty cache")
            source = Provenance(**json.loads(table["provenance"].iat[0]))
            check_prices(table.set_index("date")["price"])
            if asset.frequency == "monthly" and not table["date"].dt.is_month_end.all():
                raise ValueError("Monthly cache observations must use month-end dates")
        except (duckdb.Error, ValueError, TypeError, KeyError, IndexError) as error:
            raise ValueError(
                f"{asset.id}: invalid local cache, re-import or use sync --full to repair"
            ) from error
        if (source.currency, source.frequency, source.basis) != (
            asset.currency,
            asset.frequency,
            asset.basis,
        ):
            raise ValueError(f"{asset.id}: cached metadata differs from the asset registry")
        if source.provider != "import" and not any(
            (source.provider, source.symbol) == (provider.provider, provider.symbol)
            for provider in asset.sources
        ):
            raise ValueError(f"{asset.id}: cached provider differs from the asset registry")
        return History(table.set_index("date")["price"], source)

    def _write(self, asset: Asset, history: History) -> None:
        check_prices(history.prices)
        if asset.frequency == "monthly" and not history.prices.index.is_month_end.all():
            raise ValueError("Monthly observations must use month-end dates")
        path = self._path(asset.id)
        frame = history.prices.rename_axis("date").rename("price").reset_index()
        frame["provenance"] = json.dumps(asdict(history.source))
        with tempfile.NamedTemporaryFile(dir=self.root, suffix=".tmp", delete=False) as temp:
            staged = Path(temp.name)
        try:
            with duckdb.connect(config={"threads": 1}) as connection:
                connection.register("observations", frame)
                connection.execute("COPY observations TO ? (FORMAT PARQUET)", [str(staged)])
            with staged.open("rb") as content:
                os.fsync(content.fileno())
            os.replace(staged, path)
        finally:
            staged.unlink(missing_ok=True)

    def _lock(self, asset: Asset):
        self.root.mkdir(parents=True, exist_ok=True)
        return self._path(asset.id).with_suffix(".lock").open("a+b")

    def import_prices(self, asset: Asset, prices: pd.Series) -> History:
        with self._lock(asset) as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            history = History(prices, _provenance(asset))
            self._write(asset, history)
            return history

    def sync(self, asset: Asset, *, full: bool = False) -> History:
        if self.offline:
            raise ValueError("Offline mode blocks downloads. Import a local CSV or XLSX file.")
        if not asset.sources:
            raise ValueError(f"{asset.id}: import a CSV or XLSX to supply this series")
        with self._lock(asset) as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            # A full refresh can recover a cache after deliberate registry changes.
            try:
                previous = self.read(asset)
            except ValueError:
                if not full:
                    raise
                previous = None
            if previous and previous.source.provider == "import" and not full:
                raise ValueError(
                    f"{asset.id}: imported history is protected. Use --full to replace it."
                )
            errors = []
            attempts = []
            for source in asset.sources:
                start = None if full else _incremental_start(asset, source, previous)
                try:
                    prices = FETCH[source.provider](source, asset, start, self.root)
                    if not prices.empty:
                        check_prices(prices)
                    if start and previous is not None:
                        prices = pd.concat([previous.prices, prices])
                        prices = prices[~prices.index.duplicated(keep="last")].sort_index()
                    if prices.empty:
                        raise ValueError("No observations")
                    if previous is not None and (
                        prices.index[0] > previous.prices.index[0]
                        or prices.index[-1] < previous.prices.index[-1]
                    ):
                        raise ValueError("Downloaded history would shorten the current cache")
                    if previous is not None:
                        missing = previous.prices.index.difference(prices.index)
                        if len(missing):
                            raise ValueError(
                                f"Downloaded history would remove {len(missing)} cached observations"
                            )
                except Exception as error:
                    errors.append(f"{source.provider}: {error}")
                    attempts.append(f"{source.provider} failed ({type(error).__name__})")
                    continue
                reconciled_at = previous.source.reconciled_at if start and previous else None
                result = History(
                    prices,
                    _provenance(
                        asset,
                        source,
                        reconciled_at,
                        tuple([*attempts, f"{source.provider} succeeded"]),
                    ),
                )
                self._write(asset, result)
                return result
            raise ValueError(f"{asset.name}: " + " · ".join(errors))


def _incremental_start(asset: Asset, source: Source, previous: History | None) -> date | None:
    if (
        previous is None
        or (source.provider, source.symbol) != (previous.source.provider, previous.source.symbol)
        or source.provider in {"world_bank", "mospi"}
        or previous.source.elapsed_days >= 30
        # Yahoo Close also reflects historical stock splits, requiring a whole-series refresh.
        or source.provider == "yahoo"
    ):
        return None
    overlap = 100 if asset.frequency == "monthly" else 14
    return previous.prices.index[-1].date() - timedelta(days=overlap)


def _provenance(
    asset: Asset,
    source: Source | None = None,
    reconciled_at: str | None = None,
    attempts: tuple[str, ...] = (),
) -> Provenance:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    return Provenance(
        source.provider if source else "import",
        source.symbol if source else asset.id,
        location(source) if source else "",
        asset.currency,
        asset.frequency,
        asset.basis,
        now,
        reconciled_at or now,
        attempts,
    )
