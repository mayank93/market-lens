from datetime import date
from io import BytesIO

import pandas as pd
import pytest
from typer.testing import CliRunner

from market_lens.cli import app
from market_lens.providers import import_history, normalize, parse_nse, parse_world_bank
from market_lens.registry import Asset, load_registry
from market_lens.storage import FETCH, Cache


def levels(dates, prices):
    return normalize(dates, prices, "daily")


def test_registry_links_price_and_total_return_without_conflating_them():
    assets = load_registry()
    assert assets["nifty50"].total_return_id == "nifty50_tri"
    assert assets["nifty50_tri"].basis == "total"
    assert assets["gold"].frequency == "monthly"


def test_custom_registry_merges_and_rejects_invalid_id(tmp_path):
    registry = tmp_path / "assets.yaml"
    registry.write_text(
        "assets: [{id: custom, name: Custom, currency: INR, frequency: daily, basis: price}]"
    )
    assert "nifty50" in load_registry(registry)
    assert load_registry(registry)["custom"].sources == ()
    registry.write_text(registry.read_text().replace("id: custom", "id: ../custom"))
    with pytest.raises(ValueError, match="identifier"):
        load_registry(registry)


def test_normalization_sorts_deduplicates_and_ignores_missing():
    result = levels(["2020-01-04", "2020-01-02", "2020-01-03", "2020-01-02"], [22, 20, ".", 20])
    assert list(result.index.day) == [2, 4]
    assert result.tolist() == [20, 22]


@pytest.mark.parametrize("prices", [[1, 2], [1, 0], [1, float("inf")]])
def test_normalization_rejects_conflicting_or_invalid_prices(prices):
    dates = ["2020-01-01"] * 2
    with pytest.raises(ValueError):
        levels(dates, prices)


def test_world_bank_month_labels_and_missing_values():
    workbook = BytesIO()
    pd.DataFrame(
        [["Monthly prices"], [None, "Gold"], [None, "USD"], ["2000M01", 280], ["2000M02", "…"]]
    ).to_excel(workbook, sheet_name="Monthly Prices", index=False, header=False)
    series = parse_world_bank(workbook.getvalue(), "Gold")
    assert series.index[0].date() == date(2000, 1, 31)
    assert series.tolist() == [280]


def test_nse_basis_and_dmy_parsing():
    table = pd.DataFrame({"HistoricalDate": ["02 Jan 2020"], "CLOSE": ["1,234.00"], "TRI": [1400]})
    assert parse_nse(table, "price", "daily").iloc[0] == 1234
    total = parse_nse(table, "total", "daily")
    assert total.iloc[0] == 1400
    assert total.index[0].date() == date(2020, 1, 2)


def test_cache_incremental_overlap_and_failed_refresh_preserve_records(tmp_path, monkeypatch):
    calls = []

    def fake_fred(_source, _asset, start, _cache):
        calls.append(start)
        if len(calls) == 1:
            return levels(["2020-01-01", "2020-01-20"], [100, 110])
        if len(calls) == 2:
            return levels(["2020-01-20", "2020-01-21"], [111, 115])
        raise ValueError("unavailable")

    monkeypatch.setitem(FETCH, "fred", fake_fred)
    monkeypatch.setitem(FETCH, "yahoo", fake_fred)
    asset = load_registry()["nasdaq_composite"]
    cache = Cache(tmp_path)
    original = cache.sync(asset)
    updated = cache.sync(asset)
    assert calls == [None, date(2020, 1, 6)]
    assert updated.source.reconciled_at == original.source.reconciled_at
    assert list(updated.prices) == [100, 111, 115]
    with pytest.raises(ValueError, match="unavailable"):
        cache.sync(asset)
    assert list(cache.read(asset).prices) == [100, 111, 115]


def test_sources_are_not_spliced(tmp_path, monkeypatch):
    def no_data(*_args):
        raise ValueError("unavailable")

    asset = load_registry()["nasdaq100"]
    cache = Cache(tmp_path)
    monkeypatch.setitem(FETCH, "fred", no_data)
    monkeypatch.setitem(FETCH, "yahoo", lambda *_: levels(["2020-01-01", "2020-01-02"], [120, 125]))
    assert cache.sync(asset).source.provider == "yahoo"
    seen = []

    def fred(_source, _asset, start, _cache):
        seen.append(start)
        return levels(["2019-01-01", "2020-01-01", "2020-01-02"], [100, 110, 115])

    monkeypatch.setitem(FETCH, "fred", fred)
    assert list(cache.sync(asset).prices) == [100, 110, 115]
    assert seen == [None]


def test_cli_import_uses_local_storage(tmp_path):
    runner = CliRunner()
    path = tmp_path / "input.csv"
    path.write_text("date,price\n2000-01-01,20\n2000-02-01,25\n")
    cache = tmp_path / "cache"
    result = runner.invoke(app, ["import", "gold", str(path), "--data-dir", str(cache)])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["catalog", "--data-dir", str(cache)])
    assert result.exit_code == 0
    assert "2000-01-31 to 2000-02-29" in result.output
    assert str(path) not in result.output


def test_import_requires_expected_schema():
    asset = Asset("custom", "Custom", "USD", "daily", "price")
    with pytest.raises(ValueError, match="Expected columns"):
        import_history(b"when,closing\n2000-01-01,20\n", "series.csv", asset, "date", "price")


def test_full_sync_cannot_truncate_existing_history(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    asset = load_registry()["nasdaq100"]
    original = levels(["1990-01-01", "2020-01-02"], [100, 200])
    cache.import_prices(asset, original)
    for provider in ("fred", "yahoo"):
        monkeypatch.setitem(
            FETCH, provider, lambda *_: levels(["2000-01-01", "2020-01-02"], [100, 200])
        )
    with pytest.raises(ValueError, match="shorten"):
        cache.sync(asset, full=True)
    pd.testing.assert_series_equal(cache.read(asset).prices, original, check_freq=False)


def test_imported_history_survives_routine_sync(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    asset = load_registry()["nasdaq100"]
    cache.import_prices(asset, levels(["1990-01-01"], [100]))
    with pytest.raises(ValueError, match="imported history is protected"):
        cache.sync(asset)


def test_invalid_import_cannot_replace_good_cache(tmp_path):
    cache = Cache(tmp_path)
    asset = load_registry()["nasdaq100"]
    original = levels(["1990-01-01"], [100])
    cache.import_prices(asset, original)
    with pytest.raises(ValueError, match="positive"):
        cache.import_prices(asset, pd.Series([-100], index=original.index))
    pd.testing.assert_series_equal(cache.read(asset).prices, original, check_freq=False)


def test_failed_atomic_replace_leaves_cache_unchanged(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    asset = load_registry()["nasdaq100"]
    original = levels(["1990-01-01"], [100])
    cache.import_prices(asset, original)

    def fail(*_args):
        raise OSError("simulated disk failure")

    monkeypatch.setattr("market_lens.storage.os.replace", fail)
    with pytest.raises(OSError, match="disk failure"):
        cache.import_prices(asset, levels(["1990-01-01"], [200]))
    pd.testing.assert_series_equal(cache.read(asset).prices, original, check_freq=False)
    assert not list(tmp_path.glob("*.tmp"))


def test_corrupt_cache_has_recovery_message_and_full_sync_repairs(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    asset = load_registry()["nasdaq100"]
    (tmp_path / "nasdaq100.parquet").write_bytes(b"broken parquet")
    with pytest.raises(ValueError, match="sync --full"):
        cache.read(asset)
    monkeypatch.setitem(FETCH, "fred", lambda *_: levels(["1990-01-01"], [100]))
    assert cache.sync(asset, full=True).prices.iloc[0] == 100


def test_import_date_interpretation_is_independent_of_price_column_name():
    asset = load_registry()["nifty50"]
    raw = b"Date,price,Close\n02/01/2000,100,100\n"
    a = import_history(raw, "input.csv", asset, "Date", "price")
    b = import_history(raw, "input.csv", asset, "Date", "Close")
    pd.testing.assert_series_equal(a, b)
    assert a.index[0].date() == date(2000, 1, 2)


def test_cli_invalid_yaml_is_a_clean_input_error(tmp_path):
    path = tmp_path / "broken.yaml"
    path.write_text("assets: [nifty50")
    result = CliRunner().invoke(app, ["analyze", "--config", str(path)])
    assert result.exit_code == 1
    assert "expected" in result.output


@pytest.mark.parametrize("envelope", ["array", "legacy"])
def test_nse_current_endpoint_and_response_contract(tmp_path, monkeypatch, envelope):
    import json

    import requests

    from market_lens.providers import _nse

    rows = [{"Date": "30 Jun 1999", "TotalReturnsIndex": "1256.38"}]
    payload = rows if envelope == "array" else {"d": json.dumps(rows)}
    response = requests.Response()
    response.status_code = 200
    response._content = json.dumps(payload).encode()
    captured = []

    def post(session, url, **kwargs):
        captured.append((url, kwargs))
        assert session.headers["X-Requested-With"] == "XMLHttpRequest"
        return response

    monkeypatch.setattr(requests.Session, "post", post)
    asset = load_registry()["nifty50_tri"]
    result = _nse(asset.sources[0], asset, None, tmp_path)
    assert result.index[0].date() == date(1999, 6, 30)
    assert result.iloc[0] == 1256.38
    assert captured[0][0].endswith("/BackPage/getTotalReturnIndexString")
    assert json.loads(captured[0][1]["json"]["cinfo"])["startDate"] == "30-Jun-1999"


@pytest.mark.parametrize("body", [b"<html>home page</html>", b'{"error":"unavailable"}', b"[1,2]"])
def test_nse_html_or_unexpected_payload_has_clear_error(body):
    import requests

    from market_lens.providers import decode_nse

    response = requests.Response()
    response._content = body
    with pytest.raises(ValueError, match="NSE"):
        decode_nse(response)


def test_full_sync_rejects_loss_of_interior_observations(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    asset = load_registry()["nasdaq100"]
    original = levels(["2000-01-03", "2000-01-04", "2000-01-05"], [100, 110, 120])
    cache.import_prices(asset, original)
    for provider in ("fred", "yahoo"):
        monkeypatch.setitem(
            FETCH, provider, lambda *_: levels(["2000-01-03", "2000-01-05"], [100, 120])
        )
    with pytest.raises(ValueError, match="remove 1 cached"):
        cache.sync(asset, full=True)
    pd.testing.assert_series_equal(cache.read(asset).prices, original, check_freq=False)


def test_yahoo_price_history_reconciles_splits_across_the_full_series(tmp_path, monkeypatch):
    calls = []

    def yahoo(_source, _asset, start, _cache):
        calls.append(start)
        return levels(["2000-01-03", "2000-01-04"], [100, 110] if len(calls) == 1 else [50, 55])

    monkeypatch.setitem(FETCH, "yahoo", yahoo)
    asset = load_registry()["googl"]
    cache = Cache(tmp_path)
    cache.sync(asset)
    assert cache.sync(asset).prices.tolist() == [50, 55]
    assert calls == [None, None]


def test_invalid_provenance_is_recoverable(tmp_path):
    import json

    import duckdb

    asset = load_registry()["nasdaq100"]
    cache = Cache(tmp_path)
    cache.import_prices(asset, levels(["2000-01-03"], [100]))
    path = tmp_path / "nasdaq100.parquet"
    with duckdb.connect(config={"threads": 1}) as connection:
        table = connection.execute("SELECT * FROM read_parquet(?)", [str(path)]).df()
        metadata = json.loads(table.provenance.iloc[0])
        metadata["reconciled_at"] = "broken-timestamp"
        table["provenance"] = json.dumps(metadata)
        connection.register("broken", table)
        connection.execute("COPY broken TO ? (FORMAT PARQUET)", [str(path)])
    with pytest.raises(ValueError, match="invalid local cache"):
        cache.read(asset)


def test_concurrent_refreshes_preserve_both_updates(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    asset = load_registry()["nasdaq100"]
    cache = Cache(tmp_path)
    counter = []
    ready = Barrier(2)

    def fetch(_source, _asset, _start, _cache):
        counter.append(len(counter))
        day = len(counter) + 2
        return levels([f"2000-01-{day:02d}"], [100 + day])

    monkeypatch.setitem(FETCH, "fred", fetch)
    cache.sync(asset)

    def refresh():
        ready.wait(timeout=5)
        return Cache(tmp_path).sync(asset)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(refresh) for _ in range(2)]
        for future in futures:
            future.result(timeout=10)
    assert cache.read(asset).prices.index.day.tolist() == [3, 4, 5]


def test_monthly_cache_rejects_daily_dates(tmp_path):
    asset = load_registry()["gold"]
    with pytest.raises(ValueError, match="month-end"):
        Cache(tmp_path).import_prices(asset, levels(["2000-01-03"], [100]))


def test_invalid_xlsx_archive_is_a_clean_input_error():
    from zipfile import ZipFile

    workbook = BytesIO()
    with ZipFile(workbook, "w") as archive:
        archive.writestr("unrelated.txt", "invalid workbook")
        archive.writestr("xl/workbook.xml", "<workbook/>")
    with pytest.raises(ValueError, match="Unable to read"):
        import_history(workbook.getvalue(), "broken.xlsx", load_registry()["gold"], "date", "price")


def test_catalog_reports_corrupt_cache_with_nonzero_exit(tmp_path):
    (tmp_path / "nasdaq100.parquet").write_bytes(b"invalid parquet")
    result = CliRunner().invoke(app, ["catalog", "--data-dir", str(tmp_path)])
    assert result.exit_code == 1
    assert "invalid local cache" in result.output
    assert "nifty50" in result.output


def test_successful_fallback_records_attempts(tmp_path, monkeypatch):
    def unavailable(*_args):
        raise TimeoutError("temporary")

    monkeypatch.setitem(FETCH, "fred", unavailable)
    monkeypatch.setitem(FETCH, "yahoo", lambda *_: levels(["2000-01-03"], [100]))
    asset = load_registry()["nasdaq100"]
    cache = Cache(tmp_path)
    result = cache.sync(asset)
    assert result.source.attempts == ("fred failed (TimeoutError)", "yahoo succeeded")
    assert list(cache.read(asset).source.attempts) == list(result.source.attempts)


def test_offline_cache_rejects_refresh_before_touching_disk(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Provider called in offline mode")

    monkeypatch.setitem(FETCH, "yahoo", unexpected)
    path = tmp_path / "uncreated"
    with pytest.raises(ValueError, match="Offline mode blocks downloads"):
        Cache(path, offline=True).sync(load_registry()["sensex"], full=True)
    assert not path.exists()
