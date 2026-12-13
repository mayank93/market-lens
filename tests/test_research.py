from dataclasses import replace

import pandas as pd
import pytest

from market_lens.analytics import Analysis
from market_lens.registry import load_registry
from market_lens.research import analyze, insights
from market_lens.storage import Cache


def test_common_calendar_and_reproducible_settings(tmp_path):
    registry = load_registry()
    cache = Cache(tmp_path)
    dates = pd.date_range("2000-01-01", "2015-12-31", freq="B")
    cache.import_prices(registry["nifty50"], pd.Series(range(100, 100 + len(dates)), index=dates))
    months = pd.date_range("2001-01-31", "2014-12-31", freq="ME")
    cache.import_prices(registry["gold"], pd.Series(range(100, 100 + len(months)), index=months))
    settings = Analysis(assets=("nifty50", "gold"), horizons=("5y",), currency="native")
    result = analyze(settings, registry, cache)
    assert not result.windows.empty
    assert result.windows.groupby("anchor").asset.nunique().eq(2).all()
    assert len(insights(result.windows)) == 2
    with pytest.raises(ValueError, match="total-return"):
        analyze(replace(settings, total_return=True, assets=("gold",)), registry, cache)
    with pytest.raises(ValueError, match="usdinr"):
        analyze(replace(settings, currency="INR"), registry, cache)


def test_cli_exports_replayable_settings_and_macro_provenance(tmp_path):
    import json

    from typer.testing import CliRunner

    from market_lens.cli import app

    catalog = load_registry()
    data_dir = tmp_path / "data"
    cache = Cache(data_dir)
    dates = pd.date_range("2000-01-01", "2015-12-31", freq="B")
    for key in ["nasdaq100", "usdinr"]:
        cache.import_prices(catalog[key], pd.Series(range(100, 100 + len(dates)), index=dates))
    output = tmp_path / "exports"
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "analyze",
            "--assets",
            "nasdaq100",
            "--windows",
            "5y",
            "--data-dir",
            str(data_dir),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 0, result.output
    provenance = json.loads((output / "provenance.json").read_text())
    assert set(provenance) == {"nasdaq100", "usdinr"}
    initial = pd.read_csv(output / "windows.csv")
    repeated = tmp_path / "repeated"
    replay = runner.invoke(
        app,
        [
            "analyze",
            "--config",
            str(output / "analysis.yaml"),
            "--data-dir",
            str(data_dir),
            "--output",
            str(repeated),
        ],
    )
    assert replay.exit_code == 0, replay.output
    pd.testing.assert_frame_equal(initial, pd.read_csv(repeated / "windows.csv"))


def test_no_overlapping_fx_coverage_gives_actionable_error(tmp_path):
    catalog = load_registry()
    cache = Cache(tmp_path)
    dates = pd.date_range("2000-01-01", periods=10, freq="B")
    cache.import_prices(catalog["nasdaq100"], pd.Series(100.0, index=dates))
    cache.import_prices(
        catalog["usdinr"], pd.Series(50.0, index=pd.date_range("2010-01-01", periods=10, freq="B"))
    )
    with pytest.raises(ValueError, match="no usable FX"):
        analyze(Analysis(assets=("nasdaq100",)), catalog, cache)


def test_price_charts_use_the_selected_comparison_range(tmp_path):
    catalog = load_registry()
    cache = Cache(tmp_path)
    dates = pd.date_range("2000-01-01", "2005-12-31", freq="B")
    cache.import_prices(catalog["nifty50"], pd.Series(range(100, 100 + len(dates)), index=dates))
    result = analyze(
        Analysis(
            assets=("nifty50",),
            horizons=("1y",),
            start="2002-01-01",
            end="2004-12-31",
        ),
        catalog,
        cache,
    )
    assert not result.windows.empty
    visible = result.prices["nifty50"]
    assert visible.index.min() >= pd.Timestamp("2002-01-01")
    assert visible.index.max() <= pd.Timestamp("2004-12-31")


def test_empty_analysis_exports_parseable_csv_headers(tmp_path):
    from typer.testing import CliRunner

    from market_lens.cli import app

    data_dir = tmp_path / "data"
    asset = load_registry()["nifty50"]
    Cache(data_dir).import_prices(
        asset, pd.Series([100.0, 110.0], index=pd.date_range("2000-01-01", periods=2))
    )
    output = tmp_path / "exports"
    result = CliRunner().invoke(
        app,
        [
            "analyze",
            "--assets",
            "nifty50",
            "--windows",
            "10y",
            "--data-dir",
            str(data_dir),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 0, result.output
    summary = pd.read_csv(output / "statistics.csv")
    assert summary.empty
    assert {"asset", "horizon", "windows", "median"}.issubset(summary.columns)
    assert pd.read_csv(output / "windows.csv").empty


def test_missing_history_includes_selected_assets_and_reference_dependencies(tmp_path):
    from market_lens.research import missing_history

    catalog = load_registry()
    settings = Analysis(
        assets=("sensex", "microsoft"),
        real=True,
        inflation_asset="cpi_inr_2024",
        total_return=False,
    )
    missing = missing_history(settings, catalog, Cache(tmp_path))
    assert {asset.id for asset in missing} == {"sensex", "microsoft", "usdinr", "cpi_inr_2024"}
    adjusted = missing_history(
        Analysis(assets=("sbin", "apple"), total_return=True), catalog, Cache(tmp_path)
    )
    assert {asset.id for asset in adjusted} == {"sbin_adjusted", "apple_adjusted", "usdinr"}


def test_cli_creates_self_contained_report_from_cache(tmp_path, monkeypatch):
    from html.parser import HTMLParser

    from typer.testing import CliRunner

    from market_lens.cli import app

    class EmbeddedScripts(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag == "script":
                assert "src" not in dict(attrs)

    def unexpected(*args, **kwargs):
        raise AssertionError("The report must use cached data")

    monkeypatch.setattr(Cache, "sync", unexpected)
    dates = pd.date_range("2000-01-03", "2012-12-31", freq="B")
    data_dir = tmp_path / "data"
    Cache(data_dir).import_prices(
        load_registry()["nifty50"], pd.Series(range(100, 100 + len(dates)), index=dates)
    )
    output = tmp_path / "export"
    result = CliRunner().invoke(
        app,
        [
            "analyze",
            "--assets",
            "nifty50",
            "--windows",
            "5y",
            "--data-dir",
            str(data_dir),
            "--output",
            str(output),
            "--html",
        ],
    )
    assert result.exit_code == 0, result.output
    html = (output / "report.html").read_text()
    assert "Plotly.newPlot(" in html
    assert "default-src 'none'" in html
    assert "Historical statistics" in html
    assert "nifty50" in html
    EmbeddedScripts().feed(html)
