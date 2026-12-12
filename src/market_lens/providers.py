import json
import re
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zipfile import BadZipFile

import numpy as np
import pandas as pd
import requests

from .http import http_session
from .registry import Asset, Source

NIFTY_ORIGIN = "https://www.niftyindices.com"
NIFTY_REPORT = f"{NIFTY_ORIGIN}/reports/historical-data"
BANK_REPORT = "https://www.worldbank.org/en/research/commodity-markets"
BANK_WORKBOOK = re.compile(r'href=["\']([^"\']*CMO-Historical-Data-Monthly\.xlsx)["\']', re.I)
MISSING = {"", ".", "..", "...", "…", "na", "n/a", "nan", "null", "—", "-"}


def normalize(dates, values, frequency: str, *, date_format: str | None = None) -> pd.Series:
    if frequency not in {"daily", "monthly"}:
        raise ValueError("Unsupported observation frequency")
    dates = pd.Series(dates).reset_index(drop=True)
    values = pd.Series(values).reset_index(drop=True)
    if len(dates) != len(values):
        raise ValueError("Date and price columns have different lengths")
    text = values.astype("string").str.strip()
    missing = text.isna() | text.str.lower().isin(MISSING)
    levels = pd.to_numeric(text[~missing].str.replace(",", "", regex=False), errors="raise")
    original_dates = dates[~missing].map(
        lambda value: value.strip() if isinstance(value, str) else value
    )
    index = pd.DatetimeIndex(pd.to_datetime(original_dates, format=date_format, errors="raise"))
    index = index.tz_localize(None).normalize()
    if frequency == "monthly":
        index = index.to_period("M").to_timestamp(how="end").normalize()
    clean = pd.Series(levels.to_numpy(dtype=float), index=index, name="price").sort_index()
    if clean.empty or index.hasnans or not np.isfinite(clean).all() or clean.le(0).any():
        raise ValueError("Expected dated, finite, positive observations")
    if not clean.index.is_unique:
        count_per_date = clean.groupby(level=0).nunique()
        if count_per_date.gt(1).any():
            raise ValueError("Conflicting observations for the same date")
        clean = clean[~clean.index.duplicated()]
    clean.index.name = "date"
    return clean


def location(source: Source) -> str:
    if source.provider == "fred":
        return f"https://fred.stlouisfed.org/series/{source.symbol}"
    if source.provider == "yahoo":
        return "https://finance.yahoo.com/"
    if source.provider == "nse":
        return NIFTY_REPORT
    if source.provider == "mospi":
        return "https://esankhyiki.mospi.gov.in/macroindicators?product=cpi&tab=api"
    return BANK_REPORT


def _fred(source: Source, asset: Asset, start: date | None, _cache: Path) -> pd.Series:
    params = {"id": source.symbol}
    if start:
        params["cosd"] = start.isoformat()
    with http_session() as session:
        response = session.get(
            "https://fred.stlouisfed.org/graph/fredgraph.csv", params=params, timeout=(10, 35)
        )
    response.raise_for_status()
    table = pd.read_csv(StringIO(response.text))
    dates = table.get("observation_date", table.get("DATE"))
    if dates is None or source.symbol not in table:
        raise ValueError("Unexpected FRED CSV columns")
    if start and table[source.symbol].astype("string").str.strip().str.lower().isin(MISSING).all():
        return pd.Series(dtype=float, name="price")
    return normalize(dates, table[source.symbol], asset.frequency)


def _yahoo(source: Source, asset: Asset, start: date | None, cache: Path) -> pd.Series:
    import yfinance as yf

    yf.set_tz_cache_location(str(cache / "yahoo"))
    options = {"start": start.isoformat()} if start else {"period": "max"}
    ticker = yf.Ticker(source.symbol)
    table = ticker.history(
        auto_adjust=False, actions=False, timeout=25, raise_errors=True, **options
    )
    price_column = "Adj Close" if asset.basis in {"adjusted", "total"} else "Close"
    return normalize(table.index, table[price_column], asset.frequency)


def _world_bank(source: Source, asset: Asset, _start: date | None, _cache: Path) -> pd.Series:
    with http_session() as session:
        page = session.get(BANK_REPORT, timeout=(10, 25))
        page.raise_for_status()
        match = BANK_WORKBOOK.search(page.text)
        if not match:
            raise ValueError("Monthly workbook link missing on the World Bank page")
        url = urljoin(BANK_REPORT, match[1])
        if urlsplit(url).hostname != "thedocs.worldbank.org":
            raise ValueError("Unexpected World Bank workbook host")
        response = session.get(url, timeout=(10, 45))
        response.raise_for_status()
    return parse_world_bank(response.content, source.symbol, asset.frequency)


def parse_world_bank(content: bytes, symbol: str, frequency: str = "monthly") -> pd.Series:
    table = pd.read_excel(BytesIO(content), sheet_name="Monthly Prices", header=None)
    header_rows = table.eq(symbol).any(axis=1)
    if not header_rows.any():
        raise ValueError(f"Missing commodity column {symbol}")
    header = int(header_rows[header_rows].index[0])
    col = table.columns[table.loc[header].eq(symbol)][0]
    rows = table.iloc[header + 1 :]
    matches = rows.iloc[:, 0].astype("string").str.fullmatch(r"\d{4}M\d{2}", na=False)
    dates = rows.loc[matches].iloc[:, 0]
    return normalize(dates, rows.loc[matches, col], frequency, date_format="%YM%m")


def _nse(source: Source, asset: Asset, start: date | None, _cache: Path) -> pd.Series:
    endpoint = (
        "getTotalReturnIndexString" if asset.basis == "total" else "getHistoricaldatatabletoString"
    )
    start = start or date.fromisoformat(source.start or "1995-01-01")
    args = {
        "name": source.symbol,
        "indexName": source.symbol,
        "startDate": start.strftime("%d-%b-%Y"),
        "endDate": date.today().strftime("%d-%b-%Y"),
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; MarketLens/0.1)",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": NIFTY_REPORT,
        "Origin": NIFTY_ORIGIN,
    }
    with http_session() as session:
        session.headers.update(headers)
        response = session.post(
            f"{NIFTY_ORIGIN}/BackPage/{endpoint}",
            json={"cinfo": json.dumps(args)},
            timeout=(10, 45),
        )
        response.raise_for_status()
        rows = decode_nse(response)
    if not rows:
        raise ValueError("NSE Indices returned no observations for the requested dates")
    prices = parse_nse(pd.DataFrame(rows), asset.basis, asset.frequency)
    if prices.index[0].date() < start or prices.index[-1].date() > date.today():
        raise ValueError("NSE returned observations outside the requested date range")
    return prices


def decode_nse(response: requests.Response) -> list[dict]:
    """Support the current array response and older downloaded response envelopes."""
    try:
        data = response.json()
        if isinstance(data, dict):
            data = data["d"]
        if isinstance(data, str):
            data = json.loads(data)
    except (ValueError, KeyError) as error:
        raise ValueError(
            "NSE historical endpoint returned an unexpected response. "
            "It may have redirected to an HTML page."
        ) from error
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError("Unexpected NSE historical response schema")
    return data


def parse_nse(table: pd.DataFrame, basis: str, frequency: str) -> pd.Series:
    names = {re.sub(r"[^a-z]", "", str(column).lower()): column for column in table}
    date_columns = ("historicaldate", "datetime", "date")
    price_columns = (
        ("totalreturnsindex", "totalreturnindex", "trivalue", "tri")
        if basis == "total"
        else ("close", "closingindexvalue")
    )
    date_column = next((names[col] for col in date_columns if col in names), None)
    price_column = next((names[col] for col in price_columns if col in names), None)
    if date_column is None or price_column is None:
        raise ValueError("Unexpected NSE Indices columns")
    dates = pd.to_datetime(table[date_column], format="mixed", dayfirst=True)
    return normalize(dates, table[price_column], frequency)


def import_history(
    content: bytes, filename: str, asset: Asset, date_column: str, price_column: str
) -> pd.Series:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        table = pd.read_csv(BytesIO(content))
    elif suffix == ".xlsx":
        try:
            table = pd.read_excel(BytesIO(content))
        except (BadZipFile, KeyError, ValueError) as error:
            raise ValueError("Unable to read the uploaded XLSX workbook") from error
    else:
        raise ValueError("Use a CSV or XLSX file")
    if not {date_column, price_column}.issubset(table.columns):
        raise ValueError(f"Expected columns {date_column!r} and {price_column!r}")
    dates = pd.to_datetime(table[date_column], format="mixed", dayfirst=True)
    return normalize(dates, table[price_column], asset.frequency)


FETCH = {"fred": _fred, "yahoo": _yahoo, "world_bank": _world_bank, "nse": _nse}


def _mospi(source: Source, asset: Asset, _start: date | None, _cache: Path) -> pd.Series:
    if (
        source.symbol not in {"2012", "2024"}
        or asset.basis != "cpi"
        or asset.frequency != "monthly"
    ):
        raise ValueError("MoSPI supports monthly CPI with explicit 2012 or 2024 base")
    params = {
        "base_year": source.symbol,
        "state_code": "1" if source.symbol == "2024" else "99",
        "sector_code": "3",
        "limit": 100,
    }
    if source.symbol == "2024":
        params["division_code"] = "0"
    else:
        params.update(level="Group", series="Current", group_code="0", subgroup_code="0.99")
    rows = []
    total_pages = 1
    with http_session() as session:
        page = 1
        while page <= total_pages:
            response = session.get(
                "https://api.mospi.gov.in/api/cpi/getCPIData",
                params={**params, "page": page},
                timeout=(10, 35),
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("statusCode") is not True:
                raise ValueError("MoSPI CPI request did not succeed")
            batch = payload.get("data")
            meta = payload.get("meta_data", {})
            pages = meta.get("totalPages")
            if (
                not isinstance(batch, list)
                or not batch
                or type(pages) is not int
                or not 1 <= pages <= 100
                or meta.get("page") != page
                or (page > 1 and pages != total_pages)
            ):
                raise ValueError("Unexpected or incomplete MoSPI pagination")
            total_pages = pages
            rows.extend(batch)
            page += 1
        if meta.get("totalRecords") != len(rows):
            raise ValueError("MoSPI CPI record count does not match downloaded pages")
    return parse_mospi(rows, source.symbol)


def parse_mospi(rows: list[dict], base: str) -> pd.Series:
    table = pd.DataFrame(rows)
    required = {"year", "month", "state", "sector", "index"}
    base_key = "base_year" if base == "2024" else "baseyear"
    headline_key = "division" if base == "2024" else "group"
    if not (required | {base_key, headline_key}).issubset(table.columns):
        raise ValueError("Unexpected MoSPI CPI columns")
    expected = "CPI (General)" if base == "2024" else "General"
    if (
        not table[base_key].astype(str).eq(base).all()
        or not table.state.eq("All India").all()
        or not table.sector.eq("Combined").all()
        or not table[headline_key].eq(expected).all()
        or table["index"].isna().any()
    ):
        raise ValueError("MoSPI returned a different CPI base, sector or aggregate")
    dates = pd.to_datetime(table.year.astype(str) + "-" + table.month, format="%Y-%B")
    return normalize(dates, table["index"], "monthly")


FETCH["mospi"] = _mospi
