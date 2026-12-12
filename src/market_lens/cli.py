from pathlib import Path
from typing import Annotated

import typer

from .providers import import_history
from .registry import CORE, Asset, load_registry
from .storage import Cache, History

app = typer.Typer(no_args_is_help=True, add_completion=False)
DEFAULT_DATA = Path("data")
DataDir = Annotated[Path, typer.Option(envvar="MARKET_LENS_DATA_DIR")]
RegistryFile = Annotated[Path | None, typer.Option(envvar="MARKET_LENS_REGISTRY")]


def registry_for(path: Path | None) -> dict[str, Asset]:
    try:
        return load_registry(path)
    except (OSError, TypeError, ValueError) as error:
        fail(str(error))


def fail(message: str) -> None:
    typer.echo(message, err=True)
    raise typer.Exit(1)


def selected_ids(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))


def coverage(history: History) -> str:
    dates = history.prices.index
    return (
        f"{dates[0].date()} to {dates[-1].date()} · {len(dates):,} observations · "
        f"{history.source.provider} {history.source.symbol}"
    )


@app.command()
def sync(
    assets: Annotated[str, typer.Option(help="Comma-separated asset IDs")] = "",
    all_assets: Annotated[bool, typer.Option("--all")] = False,
    full: Annotated[bool, typer.Option("--full", help="Re-fetch complete history")] = False,
    incremental: Annotated[bool, typer.Option("--incremental", help="Use cached history")] = False,
    data_dir: DataDir = DEFAULT_DATA,
    registry: RegistryFile = None,
) -> None:
    """Download historical data. Incremental refresh is the default."""
    catalog = registry_for(registry)
    if all_assets and assets or full and incremental:
        fail("Choose --all or --assets and --full or --incremental")
    ids = (
        tuple(asset.id for asset in catalog.values() if asset.sources)
        if all_assets
        else selected_ids(assets)
        if assets
        else (*CORE, "usdinr")
    )
    if not ids or set(ids) - catalog.keys():
        fail(f"Unknown or empty asset selection: {', '.join(set(ids) - catalog.keys())}")
    cache = Cache(data_dir)
    failed = False
    for asset_id in ids:
        try:
            history = cache.sync(catalog[asset_id], full=full)
            typer.echo(f"{asset_id}  {coverage(history)}")
        except (ValueError, OSError) as error:
            typer.echo(str(error), err=True)
            failed = True
    if failed:
        raise typer.Exit(1)


@app.command("import")
def import_file(
    asset_id: str,
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    date_column: str = "date",
    price_column: str = "price",
    data_dir: DataDir = DEFAULT_DATA,
    registry: RegistryFile = None,
) -> None:
    """Import local history for one configured asset."""
    asset = registry_for(registry).get(asset_id)
    if asset is None:
        fail(f"Unknown asset {asset_id}")
    try:
        prices = import_history(path.read_bytes(), path.name, asset, date_column, price_column)
        history = Cache(data_dir).import_prices(asset, prices)
    except (ValueError, OSError) as error:
        fail(str(error))
    typer.echo(f"{asset.id}  {coverage(history)}")


@app.command()
def catalog(data_dir: DataDir = DEFAULT_DATA, registry: RegistryFile = None) -> None:
    """List configured assets and locally available history."""
    cache = Cache(data_dir)
    for asset in registry_for(registry).values():
        history = cache.read(asset)
        details = coverage(history) if history else "no local history"
        typer.echo(f"{asset.id:<20} {asset.name} · {asset.currency} · {asset.basis} · {details}")
