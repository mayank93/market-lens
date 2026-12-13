# Market Lens

A local historical market research tool for Indian and US markets, stocks and commodities.
Compare every completed investment window, vary holding periods and entry or exit averaging,
and inspect the records behind each statistic.

## Run

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands
from the repository directory.

```bash
uv sync --locked
uv run market-lens sync
uv run market-lens dashboard
```

Open http://127.0.0.1:8501. The initial sync downloads Nifty 50, Nasdaq Composite,
Nasdaq 100, S&P 500, gold and USD/INR. Download CPI from the Data library for inflation
adjustment. Downloads are cached under `data/`. Research works offline after download.

Streamlit runs on your computer. The browser connects to it at `127.0.0.1` and the
terminal running the dashboard needs to stay open. A stale tab can show a connection
warning after the dashboard process exits or the computer restarts. Check or restart it
from the repository directory using the already installed environment.

```bash
uv run --offline --no-sync market-lens dashboard --check
uv run --offline --no-sync market-lens dashboard
```

Use the same `--port` on both commands when choosing another port. Open the URL printed
in the terminal.

### Offline use

Once the environment is installed, use the offline dashboard to analyze cached prices
and import local CSV or XLSX files. It blocks downloads and refreshes for that session.

```bash
uv run --offline --no-sync market-lens dashboard --offline
```

| Operation | Internet use |
| --- | --- |
| Install or update the Python environment | Package and Python downloads unless already cached by uv |
| Download or refresh market history | Yahoo Finance through yfinance, NSE Indices, FRED, World Bank or MoSPI, depending on the selected series |
| Browse the dashboard, run cached analysis, import files or export results | Local Streamlit process, local Plotly assets and local files |
| Run analysis, simulations or the MCP server from the installed CLI | Local Python process and local cache |
| Push changes or run hosted CI | GitHub and the hosted runner's package downloads |

First-time data needs a provider download or a local import. Keep the `data/` directory
to reuse price, FX and CPI history offline. The dashboard's own provider switch is
`--offline`, while uv's `--offline --no-sync` avoids package resolution or installation.


## Research features

- Arbitrary calendar horizons such as 6m, 5y, 10y and 20y.
- Independent entry and exit prices using closing prices or trailing mean, median or geometric averages.
- Calendar rolling steps independent of horizon and averaging period.
- Native, INR and USD returns, optional inflation adjustment, and explicit total-return companions.
- Common investment dates or full available history for each asset.
- Line, bar, histogram, box and holding-period heatmap views.
- Statistics, deterministic historical insights, underlying window inspection and CSV export.
- Normalized prices, logarithmic price scale, drawdowns, recovery episodes and two regime methods.
- Plotly zoom, pan, PNG download and standalone interactive HTML export.
- YAML settings and provenance export, local CSV/XLSX import and configurable asset registry.

## CLI

```bash
uv run market-lens catalog
uv run market-lens sync --assets nasdaq_composite,gold,usdinr
uv run market-lens sync --all
uv run market-lens sync --incremental
uv run market-lens sync --full
uv run market-lens analyze --assets nifty50,nasdaq_composite,gold --windows 5y,10y
uv run market-lens analyze --assets sp500 --currency USD --method close
uv run market-lens analyze --config exports/analysis.yaml --output exports/repeated
uv run market-lens sync --assets cpi_inr,cpi_usd
uv run market-lens analyze --real
```

Use `--data-dir` or `MARKET_LENS_DATA_DIR` to choose cache storage. Generated exports
include the investment windows, statistics, analysis settings and provider metadata.
Retain the input cache with these exports to reproduce a historical data snapshot after
provider revisions.

Add `--html` to create an interactive report from cached data.

```bash
uv run --offline --no-sync market-lens analyze --html
```

Open `exports/report.html` directly from disk. It includes rolling-return charts,
statistics and data coverage. The report embeds Plotly and can be viewed with the dashboard
stopped. To change the analysis settings, run the command again.

## Data sources and observed coverage

The following downloads were verified on December 12, 2026. Actual availability is displayed
in the Data library and can change when providers revise their histories.

| Asset | Successful provider | Observed first date |
| --- | --- | --- |
| Nifty 50 | NSE Indices | 1995-11-03 |
| Nifty 50 TRI | NSE Indices | 1999-06-30 |
| Nasdaq Composite | FRED NASDAQCOM | 1971-02-05 |
| Nasdaq 100 | FRED NASDAQ100 | 1986-01-02 |
| S&P 500 | Yahoo | 1928-01-06 |
| Gold | World Bank Pink Sheet | 1960-01-31 |
| USD/INR | FRED DEXINUS | 1973-01-02 |
| India CPI | FRED INDCPIALLMINMEI | 1957-01-31 |
| US CPI | FRED CPIAUCNS | 1913-01-31 |

The [NSE Indices historical reports](https://www.niftyindices.com/reports/historical-data)
publish price and total-return data. The NSE adapter uses the current
public `/BackPage/` endpoints. Official price and TRI downloads are working. CSV exports
remain available for offline imports. Select the exact date and price column names during import.

```bash
uv run market-lens import nifty50 /path/to/nifty.csv --date-column Date --price-column Close
uv run market-lens import nifty50_tri /path/to/tri.csv --date-column Date --price-column "Total Returns Index"
```

Import replaces the selected asset's local cache. Import files stay local.
The configured India CPI series ends in March 2025. Real-return windows end within the
available CPI coverage. Historical data uses provider revisions and CPI month-end labels.

[Yahoo downloads](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html)
supply maximum available history. [FRED](https://fred.stlouisfed.org/) supplies public CSV
downloads without an API key. [World Bank commodity data](https://www.worldbank.org/en/research/commodity-markets)
supplies monthly gold, silver and crude oil. Yahoo access through yfinance is unofficial.
Review each source's usage terms before redistributing downloaded data.

## Add an asset

Create `assets.local.yaml`, which Git ignores. The custom file extends the packaged registry.

```yaml
assets:
  - id: microsoft
    name: Microsoft
    currency: USD
    frequency: daily
    basis: adjusted
    sources:
      - provider: yahoo
        symbol: MSFT
```

```bash
uv run market-lens sync --registry assets.local.yaml --assets microsoft
uv run market-lens dashboard --registry assets.local.yaml
```

Supported providers are `yahoo`, `fred`, `world_bank` and `nse`.
For imported assets, use an empty `sources` list. Supported frequencies are daily and monthly.
Monthly series require monthly or longer averaging and rolling steps. A companion asset
with `basis: total` or `basis: adjusted` can be referenced by `total_return_id`.

## Calculation policies

CAGR uses actual elapsed days divided by 365.2425. Calendar anchors resolve backward
with at most seven days of staleness for daily series and 35 days for monthly series.
Monthly and yearly steps use month-end anchors. Month/year horizons starting at month-end
also end at month-end, including February in leap years. Daily and weekly steps advance calendar
days and can resolve multiple anchors to the same trading day.

Averages use observations strictly after the trailing lower bound through the anchor.
For monthly data, averaging boundaries are month-ends, so a one-month average uses one
monthly observation. Price charts use the selected date range and common-period bounds.
Incomplete averages and investment windows are excluded. Large observation gaps exclude
affected windows. FX uses previous observations within seven days. Inflation adjustment
uses revised monthly CPI as an ex-post purchasing-power measure, with coverage bounded
by the last available CPI month. Corporate-action conventions remain provider-specific.

Overlapping windows are statistically dependent. Smoothed price returns are distinct
from cash-flow investment simulations. Regime methods describe historical threshold
crossings or 50/200-calendar-day moving averages. Stock histories carry survivorship bias.
Costs and taxes are excluded. The Methodology tab explains the same policies in the app.

## Development and verification

```bash
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
```

Tests cover provider parsing, validation, atomic cache behavior, failed refresh preservation,
provider changes, calendar CAGR, averaging, missing data, FX, inflation, common-date comparison,
drawdowns, settings round trips, chart views and a Streamlit analysis through the normal UI.

The [GitHub Actions workflow](.github/workflows/checks.yml) runs on pushes and pull requests.
It installs locked dependencies and checks lint, formatting and tests on Python 3.11 and 3.12.
It also supports manual runs from the repository Actions tab. The workflow has read-only
repository permissions and uses pinned action revisions.

## Security

Runtime data, exports, environment files, local asset registries, key files and Streamlit
secrets are ignored by Git. The application uses public data access and requires no API key.
All milestone commits are scanned with Gitleaks before publication. Commit authors use
the GitHub noreply email address.

## Roadmap

See [PLAN.md](PLAN.md) and [ARCHITECTURE.md](ARCHITECTURE.md). The tracked issues record implemented milestones, including hosted CI checks.
Advanced statistical cycle models remain optional research extensions.

Refreshes preserve existing date coverage, including during full reconciliation. Routine sync
protects imported history and reports how to request a full replacement. Corrupt caches produce
a recovery message and can be rebuilt using a full sync. Imports and downloads validate positive,
finite, uniquely dated prices before an atomic cache replacement.

Full refreshes also guard against losing dates inside an existing cached series. Yahoo histories
are reconciled in full because historical Close values can change after a stock split.
Cache validation checks price types, date normalization and refresh metadata. Regression tests
exercise concurrent refreshes, damaged XLSX uploads, failed dashboard runs and empty exports.

## Current India CPI series

Download the explicit MoSPI base-year series and select one for real returns.

```bash
uv run market-lens sync --assets cpi_inr_2012,cpi_inr_2024
uv run market-lens analyze --assets nifty50 --real --inflation-asset cpi_inr_2024
```

The dashboard offers the same Inflation series selector. Verified 2024-base coverage runs
from January 2013 through October 2026, including MoSPI's back series. The existing OECD
history remains available as the currency default. The 2012-base asset selects MoSPI's
Current series to avoid overlapping Current and Back records. Series with different bases
are retained separately. Automatic linking across bases requires a separately validated
methodology and is excluded from these downloads.

Public HTTP data providers retry transient connection/read failures and HTTP 429, 502, 503
and 504 responses at most twice. Backoff is bounded. Permanent HTTP errors fail immediately.
Successful downloads record source attempts, including any fallback, in the cache provenance.
The CLI and Data library display those attempts. Yahoo uses yfinance's transport.

The Rotation tab compares completed month-end observations in a shared currency. It shows
correlation matrices, rolling correlations, relative-price ratios and trailing-return leadership,
with CSV downloads. Native-currency comparisons across INR and USD require a common currency
selection. Missing monthly observations remain gaps.

The Simulation tab supports lump-sum investments and monthly contributions using the selected
nominal price history. The initial investment and first monthly contribution execute together.
Purchases use the next observed date within the frequency tolerance. Final value uses the last
observed date on or before the end. Large gaps are rejected. Monthly averages approximate
execution prices. XIRR uses actual/365 cash-flow timing.

```bash
uv run market-lens simulate nifty50 2000-01-03 2026-12-11 --initial 100000 --monthly 10000
```

The Portfolio tab supports validated asset weights, buy-and-hold and rebalancing every 1, 3
or 12 months from the initial investment month. Calculations use completed month-end prices
in a common currency. Exports include NAV, month-end drawdowns, turnover, allocations and
asset gain contributions. Missing months are rejected. Trading costs and taxes are excluded.

The Valuation tab imports CSV observations with date, available_date and value columns.
It matches the latest eligible release to each investment start, ignores late revisions of
older periods when a newer period is already available, and exports matched records and
quartile statistics. The scatter chart includes release dates and observation ages.

Return charts include violin and empirical cumulative distribution views. The Rotation tab
includes a correlation matrix, and Portfolio includes an asset-contribution waterfall.
These views use the already computed research records.

When a selected analysis needs uncached history, the sidebar offers Download and run analysis.
It fetches selected assets plus missing USD/INR, CPI or adjusted-price companions, then calculates
the pending analysis. Provider failures keep the action available for retry.

The registry includes State Bank of India (sbin, SBIN.NS), Microsoft (microsoft, MSFT),
Alphabet/Google Class A (googl, GOOGL), Apple (apple, AAPL) and Amazon (amazon, AMZN).
Each stock has an adjusted-price companion for total-return mode. Downloads were verified
through the CLI against Yahoo, alongside Sensex.

The Cycles tab analyzes monthly median rolling CAGR with autocorrelation, a demeaned Fourier
spectrum and six-month expansion/contraction segments. It requires consecutive monthly samples
and reports sample coverage. Overlapping windows create persistence, so spectral peaks remain
retrospective diagnostics. Hidden Markov models and statistical change-point models are optional
future research extensions.

## Read-only MCP interface

The stdio server exposes list_assets, get_asset_history, get_rolling_returns, compare_assets,
simulate_investment and get_portfolio_performance. It reuses cached data and the same analytics.
Tools return bounded tables with row counts and truncation flags. Downloads and imports remain
available through the CLI and dashboard.

```bash
uv sync --locked
uv run market-lens serve --data-dir /absolute/path/to/market-lens/data
```

Example configuration for a host supporting stdio MCP servers follows. Replace both paths
with the local checkout paths.

```json
{
  "mcpServers": {
    "market-lens": {
      "command": "/absolute/path/to/market-lens/.venv/bin/market-lens",
      "args": ["serve", "--data-dir", "/absolute/path/to/market-lens/data"]
    }
  }
}
```

Tool tests exercise protocol calls, argument limits, analysis, simulation and portfolio results.
They also verify that calling tools leaves the cached files unchanged.
