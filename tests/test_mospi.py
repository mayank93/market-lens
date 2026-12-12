import json

import pandas as pd
import pytest
import requests

from market_lens.providers import _mospi, parse_mospi
from market_lens.registry import load_registry


def row(month="January", base="2024"):
    return {
        "base_year" if base == "2024" else "baseyear": base,
        "year": 2026 if base == "2024" else 2025,
        "month": month,
        "state": "All India",
        "sector": "Combined",
        "index": "104.45",
        "division" if base == "2024" else "group": "CPI (General)" if base == "2024" else "General",
    }


def test_cpi_pagination_and_base_validation(tmp_path, monkeypatch):
    pages = []

    def get(_session, _url, params, **_kwargs):
        page = params["page"]
        pages.append(page)
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(
            {
                "statusCode": True,
                "data": [row("January" if page == 1 else "February")],
                "meta_data": {"page": page, "totalPages": 2, "totalRecords": 2},
            }
        ).encode()
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    asset = load_registry()["cpi_inr_2024"]
    result = _mospi(asset.sources[0], asset, None, tmp_path)
    assert pages == [1, 2]
    assert result.index.tolist() == [pd.Timestamp("2026-01-31"), pd.Timestamp("2026-02-28")]
    bad = row()
    bad["sector"] = "Urban"
    with pytest.raises(ValueError, match="different CPI"):
        parse_mospi([bad], "2024")


def test_cpi_rejects_missing_pages(tmp_path, monkeypatch):
    response = requests.Response()
    response.status_code = 200
    response._content = json.dumps(
        {
            "statusCode": True,
            "data": [row()],
            "meta_data": {"page": 1, "totalPages": 1, "totalRecords": 100},
        }
    ).encode()
    monkeypatch.setattr(requests.Session, "get", lambda *_args, **_kwargs: response)
    asset = load_registry()["cpi_inr_2024"]
    with pytest.raises(ValueError, match="record count"):
        _mospi(asset.sources[0], asset, None, tmp_path)


def test_selected_inflation_asset_is_used_and_exported(tmp_path):
    from market_lens.analytics import Analysis
    from market_lens.research import analyze
    from market_lens.storage import Cache

    catalog = load_registry()
    cache = Cache(tmp_path)
    days = pd.date_range("2013-01-01", "2026-01-01", freq="B")
    cache.import_prices(catalog["nifty50"], pd.Series(100.0, index=days))
    months = pd.date_range("2013-01-31", "2025-12-31", freq="ME")
    cache.import_prices(catalog["cpi_inr_2024"], pd.Series(100.0, index=months))
    result = analyze(
        Analysis(
            assets=("nifty50",),
            horizons=("5y",),
            real=True,
            inflation_asset="cpi_inr_2024",
        ),
        catalog,
        cache,
    )
    assert not result.windows.empty
    assert "cpi_inr_2024" in result.histories
