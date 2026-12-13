"""Run with market-lens dashboard."""

import json
import os
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

from market_lens.analytics import Analysis, Averaging, drawdown_episodes, regimes
from market_lens.charts import price_chart, return_chart
from market_lens.providers import import_history
from market_lens.registry import CORE, load_registry
from market_lens.research import analyze, insights, missing_history
from market_lens.research_views import (
    show_cycles,
    show_portfolio,
    show_rotation,
    show_simulation,
    show_valuation,
)
from market_lens.storage import Cache

st.set_option("client.toolbarMode", "viewer")
st.set_page_config(page_title="Market Lens", page_icon="📈", layout="wide")
st.markdown(
    """
<style>
.stApp {background: #f7f8f4;}
[data-testid="stAppDeployButton"] {display: none;}
h1 {letter-spacing: -.04em;}
[data-testid="stMetric"] {background: white; padding: 18px; border-radius: 8px;}
</style>
""",
    unsafe_allow_html=True,
)
st.title("Market Lens")
st.caption("Explore how investment timing and holding periods shaped historical returns.")

data_dir = Path(os.environ.get("MARKET_LENS_DATA_DIR", "data"))
registry_path = os.environ.get("MARKET_LENS_REGISTRY")
try:
    catalog = load_registry(Path(registry_path) if registry_path else None)
except (ValueError, OSError, TypeError) as error:
    st.error(str(error))
    st.stop()
offline = os.environ.get("MARKET_LENS_OFFLINE") == "1"
cache = Cache(data_dir, offline=offline)
investable = [
    key for key, asset in catalog.items() if asset.basis in {"price", "total", "adjusted"}
]

with st.sidebar:
    st.header("Analysis")
    if offline:
        st.caption("Offline mode uses cached and imported data.")
    selected = st.multiselect(
        "Assets",
        investable,
        default=["nifty50", "nasdaq_composite", "gold"],
        format_func=lambda key: catalog[key].name,
    )
    horizons_text = st.text_input(
        "Holding periods",
        "5y,10y",
        help="Comma-separated calendar durations, for example 6m,5y,10y.",
    )
    step = st.selectbox("Rolling step", ["1m", "1d", "1w", "3m", "1y"])
    currency = st.selectbox("Comparison currency", ["INR", "USD", "native"])
    common = st.checkbox("Compare common investment dates", value=True)
    total = st.checkbox("Use total or adjusted returns")
    real = st.checkbox("Adjust for inflation")
    inflation_asset = st.selectbox(
        "Inflation series",
        [None, *[key for key, asset in catalog.items() if asset.basis == "cpi"]],
        format_func=lambda key: catalog[key].name if key else "Currency default",
        disabled=not real,
    )
    with st.expander("Entry and exit prices", expanded=True):
        method_entry = st.selectbox("Entry method", ["mean", "close", "median", "geometric"])
        period_entry = st.text_input("Entry averaging period", "1m")
        method_exit = st.selectbox("Exit method", ["mean", "close", "median", "geometric"])
        period_exit = st.text_input("Exit averaging period", "1m")
        st.caption(
            "Averages use trailing observations. Close uses the anchor day's latest observation."
        )
    with st.expander("Date range"):
        start = st.text_input("Earliest investment date", placeholder="YYYY-MM-DD")
        end = st.text_input("Latest exit date", placeholder="YYYY-MM-DD")
    settings_file = st.file_uploader("Load analysis settings", type=["yaml", "yml"])
    if st.button("Run analysis", type="primary", width="stretch"):
        st.session_state.pop("result", None)
        st.session_state.pop("config", None)
        st.session_state.pop("pending_config", None)
        try:
            config = (
                Analysis.from_dict(yaml.safe_load(settings_file.getvalue()))
                if settings_file
                else Analysis(
                    assets=tuple(selected),
                    horizons=tuple(
                        value.strip() for value in horizons_text.split(",") if value.strip()
                    ),
                    step=step,
                    currency=currency,
                    common_period=common,
                    total_return=total,
                    real=real,
                    inflation_asset=inflation_asset,
                    entry=Averaging(period_entry, method_entry),
                    exit=Averaging(period_exit, method_exit),
                    start=start or None,
                    end=end or None,
                )
            )
            if missing_history(config, catalog, cache):
                st.session_state.pending_config = config
            else:
                with st.spinner("Calculating historical windows"):
                    st.session_state.result = analyze(config, catalog, cache)
                    st.session_state.config = config
        except (ValueError, TypeError, OSError, yaml.YAMLError) as error:
            st.error(str(error))
    if "pending_config" in st.session_state:
        pending = st.session_state.pending_config
        try:
            missing = missing_history(pending, catalog, cache)
            manual = [asset for asset in missing if not asset.sources]
            if missing and offline:
                st.warning(
                    "Missing local history for "
                    + ", ".join(asset.name for asset in missing)
                    + ". Import it in Data library, or restart the dashboard in online mode to download it."
                )
            elif missing:
                st.info("Download history for " + ", ".join(asset.name for asset in missing) + ".")
            if manual and not offline:
                st.warning(
                    "Import CSV history in Data library for "
                    + ", ".join(asset.name for asset in manual)
                    + "."
                )
            elif (not offline or not missing) and st.button(
                "Run cached analysis" if offline else "Download and run analysis",
                type="primary",
                width="stretch",
            ):
                for asset in missing:
                    with st.spinner(f"Downloading {asset.name}"):
                        cache.sync(asset)
                with st.spinner("Calculating historical windows"):
                    st.session_state.result = analyze(pending, catalog, cache)
                    st.session_state.config = pending
                    st.session_state.pop("pending_config", None)
        except (ValueError, TypeError, OSError) as error:
            st.error(str(error))
    st.caption("Charts show the most recently run analysis.")

(
    research_tab,
    rotation_tab,
    simulation_tab,
    portfolio_tab,
    valuation_tab,
    cycles_tab,
    data_tab,
    methodology_tab,
) = st.tabs(
    [
        "Research",
        "Rotation",
        "Simulation",
        "Portfolio",
        "Valuation",
        "Cycles",
        "Data library",
        "Methodology",
    ]
)
with data_tab:
    st.subheader("Historical data library")
    st.caption("Downloads stay on this computer and support offline research.")
    if offline:
        st.info(
            "Provider downloads are disabled. You can inspect the cache or import a local file."
        )
    else:
        download = st.multiselect(
            "Download assets",
            list(catalog),
            default=[*CORE, "usdinr"],
            format_func=lambda key: catalog[key].name,
        )
        full = st.checkbox("Reconcile complete history")
        if st.button("Download or refresh"):
            progress = st.progress(0)
            for i, key in enumerate(download):
                try:
                    with st.spinner(f"Fetching {catalog[key].name}"):
                        history = cache.sync(catalog[key], full=full)
                    st.success(f"{catalog[key].name} · {len(history.prices):,} observations")
                except (ValueError, OSError) as error:
                    st.error(str(error))
                progress.progress((i + 1) / len(download))
    rows = []
    for asset in catalog.values():
        try:
            history = cache.read(asset)
            if history:
                rows.append(
                    {
                        "Asset": asset.name,
                        "ID": asset.id,
                        "Currency": asset.currency,
                        "Frequency": asset.frequency,
                        "Basis": asset.basis,
                        "Provider": history.source.provider,
                        "Source": history.source.url,
                        "Start": history.prices.index[0].date(),
                        "End": history.prices.index[-1].date(),
                        "Observations": len(history.prices),
                        "Refreshed": history.source.refreshed_at,
                        "Source attempts": " · ".join(history.source.attempts),
                    }
                )
        except (ValueError, OSError) as error:
            st.error(str(error))
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with st.expander("Import historical prices"):
        st.caption(
            "Import CSV or XLSX data for a configured asset. Use ISO dates for CSV. "
            "Monthly series are dated at month-end. Import replaces that asset's cached history."
        )
        import_id = st.selectbox(
            "Import destination", list(catalog), format_func=lambda key: catalog[key].name
        )
        upload = st.file_uploader("Price history", type=["csv", "xlsx"])
        date_col = st.text_input("Date column", "date")
        price_col = st.text_input("Price column", "price")
        confirm = st.checkbox("Replace this asset's local history")
        if st.button("Import prices", disabled=not upload or not confirm):
            try:
                prices = import_history(
                    upload.getvalue(), upload.name, catalog[import_id], date_col, price_col
                )
                cache.import_prices(catalog[import_id], prices)
                st.success(
                    f"Imported {len(prices):,} observations. Run the analysis again to use them."
                )
            except (ValueError, OSError) as error:
                st.error(str(error))

with research_tab:
    if "result" not in st.session_state:
        st.info("Download data in the Data library, then choose your settings and run an analysis.")
    else:
        result = st.session_state.result
        config = st.session_state.config
        if result.windows.empty:
            st.warning(
                "No complete windows match these settings. Check the history and holding periods."
            )
        else:
            data = result.windows
            count, median, positive = st.columns(3)
            count.metric("Completed windows", f"{len(data):,}")
            median.metric("Median CAGR across selected windows", f"{data.cagr.median():.2%}")
            positive.metric("Positive windows", f"{data.cagr.gt(0).mean():.1%}")
            view = st.selectbox(
                "Chart view",
                ["Line", "Bar", "Histogram", "Box", "Violin", "Cumulative distribution", "Heatmap"],
            )
            chart_data = data
            if view == "Heatmap":
                heat_asset = st.selectbox("Heatmap asset", data.asset.unique().tolist())
                chart_data = data[data.asset.eq(heat_asset)]
            figure = return_chart(chart_data, view)
            st.plotly_chart(
                figure,
                width="stretch",
                config={
                    "toImageButtonOptions": {"format": "png", "filename": "market-lens"},
                },
            )
            st.caption(
                f"{config.currency} · {'inflation adjusted' if config.real else 'nominal'} · "
                f"Entry {config.entry.method} {config.entry.period} · "
                f"Exit {config.exit.method} {config.exit.period} · Step {config.step}"
            )
            st.subheader("Historical statistics")
            summary = result.summaries.copy()
            for column in summary.columns.difference(["asset", "horizon", "windows"]):
                summary[column] = summary[column].map(lambda value: f"{value:.2%}")
            st.dataframe(summary, hide_index=True, width="stretch")
            st.subheader("Historical insights")
            for message in insights(data):
                st.write(message)
            st.caption(
                "Computed from completed windows. Overlapping windows are dependent observations."
            )
            with st.expander("Inspect investment windows"):
                asset_filter = st.selectbox("Inspect asset", config.assets)
                horizon_filter = st.selectbox("Inspect horizon", config.horizons)
                inspection = data[data.asset.eq(asset_filter) & data.horizon.eq(horizon_filter)]
                order = st.selectbox("Sort windows", ["start", "cagr", "total_return"])
                st.dataframe(inspection.sort_values(order), hide_index=True, width="stretch")
            with st.expander("Prices, drawdowns and market regimes"):
                log = st.checkbox("Logarithmic price scale")
                st.plotly_chart(price_chart(result.prices, log=log), width="stretch")
                st.plotly_chart(price_chart(result.prices, drawdown=True), width="stretch")
                cycle_asset = st.selectbox("Cycle asset", config.assets)
                cycle_method = st.selectbox("Cycle method", ["drawdown", "moving_average"])
                threshold = st.slider("Reversal threshold", 0.05, 0.50, 0.20, 0.05)
                st.dataframe(
                    regimes(result.prices[cycle_asset], threshold, cycle_method),
                    hide_index=True,
                    width="stretch",
                )
                st.caption(
                    "Drawdown labels change when a reversal crosses the chosen threshold. "
                    "Moving averages use 50 and 200 calendar days with a 2% neutral band."
                )
                st.dataframe(
                    drawdown_episodes(result.prices[cycle_asset]),
                    hide_index=True,
                    width="stretch",
                )
            st.subheader("Export research")
            a, b, c, d = st.columns(4)
            a.download_button("Windows CSV", data.to_csv(index=False), "windows.csv", "text/csv")
            b.download_button(
                "Statistics CSV", result.summaries.to_csv(index=False), "statistics.csv", "text/csv"
            )
            c.download_button(
                "Analysis YAML",
                yaml.safe_dump(config.to_dict()),
                "analysis.yaml",
                "application/yaml",
            )
            d.download_button(
                "Interactive chart",
                figure.to_html(include_plotlyjs=True),
                "market-lens.html",
                "text/html",
            )
            with st.expander("Data provenance"):
                for warning in result.warnings:
                    st.write(warning)
                st.download_button(
                    "Provenance JSON",
                    json.dumps(
                        {key: asdict(value.source) for key, value in result.histories.items()},
                        indent=2,
                    ),
                    "provenance.json",
                    "application/json",
                )

with methodology_tab:
    st.markdown("""
### Return calculation

Each window compares an entry price with an exit price separated by a calendar horizon.
The total return is exit / entry − 1. CAGR is (exit / entry) raised to 1 / years − 1,
using actual elapsed days divided by 365.2425.

Entry and exit averaging are independent. Mean, median and geometric averages include
observations after the trailing period's lower bound through the anchor. A full averaging
period must be available. Closing prices use the latest observation on or before an anchor.
Monthly and yearly rolling steps use month-end anchors. Month/year horizons starting
at month-end also end at month-end. Monthly averaging uses month-end boundaries.
Daily and weekly steps use calendar
days, so weekend anchors can resolve to the same trading day.

Windows crossing large gaps or missing currency and inflation observations are excluded.
Daily anchors allow at most seven days of staleness. Monthly anchors allow 35 days.
Common-date comparisons retain investment anchors available for every selected asset.

### Currency, inflation and dividends

USD assets are multiplied by INR per USD for INR analysis. INR assets are divided by
that rate for USD analysis. Only earlier FX observations within seven days are used.
Inflation adjustment divides prices by a monthly CPI index. This is an ex-post analysis
using revised CPI observations, dated at month-end, with coverage ending at the final CPI month.
It supports research into purchasing power.

Price indices exclude dividend reinvestment. Total-return mode requires a configured
total-return or adjusted-price companion. Individual stocks retain the provider's corporate-action
adjustment conventions. Check the recorded price basis when interpreting comparisons.
Averaged-price returns describe smoothed prices. SIP returns require cash-flow simulation.

### Historical scope

The data library shows actual downloaded coverage and source. Different providers can
supply different inception dates. Provider fallbacks replace whole series and retain provenance.
Imports support official Nifty price and TRI exports through their date and value columns.

Cycle labels summarize historical reversals or moving-average trends. Historical patterns
and overlapping rolling windows support descriptive research. Statistics use every completed
selected window with equal weight. Fees, taxes and transaction costs are excluded.
Surviving-stock histories carry survivorship bias.
""")

with rotation_tab:
    if "result" in st.session_state:
        show_rotation(st.session_state.result, st.session_state.config)
    else:
        st.info("Run an analysis to explore cross-asset rotation.")

with simulation_tab:
    if "result" in st.session_state:
        show_simulation(st.session_state.result, st.session_state.config)
    else:
        st.info("Run an analysis to select historical investment prices.")


with portfolio_tab:
    if "result" in st.session_state:
        show_portfolio(st.session_state.result, st.session_state.config)
    else:
        st.info("Run an analysis to select portfolio assets.")


with valuation_tab:
    if "result" in st.session_state:
        show_valuation(st.session_state.result, st.session_state.config)
    else:
        st.info("Run an analysis to condition completed windows on valuation observations.")


with cycles_tab:
    if "result" in st.session_state:
        show_cycles(st.session_state.result, st.session_state.config)
    else:
        st.info("Run an analysis to explore long-term return cycles.")
