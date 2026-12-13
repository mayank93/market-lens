from pathlib import Path
from typing import Annotated

import typer
import yaml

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
            for attempt in history.source.attempts:
                typer.echo(f"  {attempt}")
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
    failed = False
    for asset in registry_for(registry).values():
        try:
            history = cache.read(asset)
        except ValueError as error:
            typer.echo(str(error), err=True)
            failed = True
            continue
        details = coverage(history) if history else "no local history"
        typer.echo(f"{asset.id:<20} {asset.name} · {asset.currency} · {asset.basis} · {details}")
    if failed:
        raise typer.Exit(1)


@app.command()
def analyze(
    assets: str = "nifty50,nasdaq_composite,gold",
    windows: str = "5y,10y",
    step: str = "1m",
    currency: str = "INR",
    entry_period: str = "1m",
    exit_period: str = "1m",
    method: str = "mean",
    real: bool = False,
    inflation_asset: str | None = None,
    total_return: bool = False,
    common_period: bool = True,
    config: Annotated[Path | None, typer.Option(exists=True)] = None,
    output: Path = Path("exports"),
    html: Annotated[
        bool, typer.Option(help="Also export a standalone interactive report.")
    ] = False,
    data_dir: DataDir = DEFAULT_DATA,
    registry: RegistryFile = None,
) -> None:
    """Export rolling windows, statistics, provenance and reproducible settings."""
    import json
    from dataclasses import asdict

    from .analytics import Analysis, Averaging
    from .research import analyze as run_analysis

    try:
        settings = (
            Analysis.from_dict(yaml.safe_load(config.read_text()))
            if config
            else Analysis(
                assets=selected_ids(assets),
                horizons=selected_ids(windows),
                step=step,
                currency=currency,
                entry=Averaging(entry_period, method),
                exit=Averaging(exit_period, method),
                real=real,
                inflation_asset=inflation_asset,
                total_return=total_return,
                common_period=common_period,
            )
        )
        result = run_analysis(settings, registry_for(registry), Cache(data_dir))
        output.mkdir(parents=True, exist_ok=True)
        result.windows.to_csv(output / "windows.csv", index=False)
        result.summaries.to_csv(output / "statistics.csv", index=False)
        (output / "analysis.yaml").write_text(yaml.safe_dump(settings.to_dict()))
        (output / "provenance.json").write_text(
            json.dumps(
                {key: asdict(value.source) for key, value in result.histories.items()}, indent=2
            )
        )
        if html:
            from .report import render_report

            (output / "report.html").write_text(render_report(result, settings), encoding="utf-8")
    except (ValueError, TypeError, OSError, yaml.YAMLError) as error:
        fail(str(error))
    typer.echo(result.summaries.to_string(index=False))
    typer.echo(f"Saved results to {output}")


@app.command()
def dashboard(
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8501,
    check: Annotated[bool, typer.Option(help="Check the running local server and exit.")] = False,
    offline: Annotated[bool, typer.Option(help="Use cached and imported data only.")] = False,
    data_dir: DataDir = DEFAULT_DATA,
    registry: RegistryFile = None,
) -> None:
    """Launch the local Streamlit research dashboard."""
    import os
    import subprocess
    import sys
    from http.client import HTTPConnection, HTTPException
    from importlib.resources import files

    host = "127.0.0.1"
    url = f"http://{host}:{port}"
    if check:
        connection = HTTPConnection(host, port, timeout=3)
        try:
            connection.request("GET", "/_stcore/health")
            response = connection.getresponse()
            if response.status != 200 or response.read(3) != b"ok":
                fail(
                    f"No healthy dashboard at {url}. Check the server terminal or try another port."
                )
        except (OSError, HTTPException):
            fail(
                f"The local dashboard is unreachable at {url}. "
                f"Start it with market-lens dashboard --port {port} and keep that process running."
            )
        finally:
            connection.close()
        typer.echo(f"Dashboard is healthy at {url}.")
        return

    environment = dict(os.environ, MARKET_LENS_DATA_DIR=str(data_dir.resolve()))
    if offline:
        environment["MARKET_LENS_OFFLINE"] = "1"
    if registry:
        environment["MARKET_LENS_REGISTRY"] = str(registry.resolve())
    raise typer.Exit(
        subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(files("market_lens").joinpath("dashboard.py")),
                f"--server.address={host}",
                f"--browser.serverAddress={host}",
                f"--browser.serverPort={port}",
                "--client.showErrorLinks=false",
                "--server.headless=true",
                f"--server.port={port}",
                "--browser.gatherUsageStats=false",
            ],
            env=environment,
        )
    )


@app.command()
def simulate(
    asset: str,
    start: str,
    end: str,
    initial: float = 100000.0,
    monthly: float = 0.0,
    currency: str = "INR",
    output: Path = Path("exports/simulation"),
    data_dir: DataDir = DEFAULT_DATA,
    registry: RegistryFile = None,
):
    """Simulate historical contributions using observed execution prices."""
    import json

    from .analytics import Analysis
    from .research import analyze as run_analysis
    from .simulation import simulate as run_simulation

    try:
        result = run_analysis(
            Analysis(assets=(asset,), currency=currency), registry_for(registry), Cache(data_dir)
        )
        simulation = run_simulation(
            result.prices[asset],
            start,
            end,
            initial,
            monthly,
            result.histories[asset].source.frequency,
        )
        simulation.summary.update(asset=asset, currency=currency)
        output.mkdir(parents=True, exist_ok=True)
        simulation.transactions.to_csv(output / "transactions.csv", index=False)
        simulation.values.to_csv(output / "values.csv")
        (output / "summary.json").write_text(
            json.dumps(simulation.summary, indent=2, allow_nan=False)
        )
    except (ValueError, TypeError, OSError) as error:
        fail(str(error))
    typer.echo(json.dumps(simulation.summary, indent=2))


@app.command()
def serve(data_dir: DataDir = DEFAULT_DATA, registry: RegistryFile = None):
    """Expose cached research through a read-only stdio MCP server."""
    from .mcp_server import create_server

    try:
        server = create_server(data_dir.resolve(), registry)
    except (ValueError, TypeError, OSError) as error:
        fail(str(error))
    server.run(transport="stdio")
