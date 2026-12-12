import re
from dataclasses import dataclass
from datetime import date
from importlib.resources import files
from pathlib import Path

import yaml

CORE = ("nifty50", "nasdaq_composite", "nasdaq100", "sp500", "gold")
ASSET_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}")


@dataclass(frozen=True)
class Source:
    provider: str
    symbol: str
    start: str | None = None

    def __post_init__(self) -> None:
        if self.provider not in {"fred", "yahoo", "world_bank", "nse", "mospi"} or not self.symbol:
            raise ValueError(f"Invalid provider or symbol for {self.provider}")
        if self.start is not None:
            date.fromisoformat(self.start)


@dataclass(frozen=True)
class Asset:
    id: str
    name: str
    currency: str
    frequency: str
    basis: str
    sources: tuple[Source, ...] = ()
    total_return_id: str | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, str)
            or not ASSET_ID.fullmatch(self.id)
            or not isinstance(self.name, str)
            or not self.name.strip()
        ):
            raise ValueError("Each asset needs a name and a safe lowercase identifier")
        if self.currency not in {"INR", "USD"}:
            raise ValueError(f"{self.id}: currency must be INR or USD")
        if self.frequency not in {"daily", "monthly"}:
            raise ValueError(f"{self.id}: frequency must be daily or monthly")
        if self.basis not in {"price", "total", "adjusted", "fx", "cpi"}:
            raise ValueError(f"{self.id}: unsupported price basis {self.basis}")


def load_registry(custom: Path | None = None) -> dict[str, Asset]:
    registry = {}
    documents = [files("market_lens").joinpath("assets.yaml")]
    if custom is not None:
        documents.append(custom)
    for document in documents:
        try:
            rows = yaml.safe_load(document.read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            raise ValueError(f"Invalid YAML in asset registry {document.name}") from error
        if not isinstance(rows, dict) or not isinstance(rows.get("assets"), list):
            raise ValueError("The asset registry requires an assets list")
        seen = set()
        for row in rows["assets"]:
            if not isinstance(row, dict):
                raise ValueError("Each registry entry must be a mapping")
            sources = row.get("sources", [])
            if not isinstance(sources, list) or not all(isinstance(s, dict) for s in sources):
                raise ValueError("Asset sources must be a list of mappings")
            asset = Asset(
                **{key: value for key, value in row.items() if key != "sources"},
                sources=tuple(Source(**source) for source in sources),
            )
            if asset.id in seen:
                raise ValueError(f"Duplicate asset {asset.id}")
            seen.add(asset.id)
            registry[asset.id] = asset
    for asset in registry.values():
        if asset.total_return_id:
            target = registry.get(asset.total_return_id)
            if (
                target is None
                or target.basis not in {"total", "adjusted"}
                or target.currency != asset.currency
            ):
                raise ValueError(f"{asset.id}: invalid total-return companion")
    return registry
