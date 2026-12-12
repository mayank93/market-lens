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
