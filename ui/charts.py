"""Plotly charts for the dashboard."""
from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go

import config
from core.formatting import to_jalali_text

FONT = "Vazirmatn, Tahoma, 'Segoe UI', sans-serif"
PATIENT_COLOR = "#0F766E"
INSURANCE_COLOR = "#F59E0B"


def _style(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        font=dict(family=FONT, size=13),
        height=height,
        margin=dict(l=10, r=10, t=30, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02,
                    xanchor="right", x=1),
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#E2E8F0")
    return fig


def sales_chart(daily: pd.DataFrame, start: date, end: date) -> go.Figure:
    """Stacked daily bars: patient share + insurance share = total sales.

    Days without any sale are drawn as zero so the time axis is continuous.
    """
    days = pd.DataFrame({"day": pd.date_range(start, end, freq="D")})
    data = daily.copy()
    data["day"] = pd.to_datetime(data["day"])
    full = days.merge(data, on="day", how="left").fillna(
        {"invoice_count": 0, "total_amount": 0,
         "patient_total": 0, "insurance_total": 0}
    )
    full["jalali"] = full["day"].map(to_jalali_text)

    fig = go.Figure()
    fig.add_trace(go.Bar(x=full["day"], y=full["patient_total"],
                         name="سهم بیمار", marker_color=PATIENT_COLOR,
                         hoverinfo="skip"))
    fig.add_trace(go.Bar(x=full["day"], y=full["insurance_total"],
                         name="سهم بیمه", marker_color=INSURANCE_COLOR,
                         hoverinfo="skip"))

    # Invisible line that only carries the hover text (both calendars).
    custom = full[["jalali", "invoice_count", "patient_total",
                   "insurance_total", "total_amount"]].to_numpy()
    fig.add_trace(go.Scatter(
        x=full["day"], y=full["total_amount"], mode="lines",
        line=dict(width=0), showlegend=False, customdata=custom,
        hovertemplate=(
            "میلادی: %{x|%Y-%m-%d}<br>"
            "شمسی: %{customdata[0]}<br>"
            "تعداد فاکتور: %{customdata[1]:,.0f}<br>"
            "سهم بیمار: %{customdata[2]:,.0f}<br>"
            "سهم بیمه: %{customdata[3]:,.0f}<br>"
            f"جمع: %{{customdata[4]:,.0f}} {config.CURRENCY}"
            "<extra></extra>"
        ),
    ))
    fig.update_layout(barmode="stack", hovermode="x")
    fig.update_xaxes(type="date", tickformat="%Y-%m-%d")
    fig.update_yaxes(title_text=config.CURRENCY)
    return _style(fig, 380)


def category_chart(by_category: pd.DataFrame) -> go.Figure:
    """Horizontal bars: approximate sellable stock value per category."""
    data = by_category.sort_values("stock_value", ascending=True)
    fig = go.Figure(go.Bar(
        x=data["stock_value"], y=data["category"], orientation="h",
        marker_color=PATIENT_COLOR, customdata=data[["units"]].to_numpy(),
        hovertemplate=(
            "%{y}<br>ارزش: %{x:,.0f} " + config.CURRENCY +
            "<br>تعداد واحد: %{customdata[0]:,.0f}<extra></extra>"
        ),
    ))
    fig.update_xaxes(title_text=config.CURRENCY)
    return _style(fig, max(260, 36 * len(data) + 90))