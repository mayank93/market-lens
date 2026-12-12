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
