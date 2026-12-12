"""Read-only stdio tools over the explicitly selected local cache."""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .analytics import Analysis
from .comparisons import comparison_panel, rotation
from .portfolio import backtest
from .registry import load_registry
from .research import analyze
from .simulation import simulate
from .storage import Cache

Limit = Annotated[int, Field(ge=1, le=1000, description="Maximum returned records per table")]
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def records(table: pd.DataFrame, limit: int) -> dict[str, Any]:
    return {
        "records": json.loads(
            table.head(limit).to_json(
                orient="records",
                date_format="iso",
                double_precision=15,
            )
        ),
        "row_count": len(table),
        "truncated": len(table) > limit,
    }


def compute(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (ValueError, TypeError, OverflowError, OSError) as error:
        raise ToolError(str(error)) from error


def create_server(data_dir: Path, registry_path: Path | None = None) -> MCPServer:
    catalog = load_registry(registry_path)
    cache = Cache(data_dir)
    server = MCPServer(
        "Market Lens",
        instructions=(
            "Historical research using the configured local cache. Tools reuse observed data "
            "and computed records. Download missing data through the CLI or dashboard. "
            "Rolling windows overlap and historical statistics are descriptive."
        ),
    )

    def research(settings):
        config = compute(Analysis.from_dict, settings)
        if len(config.assets) > 12 or len(config.horizons) > 8:
            raise ToolError("Request at most twelve assets and eight horizons")
        return config, compute(analyze, config, catalog, cache)

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def list_assets() -> dict[str, Any]:
        """List configured assets, price bases, currencies and cached date coverage."""
        assets = []
        for asset in catalog.values():
            history = compute(cache.read, asset)
            assets.append(
                {
                    "id": asset.id,
                    "name": asset.name,
                    "currency": asset.currency,
                    "basis": asset.basis,
                    "frequency": asset.frequency,
                    "cached": history is not None,
                    "start": str(history.prices.index[0].date()) if history else None,
                    "end": str(history.prices.index[-1].date()) if history else None,
                }
            )
        return {"assets": assets}

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def get_asset_history(
        asset: str,
        start: str | None = None,
        end: str | None = None,
        limit: Limit = 500,
    ) -> dict[str, Any]:
        """Read cached asset observations in a date range with provider provenance."""
        if asset not in catalog:
            raise ToolError("Unknown asset identifier")
        history = compute(cache.read, catalog[asset])
        if history is None:
            raise ToolError(f"Download or import {asset} through the dashboard or CLI")
        dates = compute(Analysis, assets=(asset,), start=start, end=end)
        prices = history.prices.loc[dates.start : dates.end]
        return {
            **records(prices.rename("price").rename_axis("date").reset_index(), limit),
            "asset": asset,
            "provenance": asdict(history.source),
        }

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def get_rolling_returns(settings: dict, limit: Limit = 500) -> dict[str, Any]:
        """Calculate cached rolling windows from Analysis settings and return statistics."""
        config, result = research(settings)
        return {
            **records(result.windows, limit),
            "statistics": records(result.summaries, 100)["records"],
            "settings": config.to_dict(),
            "warnings": result.warnings,
            "provenance": {key: asdict(value.source) for key, value in result.histories.items()},
        }

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def compare_assets(
        settings: dict, window_months: int = 12, limit: Limit = 500
    ) -> dict[str, Any]:
        """Compare common-currency monthly returns, correlations, ratios and leadership."""
        config, result = research(settings)
        comparison = compute(rotation, compute(comparison_panel, result, config), window_months)
        return {
            "returns": records(comparison.returns.reset_index(), limit),
            "correlations": records(comparison.correlations.rename_axis("asset").reset_index(), 12),
            "rolling_correlations": records(comparison.rolling_correlations, limit),
            "ratios": records(comparison.ratios.reset_index(), limit),
            "leadership": records(comparison.leadership, limit),
        }

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def simulate_investment(
        asset: str,
        start: str,
        end: str,
        initial: float = 100000.0,
        monthly: float = 0.0,
        currency: str = "INR",
        limit: Limit = 500,
    ) -> dict[str, Any]:
        """Simulate historical contributions and report XIRR using cached nominal prices."""
        _, result = research({"assets": [asset], "currency": currency})
        simulation = compute(
            simulate,
            result.prices[asset],
            start,
            end,
            initial,
            monthly,
            result.histories[asset].source.frequency,
        )
        return {
            "asset": asset,
            "currency": currency,
            "summary": simulation.summary,
            "transactions": records(simulation.transactions, limit),
            "values": records(simulation.values.rename_axis("date").reset_index(), limit),
        }

    @server.tool(annotations=READ_ONLY, structured_output=True)
    def get_portfolio_performance(
        settings: dict,
        weights: dict[str, float],
        initial: float = 100000.0,
        rebalance_months: int = 0,
        limit: Limit = 500,
    ) -> dict[str, Any]:
        """Backtest monthly portfolio weights and calendar rebalancing from the local cache."""
        config, result = research(settings)
        if config.real:
            raise ToolError("Use nominal prices for portfolio capital accounting")
        portfolio = compute(
            backtest,
            compute(comparison_panel, result, config),
            weights,
            initial,
            rebalance_months,
        )
        return {
            "values": records(portfolio.values.reset_index(), limit),
            "allocations": records(portfolio.allocations, limit),
            "contributions": records(portfolio.contributions, limit),
        }

    return server
