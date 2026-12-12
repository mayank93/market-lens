import pandas as pd
import pytest

from market_lens.charts import contribution_chart, correlation_chart, return_chart


def test_empirical_distribution_uses_all_computed_windows():
    windows = pd.DataFrame({"asset": ["a"] * 3, "horizon": ["5y"] * 3, "cagr": [0.1, 0.2, 0.2]})
    chart = return_chart(windows, "Cumulative distribution")
    assert list(chart.data[0].y) == pytest.approx([100 / 3, 100.0, 100.0])


def test_empty_charts_and_waterfall_accounting():
    assert not return_chart(pd.DataFrame(), "Heatmap").data
    assert not correlation_chart(pd.DataFrame()).data
    chart = contribution_chart(100, pd.Series({"equity": 20.0, "gold": -5.0}))
    assert list(chart.data[0].y) == [100, 20, -5, 0]
    assert list(chart.data[0].measure) == ["absolute", "relative", "relative", "total"]
