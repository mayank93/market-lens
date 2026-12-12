"""Additional research views share the dashboard's completed analysis."""

import plotly.express as px
import streamlit as st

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
        px.imshow(
            research.correlations,
            zmin=-1,
            zmax=1,
            color_continuous_scale="RdBu_r",
            labels={"color": "Correlation"},
        ),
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
