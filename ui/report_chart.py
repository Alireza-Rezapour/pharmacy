"""Plotly bar chart for reports that describe a `chart`."""
from __future__ import annotations

import plotly.graph_objects as go

import config
from core.reports import Report, format_value

FONT = "Vazirmatn, Tahoma, 'Segoe UI', sans-serif"
COLORS = ["#0F766E", "#F59E0B", "#6366F1"]


def report_chart(report: Report) -> go.Figure | None:
    spec = report.chart
    if not spec or report.data.empty:
        return None

    labels = report.data[spec["x"]].map(
        lambda value: format_value(value, spec["x_kind"])).tolist()
    fig = go.Figure()
    for index, (name, key) in enumerate(spec["series"]):
        fig.add_trace(go.Bar(
            x=labels, y=report.data[key], name=name,
            marker_color=COLORS[index % len(COLORS)],
            hovertemplate="%{x}<br>%{y:,.0f} " + config.CURRENCY + "<extra>" + name + "</extra>",
        ))
    fig.update_layout(
        barmode="stack" if spec.get("stacked") else "group",
        font=dict(family=FONT, size=13), height=360,
        margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    fig.update_xaxes(type="category", showgrid=False)
    fig.update_yaxes(gridcolor="#E2E8F0", title_text=config.CURRENCY)
    return fig