import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

PALETTE = ["#27675b", "#c47b35", "#5474a3", "#9c5e74", "#637746"]


def return_chart(windows: pd.DataFrame, kind: str) -> go.Figure:
    data = windows.copy()
    data["CAGR (%)"] = 100 * data.cagr
    data["series"] = data.asset + " · " + data.horizon
    common = dict(color="series", color_discrete_sequence=PALETTE)
    if kind == "Histogram":
        chart = px.histogram(data, x="CAGR (%)", nbins=40, barmode="overlay", **common)
        chart.update_traces(opacity=0.65)
    elif kind == "Box":
        chart = px.box(data, x="series", y="CAGR (%)", points=False, **common)
    elif kind == "Heatmap":
        data["year"] = data.start.dt.year
        matrix = data.pivot_table(
            index="horizon", columns="year", values="CAGR (%)", aggfunc="median"
        )
        chart = px.imshow(
            matrix,
            aspect="auto",
            color_continuous_scale="RdYlGn",
            color_continuous_midpoint=0,
            labels={"color": "Median CAGR (%)", "x": "Investment start year", "y": "Horizon"},
        )
    else:
        options = dict(
            x="start",
            y="CAGR (%)",
            hover_data=["end", "entry_price", "exit_price", "total_return"],
            **common,
        )
        chart = (
            px.bar(data, barmode="group", **options) if kind == "Bar" else px.line(data, **options)
        )
        chart.update_xaxes(rangeslider_visible=True, title="Investment start date")
        chart.add_hline(y=0, line_color="#a9aaa5")
    chart.update_layout(
        template="plotly_white",
        height=500,
        margin=dict(l=10, r=10, t=30, b=10),
        legend_title_text="",
        font=dict(family="sans-serif"),
    )
    return chart


def price_chart(prices: dict[str, pd.Series], drawdown: bool = False, log: bool = False):
    chart = go.Figure()
    for index, (asset_id, series) in enumerate(prices.items()):
        values = (
            series / series.cummax() * 100 - 100
            if drawdown
            else series / series.dropna().iloc[0] * 100
        )
        chart.add_trace(
            go.Scatter(
                x=values.index,
                y=values,
                name=asset_id,
                line=dict(color=PALETTE[index % len(PALETTE)]),
            )
        )
    chart.update_layout(
        template="plotly_white",
        height=460,
        margin=dict(l=10, r=10, t=20, b=10),
        yaxis_title="Drawdown (%)" if drawdown else "Growth of 100",
        yaxis_type="log" if log and not drawdown else "linear",
    )
    chart.update_xaxes(rangeslider_visible=True)
    return chart
