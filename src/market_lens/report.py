"""Render a portable report from completed local analysis."""

from html import escape

from .analytics import Analysis
from .charts import return_chart
from .research import Result, insights


def render_report(result: Result, settings: Analysis) -> str:
    if result.windows.empty:
        research = "<p>No completed investment windows match these settings.</p>"
    else:
        chart = return_chart(result.windows, "Line").to_html(
            full_html=False,
            include_plotlyjs=True,
            include_mathjax=False,
            config={"displaylogo": False, "responsive": True},
            default_width="100%",
        )
        summary = result.summaries.to_html(
            index=False,
            border=0,
            formatters={
                column: "{:.2%}".format
                for column in result.summaries.columns
                if column not in {"asset", "horizon", "windows"}
            },
        )
        highlights = "".join(f"<li>{escape(item)}</li>" for item in insights(result.windows))
        research = (
            f"<h2>Rolling returns</h2>{chart}"
            f"<h2>Historical statistics</h2><div class='table'>{summary}</div>"
            f"<h2>Historical insights</h2><ul>{highlights}</ul>"
            "<p>Overlapping windows are dependent observations.</p>"
        )
    notes = "".join(f"<li>{escape(item)}</li>" for item in result.warnings)
    assets = escape(", ".join(settings.assets))
    horizons = escape(", ".join(settings.horizons))
    currency = escape(settings.currency)
    basis = "real" if settings.real else "nominal"
    metadata = f"{assets} · {horizons} · {currency} · {basis}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline';
               img-src data: blob:; worker-src blob:">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Market Lens research report</title>
<style>
body {{font: 1rem/1.5 system-ui, sans-serif; color: #172a25; background: #f4f6f3; margin: 0}}
main {{max-width: 76rem; margin: auto; padding: 2rem clamp(1rem, 4vw, 3rem)}}
h1 {{font-size: clamp(2rem, 5vw, 3rem); line-height: 1.1}}
h2 {{margin-top: 2rem}}
.table {{overflow-x: auto}}
table {{border-collapse: collapse; background: white; white-space: nowrap}}
td, th {{padding: .5rem .75rem; text-align: right; border-bottom: 1px solid #d8e0da}}
td:first-child, th:first-child {{text-align: left}}
</style>
</head>
<body><main>
<h1>Market Lens research report</h1>
<p>{metadata}</p>
{research}
<h2>Data sources and coverage</h2>
<ul>{notes}</ul>
</main></body>
</html>
"""
