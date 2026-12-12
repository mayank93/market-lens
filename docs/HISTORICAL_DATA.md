# Historical data validation

Verified on December 12, 2026. Downloaded data remains in the ignored local cache.

## Resolved Nifty history

The initial adapter called legacy ASP.NET endpoints under `/Backpage.aspx/`.
They now redirect through a Sitefinity login route and return homepage HTML. The public
historical report has replacement endpoints under `/BackPage/`, which return JSON arrays.

The adapter now posts the index name and date range to the current endpoints. It validates
the response shape and request bounds, normalizes the observations and keeps provenance.
Older wrapped JSON responses remain readable. Unexpected HTML produces a clear error.

| Series | First cached date | Last cached date | Observations |
| --- | --- | --- | --- |
| Nifty 50 price | 1995-11-03 | 2026-12-11 | 7,738 |
| Nifty 50 total return | 1999-06-30 | 2026-12-11 | 6,829 |

The price series starts at 1,000 on its base date. All 4,719 overlapping dates were compared
with the previously downloaded Yahoo series. The largest absolute price difference was
0.000782 index points, consistent with floating-point storage differences.

The full price history and TRI history each successfully produced 5-, 10- and 20-year
rolling-return exports through the CLI. Their different starting dates remain explicit.
The earlier Yahoo cache was retained in local scratch storage during verification.

Official sources are the [NSE historical report](https://www.niftyindices.com/reports/historical-data)
and the [Nifty 50 white paper](https://www.niftyindices.com/docs/default-source/indices/nifty-50/nifty-50-whitepaper_2025.pdf).
The white paper records the November 1995 price base and TRI availability from June 1999.

## Provider selection

| Data | Current source | Verified coverage or access | Remaining limitation |
| --- | --- | --- | --- |
| Nifty indices and TRI | NSE Indices historical report | Working direct public downloads | Provider availability can vary |
| Nasdaq Composite | FRED NASDAQCOM | Cached from 1971-02-05 | Price index |
| Nasdaq 100 | FRED NASDAQ100 | Cached from 1986-01-02 | Price index |
| S&P 500 | Yahoo ^GSPC | Cached from 1928-01-06 | Price index, unofficial API |
| Gold | World Bank Pink Sheet | Cached monthly from January 1960 | Monthly averages |
| Silver and crude oil | World Bank Pink Sheet | Existing adapter and workbook columns | Individual series coverage varies |
| Individual stocks | Yahoo | Existing adapter, adjusted companions | Listing dates and provider adjustments vary |
| USD/INR | FRED DEXINUS | Cached from 1973-01-02 | Market-calendar and publication gaps |
| US CPI | FRED CPIAUCNS | Cached from January 1913 through November 2026 | Revised monthly observations |
| India CPI | FRED INDCPIALLMINMEI | Cached January 1957 through March 2025 | Series does not cover recent periods |

The [FRED catalogue](https://fred.stlouisfed.org/) and
[World Bank commodity page](https://www.worldbank.org/en/research/commodity-markets)
supply the configured macro, currency and commodity data. Coverage above describes the
actual local downloads, with silver, crude oil and arbitrary stocks identified separately.

## Current India CPI integration

[MoSPI eSankhyiki](https://esankhyiki.mospi.gov.in/macroindicators?product=cpi&tab=api)
now supplies explicit 2012- and 2024-base national Combined CPI assets. The adapter fetches all
pages from the public endpoint and validates the base, sector, aggregate and page counts.

Verified 2012-base Current coverage runs from January 2013 through December 2025, with
156 observations. The 2024-base series includes official back data from January 2013 through
October 2026, with 166 observations. The existing OECD series remains available. The analysis
configuration and dashboard let the user explicitly select an inflation asset. Different bases
remain separate and the source is included in exported provenance.

The [IMF CPI dataset](https://data.imf.org/Datasets/CPI) is another candidate for
national monthly indices. The [World Bank inflation database](https://www.worldbank.org/en/brief/2025/05/04/inflation-database)
offers downloadable monthly data with less frequent updates. These additional candidates are documented for future source comparison. Their contents have
not been integrated into the app.

A new CPI series must retain its source and base definition. Extending the existing long
series requires an overlapping period and an explicit linking method, with checks for
methodology changes. The app continues to bound real-return windows by verified CPI coverage.
