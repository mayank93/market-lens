"""Additional research views share the dashboard's completed analysis."""

import plotly.express as px
import streamlit as st

from .charts import contribution_chart, correlation_chart
from .comparisons import monthly_panel, rotation


def common_panel(result, config):
    currencies = {
        history.source.currency for key, history in result.histories.items() if key in config.assets
    }
    if config.currency == "native" and len(currencies) > 1:
        raise ValueError("Select INR or USD to compare these assets in a common currency")
    frequencies = {key: result.histories[key].source.frequency for key in config.assets}
    return monthly_panel(result.prices, frequencies)


def show_rotation(result, config):
    st.subheader("Cross-asset rotation")
    window = st.number_input("Comparison window in months", min_value=2, max_value=240, value=12)
    try:
        research = rotation(common_panel(result, config), int(window))
    except ValueError as error:
        st.info(str(error))
        return
    st.caption(
        "Completed month-end observations in the selected currency. Missing prices remain gaps."
    )
    st.plotly_chart(
        correlation_chart(research.correlations),
        width="stretch",
    )
    st.plotly_chart(
        px.line(
            research.rolling_correlations,
            x="date",
            y="correlation",
            color="pair",
        ),
        width="stretch",
    )
    st.plotly_chart(
        px.line(research.ratios, labels={"value": "Relative price ratio"}), width="stretch"
    )
    st.dataframe(research.leadership, hide_index=True, width="stretch")
    st.caption("Leadership uses trailing returns. Tied leaders use the selected asset order.")
    st.download_button("Monthly returns CSV", research.returns.to_csv(), "monthly-returns.csv")
    st.download_button(
        "Rolling correlations CSV",
        research.rolling_correlations.to_csv(index=False),
        "rolling-correlations.csv",
    )
    st.download_button("Leadership CSV", research.leadership.to_csv(index=False), "leadership.csv")


def show_simulation(result, config):
    import pandas as pd

    from .simulation import simulate

    st.subheader("Historical investment simulation")
    if config.real:
        st.info("Run a nominal analysis to simulate fixed cash contributions.")
        return
    asset = st.selectbox("Simulation asset", config.assets)
    prices = result.prices[asset].dropna()
    if len(prices) < 2:
        st.info("Choose a wider observed price range.")
        return
    start = st.date_input(
        "Investment start",
        prices.index[0].date(),
        min_value=prices.index[0].date(),
        max_value=prices.index[-1].date(),
    )
    end = st.date_input(
        "Final valuation date",
        prices.index[-1].date(),
        min_value=prices.index[0].date(),
        max_value=prices.index[-1].date(),
    )
    initial = st.number_input("Initial investment", min_value=0.0, value=100000.0)
    monthly = st.number_input("Monthly contribution", min_value=0.0, value=10000.0)
    if st.button("Simulate investment"):
        try:
            research = simulate(
                prices,
                str(start),
                str(end),
                initial,
                monthly,
                result.histories[asset].source.frequency,
            )
        except ValueError as error:
            st.error(str(error))
            return
        st.dataframe(pd.DataFrame([research.summary]), hide_index=True, width="stretch")
        st.plotly_chart(px.line(research.values[["value", "contributed"]]), width="stretch")
        st.dataframe(research.transactions, hide_index=True, width="stretch")
        st.download_button(
            "Transactions CSV", research.transactions.to_csv(index=False), "transactions.csv"
        )
        st.download_button("Investment value CSV", research.values.to_csv(), "investment-value.csv")
    st.caption(
        "Purchases execute on the next observed date within seven days for daily data or 35 days "
        "for monthly data. XIRR uses actual/365. Monthly observations approximate execution prices. "
        "Costs and taxes are excluded."
    )


def show_portfolio(result, config):
    import pandas as pd

    from .portfolio import backtest

    st.subheader("Monthly portfolio backtest")
    if config.real:
        st.info("Run a nominal analysis to backtest portfolio capital.")
        return
    weights = {}
    for asset in config.assets:
        weights[asset] = st.number_input(
            f"{asset} weight",
            min_value=0.0,
            max_value=1.0,
            value=1 / len(config.assets),
            step=0.05,
        )
    initial = st.number_input("Portfolio capital", min_value=1.0, value=100000.0)
    interval = st.selectbox(
        "Rebalance every",
        [0, 1, 3, 12],
        format_func=lambda n: f"{n} months" if n else "Buy and hold",
    )
    if st.button("Backtest portfolio"):
        try:
            research = backtest(common_panel(result, config), weights, initial, interval)
        except ValueError as error:
            st.error(str(error))
            return
        st.plotly_chart(px.line(research.values[["nav"]]), width="stretch")
        st.plotly_chart(
            px.area(
                research.allocations,
                x="date",
                y="weight",
                color="asset",
            ),
            width="stretch",
        )
        st.dataframe(research.values, width="stretch")
        gains = research.contributions.groupby("asset").gain.sum()
        st.plotly_chart(contribution_chart(initial, gains), width="stretch")
        st.dataframe(pd.DataFrame({"gain_contribution": gains}), width="stretch")
        st.download_button("Portfolio values CSV", research.values.to_csv(), "portfolio-values.csv")
        st.download_button(
            "Allocations CSV", research.allocations.to_csv(index=False), "allocations.csv"
        )
        st.download_button(
            "Contributions CSV",
            research.contributions.to_csv(index=False),
            "portfolio-contributions.csv",
        )
    st.caption(
        "Uses completed month-end prices. Rebalancing intervals start at the first investment "
        "month. Turnover is half the absolute traded value divided by portfolio value. "
        "Drawdowns use month-end observations. Costs and taxes are excluded."
    )


def show_valuation(result, config):
    from io import BytesIO

    import pandas as pd

    from .valuation import condition

    st.subheader("Valuation-conditioned returns")
    st.caption(
        "Upload CSV columns date, available_date and value using ISO dates. Each observation "
        "is matched only after its availability date. Observation age is included in the records."
    )
    asset = st.selectbox("Valuation asset", config.assets)
    horizon = st.selectbox("Valuation horizon", config.horizons)
    upload = st.file_uploader("Point-in-time valuation observations", type=["csv"])
    if upload:
        try:
            sample = result.windows[
                result.windows.asset.eq(asset) & result.windows.horizon.eq(horizon)
            ]
            matched, summary = condition(sample, pd.read_csv(BytesIO(upload.getvalue())))
        except (ValueError, TypeError) as error:
            st.error(str(error))
            return
        st.dataframe(summary, hide_index=True, width="stretch")
        st.plotly_chart(
            px.scatter(
                matched,
                x="indicator",
                y="cagr",
                color="quartile",
                hover_data=["start", "end", "available_date", "observation_age_days"],
            ),
            width="stretch",
        )
        st.download_button(
            "Conditioned windows CSV", matched.to_csv(index=False), "conditioned-windows.csv"
        )
        st.download_button(
            "Valuation statistics CSV", summary.to_csv(index=False), "valuation-statistics.csv"
        )
        st.caption(
            "Quartiles describe the matched historical sample. Repeated values can reduce the "
            "number of distinct quartiles. Uploaded values require verified historical release dates."
        )


def show_cycles(result, config):
    from .cycles import diagnose

    st.subheader("Exploratory long-term cycles")
    asset = st.selectbox("Cycle research asset", config.assets)
    horizon = st.selectbox("Cycle research horizon", config.horizons)
    threshold = st.number_input(
        "Six-month CAGR change threshold", min_value=0.001, value=0.02, step=0.005
    )
    selected = result.windows[result.windows.asset.eq(asset) & result.windows.horizon.eq(horizon)]
    if selected.empty:
        st.info("No completed windows for this selection.")
        return
    monthly = selected.set_index("start").cagr.resample("ME").median()
    try:
        diagnostics = diagnose(monthly, threshold)
    except ValueError as error:
        st.info(str(error))
        return
    st.caption(
        f"Monthly median rolling CAGR, {monthly.index[0].date()} to "
        f"{monthly.index[-1].date()}, {len(monthly)} observations. Overlapping investment "
        "windows create persistence. Spectral peaks and regimes describe this historical sample."
    )
    st.plotly_chart(
        px.line(diagnostics.autocorrelation, x="lag_months", y="correlation"), width="stretch"
    )
    if not diagnostics.spectrum.empty:
        st.plotly_chart(
            px.scatter(
                diagnostics.spectrum,
                x="period_months",
                y="power",
                log_x=True,
            ),
            width="stretch",
        )
    else:
        st.info("Constant returns have no spectral variation or defined autocorrelation.")
    st.dataframe(diagnostics.segments, hide_index=True, width="stretch")
    st.download_button("Cycle sample CSV", diagnostics.sample.to_csv(), "cycle-sample.csv")
    st.download_button(
        "Autocorrelation CSV",
        diagnostics.autocorrelation.to_csv(index=False),
        "autocorrelation.csv",
    )
    st.download_button("Spectrum CSV", diagnostics.spectrum.to_csv(index=False), "spectrum.csv")
