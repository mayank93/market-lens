from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from market_lens.analytics import rolling_returns
from market_lens.charts import return_chart
from market_lens.registry import load_registry
from market_lens.storage import Cache


def test_all_return_views_use_the_same_computed_data():
    dates = pd.date_range("2000-01-01", "2015-01-01", freq="D")
    prices = pd.Series(range(100, 100 + len(dates)), index=dates)
    windows = rolling_returns(prices, "5y")
    windows["asset"] = "example"
    windows["horizon"] = "5y"
    for view in ["Line", "Bar", "Histogram", "Box", "Violin", "Cumulative distribution", "Heatmap"]:
        assert return_chart(windows, view).data


def test_dashboard_normal_entry_and_analysis(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKET_LENS_DATA_DIR", str(tmp_path))
    registry = load_registry()
    cache = Cache(tmp_path)
    daily = pd.date_range("2000-01-01", "2020-12-31", freq="B")
    monthly = pd.date_range("2000-01-31", "2020-12-31", freq="ME")
    for key in ["nifty50", "nasdaq_composite", "usdinr"]:
        cache.import_prices(registry[key], pd.Series(range(100, 100 + len(daily)), index=daily))
    cache.import_prices(registry["gold"], pd.Series(range(100, 100 + len(monthly)), index=monthly))
    app = AppTest.from_file(
        str(Path(__file__).parents[1] / "src" / "market_lens" / "dashboard.py")
    ).run(timeout=30)
    assert not app.exception
    next(button for button in app.button if button.label == "Run analysis").click().run(timeout=30)
    assert not app.exception
    assert len(app.metric) == 3
    next(box for box in app.selectbox if box.label == "Chart view").set_value("Heatmap").run(
        timeout=30
    )
    assert not app.exception
    for label in ["Simulate investment", "Backtest portfolio"]:
        next(button for button in app.button if button.label == label).click().run(timeout=30)
        assert not app.exception


def test_dashboard_launcher_uses_local_headless_server(monkeypatch):
    from typer.testing import CliRunner

    from market_lens.cli import app

    commands = []
    monkeypatch.setattr("subprocess.call", lambda command, **kwargs: commands.append(command) or 0)
    result = CliRunner().invoke(app, ["dashboard", "--port", "8600"])
    assert result.exit_code == 0
    assert "--server.headless=true" in commands[0]
    assert "--server.address=127.0.0.1" in commands[0]
    assert "--server.port=8600" in commands[0]
    assert "--browser.serverAddress=127.0.0.1" in commands[0]
    assert "--browser.serverPort=8600" in commands[0]


def test_failed_analysis_clears_previous_results(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKET_LENS_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(
        str(Path(__file__).parents[1] / "src" / "market_lens" / "dashboard.py")
    ).run(timeout=30)
    # Simulate a previous successful run without depending on network or cached fixtures.
    app.session_state["result"] = object()
    next(box for box in app.text_input if box.label == "Holding periods").set_value("invalid")
    next(button for button in app.button if button.label == "Run analysis").click().run(timeout=30)
    assert not app.exception
    assert app.error
    assert not app.metric


def test_heatmap_excludes_assets_without_completed_windows(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKET_LENS_DATA_DIR", str(tmp_path))
    catalog = load_registry()
    cache = Cache(tmp_path)
    dates = pd.date_range("2000-01-01", "2015-12-31", freq="B")
    for key in ["nifty50", "nasdaq_composite", "usdinr"]:
        cache.import_prices(catalog[key], pd.Series(100.0, index=dates))
    months = pd.date_range("2015-01-31", periods=12, freq="ME")
    cache.import_prices(catalog["gold"], pd.Series(100.0, index=months))
    app = AppTest.from_file(
        str(Path(__file__).parents[1] / "src" / "market_lens" / "dashboard.py")
    ).run(timeout=30)
    next(box for box in app.checkbox if box.label == "Compare common investment dates").uncheck()
    next(button for button in app.button if button.label == "Run analysis").click().run(timeout=30)
    assert not app.exception
    next(box for box in app.selectbox if box.label == "Chart view").set_value("Heatmap").run(
        timeout=30
    )
    assert not app.exception
    assets = next(box for box in app.selectbox if box.label == "Heatmap asset")
    assert "gold" not in assets.options


def test_missing_sensex_downloads_and_runs_in_one_click(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKET_LENS_DATA_DIR", str(tmp_path))
    downloads = []

    def download(cache, asset, **_kwargs):
        downloads.append(asset.id)
        dates = pd.date_range("2000-01-01", "2020-12-31", freq="B")
        return cache.import_prices(asset, pd.Series(range(100, 100 + len(dates)), index=dates))

    monkeypatch.setattr(Cache, "sync", download)
    app = AppTest.from_file(
        str(Path(__file__).parents[1] / "src" / "market_lens" / "dashboard.py")
    ).run(timeout=30)
    next(box for box in app.multiselect if box.label == "Assets").set_value(["sensex"])
    next(button for button in app.button if button.label == "Run analysis").click().run(timeout=30)
    assert not app.exception
    assert not app.error
    next(
        button for button in app.button if button.label == "Download and run analysis"
    ).click().run(timeout=30)
    assert not app.exception
    assert not app.error
    assert downloads == ["sensex"]
    assert len(app.metric) == 3


def test_requested_stocks_have_price_and_adjusted_entries():
    catalog = load_registry()
    for key, symbol in {
        "sbin": "SBIN.NS",
        "microsoft": "MSFT",
        "apple": "AAPL",
        "amazon": "AMZN",
        "googl": "GOOGL",
    }.items():
        assert catalog[key].sources[0].symbol == symbol
        assert catalog[catalog[key].total_return_id].basis == "adjusted"
    assert "Google" in catalog["googl"].name


def test_dashboard_health_check_explains_how_to_restart(monkeypatch):
    from http.client import HTTPConnection

    from typer.testing import CliRunner

    from market_lens.cli import app

    def unreachable(connection, method, path):
        assert (connection.host, connection.port) == ("127.0.0.1", 8600)
        assert (method, path) == ("GET", "/_stcore/health")
        raise ConnectionRefusedError

    monkeypatch.setattr(HTTPConnection, "request", unreachable)
    result = CliRunner().invoke(app, ["dashboard", "--check", "--port", "8600"])
    assert result.exit_code == 1
    assert "market-lens dashboard --port 8600" in result.output


def test_offline_dashboard_uses_cached_data_and_blocks_download_controls(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKET_LENS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MARKET_LENS_OFFLINE", "1")

    def unexpected(*args, **kwargs):
        raise AssertionError("Offline analysis must not attempt a provider download")

    monkeypatch.setattr(Cache, "sync", unexpected)
    from market_lens.registry import load_registry

    cache = Cache(tmp_path)
    asset = load_registry()["nifty50"]
    dates = pd.date_range("2000-01-03", "2012-12-31", freq="B")
    cache.import_prices(asset, pd.Series(100.0, index=dates))
    app = AppTest.from_file(
        str(Path(__file__).parents[1] / "src" / "market_lens" / "dashboard.py")
    ).run(timeout=30)
    next(box for box in app.multiselect if box.label == "Assets").set_value(["nifty50"])
    next(button for button in app.button if button.label == "Run analysis").click().run(timeout=30)
    assert not app.exception and len(app.metric) == 3
    next(box for box in app.multiselect if box.label == "Assets").set_value(["sensex"])
    next(button for button in app.button if button.label == "Run analysis").click().run(timeout=30)
    assert "Missing local history" in app.warning[0].value
    assert {button.label for button in app.button}.isdisjoint(
        {"Download and run analysis", "Download or refresh"}
    )
    assert any(button.label == "Import prices" for button in app.button)
