import asyncio

import pandas as pd
from mcp import Client

from market_lens.mcp_server import create_server
from market_lens.registry import load_registry
from market_lens.storage import Cache


def test_mcp_tools_use_cached_data_validate_limits_and_preserve_files(tmp_path, monkeypatch):
    catalog = load_registry()
    cache = Cache(tmp_path)
    dates = pd.date_range("2000-01-01", "2015-12-31", freq="B")
    cache.import_prices(catalog["nifty50"], pd.Series(100.0, index=dates))
    cache.import_prices(catalog["sbin"], pd.Series(120.0, index=dates))
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}

    def unexpected(*_args, **_kwargs):
        raise AssertionError("MCP must not refresh cached data")

    monkeypatch.setattr(Cache, "sync", unexpected)

    async def run():
        async with Client(
            create_server(tmp_path), raise_exceptions=True, read_timeout_seconds=10
        ) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools.tools} == {
                "list_assets",
                "get_asset_history",
                "get_rolling_returns",
                "compare_assets",
                "simulate_investment",
                "get_portfolio_performance",
            }
            assert all(tool.annotations.read_only_hint for tool in tools.tools)
            history = await client.call_tool("get_asset_history", {"asset": "nifty50", "limit": 2})
            assert not history.is_error
            assert len(history.structured_content["records"]) == 2
            assert history.structured_content["truncated"]
            windows = await client.call_tool(
                "get_rolling_returns", {"settings": {"assets": ["nifty50"]}, "limit": 3}
            )
            assert not windows.is_error
            assert len(windows.structured_content["records"]) == 3
            invalid = await client.call_tool(
                "get_asset_history", {"asset": "../private", "limit": 2}
            )
            assert invalid.is_error
            invalid = await client.call_tool(
                "get_asset_history", {"asset": "nifty50", "limit": 1001}
            )
            assert invalid.is_error
            simulation = await client.call_tool(
                "simulate_investment",
                {
                    "asset": "nifty50",
                    "start": "2001-01-01",
                    "end": "2010-01-01",
                },
            )
            assert not simulation.is_error
            assert simulation.structured_content["summary"]["gain"] == 0
            comparison = await client.call_tool(
                "compare_assets",
                {
                    "settings": {"assets": ["nifty50", "sbin"]},
                    "window_months": 12,
                    "limit": 2,
                },
            )
            assert not comparison.is_error
            assert len(comparison.structured_content["leadership"]["records"]) == 2
            portfolio = await client.call_tool(
                "get_portfolio_performance",
                {
                    "settings": {"assets": ["nifty50", "sbin"]},
                    "weights": {"nifty50": 0.5, "sbin": 0.5},
                    "limit": 2,
                },
            )
            assert not portfolio.is_error
            assert portfolio.structured_content["values"]["records"][0]["nav"] == 100

    asyncio.run(run())
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before
