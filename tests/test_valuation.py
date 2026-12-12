import pandas as pd
import pytest

from market_lens.valuation import condition


def test_releases_never_look_ahead_and_old_revisions_do_not_override():
    windows = pd.DataFrame(
        {
            "start": pd.to_datetime(["2020-01-02", "2020-02-10", "2020-03-10"]),
            "cagr": [0.1, 0.2, 0.3],
        }
    )
    releases = pd.DataFrame(
        {
            "date": ["2019-12-01", "2020-01-01", "2019-12-01", "2020-03-01"],
            "available_date": ["2020-01-05", "2020-02-05", "2020-03-05", "2020-03-15"],
            "value": [10.0, 20.0, 12.0, 30.0],
        }
    )
    matched, summary = condition(windows, releases)
    assert matched.indicator.tolist() == [20.0, 20.0]
    assert matched.available_date.le(matched.start).all()
    assert summary.windows.sum() == 2


def test_invalid_availability_dates_are_rejected():
    windows = pd.DataFrame({"start": pd.to_datetime(["2020-01-01"]), "cagr": [0.1]})
    indicators = pd.DataFrame(
        {
            "date": ["2020-02-01"],
            "available_date": ["2020-01-01"],
            "value": [10.0],
        }
    )
    with pytest.raises(ValueError, match="on or after"):
        condition(windows, indicators)
