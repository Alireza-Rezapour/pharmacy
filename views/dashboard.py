"""Phase 1 dashboard: KPIs, sales overview, inventory overview, recent sales."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

import config
from core import queries
from core.formatting import (
    fa_digits, fmt_int, fmt_money, to_gregorian_text, to_jalali_text,
)
from ui import charts
from ui.components import (
    empty_state, kpi_card, page_header, section_title, show_table,
)

SALES_RANGES = {
    "۳۰ روز اخیر": 30,
    "۹۰ روز اخیر": 90,
    "۱ سال اخیر": 365,
    "کل بازه": None,
}


def render() -> None:
    today = date.today()

    title_col, button_col = st.columns([5, 1], vertical_alignment="center")
    with title_col:
        page_header(
            "داشبورد",
            f"امروز: {to_jalali_text(today)} (شمسی) — {to_gregorian_text(today)} (میلادی)",
        )
    with button_col:
        st.button("به‌روزرسانی", icon=":material/refresh:",
                  on_click=st.cache_data.clear)

    _render_kpis(today)
    _render_sales()
    _render_inventory(today)
    _render_recent_sales()


# ---------------------------------------------------------------------------
# KPI cards
# ---------------------------------------------------------------------------
def _cards_row(cards: list[dict]) -> None:
    for col, card in zip(st.columns(len(cards)), cards):
        with col:
            kpi_card(**card)


def _render_kpis(today: date) -> None:
    k = queries.get_kpis(today.isoformat())

    _cards_row([
        dict(label="داروهای تعریف‌شده", value=fmt_int(k["drug_count"]),
             hint="تعداد عناوین دارویی ثبت‌شده", icon="💊"),
        dict(label="محصولات تعریف‌شده", value=fmt_int(k["product_count"]),
             hint="هر محصول = دارو + تولیدکننده + دوز + شکل دارویی", icon="🏷️"),
        dict(label="مشتریان", value=fmt_int(k["customer_count"]),
             hint="مشتریان ثبت‌شده", icon="👥"),
        dict(label="محصولات دارای موجودی", value=fmt_int(k["products_in_stock"]),
             hint="دست‌کم یک سری منقضی‌نشده با موجودی", icon="📦"),
    ])
    _cards_row([
        dict(label="سری‌های ساخت فعال", value=fmt_int(k["active_batches"]),
             hint="سری‌های منقضی‌نشده با موجودی بیشتر از صفر", icon="🗂️"),
        dict(label="فاکتورهای فروش امروز", value=fmt_int(k["sales_count_today"]),
             hint=f"تاریخ: {to_jalali_text(today)}", icon="🧾"),
        dict(label="مبلغ فروش امروز", value=fmt_int(k["sales_amount_today"]),
             unit=config.CURRENCY,
             hint=f"سهم بیمار: {fmt_int(k['patient_today'])} · سهم بیمه: {fmt_int(k['insurance_today'])}",
             icon="💰"),
        dict(label="ارزش تقریبی موجودی انبار", value=fmt_int(k["inventory_value"]),
             unit=config.CURRENCY,
             hint="موجودی × قیمت فروش واحد (فقط سری‌های منقضی‌نشده)", icon="🏦"),
    ])


# ---------------------------------------------------------------------------
# Sales overview
# ---------------------------------------------------------------------------
def _render_sales() -> None:
    section_title("نمای کلی فروش",
                  "فروش روزانه به تفکیک سهم بیمار و سهم بیمه (با نگه‌داشتن نشانگر، تاریخ شمسی و میلادی دیده می‌شود)")

    first_day, last_day = queries.get_sales_bounds()
    if first_day is None:
        empty_state("هنوز هیچ فروشی در پایگاه‌داده ثبت نشده است.")
        return

    choice = st.radio("بازهٔ نمایش", list(SALES_RANGES), horizontal=True,
                      key="sales_range")
    first, end = date.fromisoformat(first_day), date.fromisoformat(last_day)
    days = SALES_RANGES[choice]
    start = first if days is None else max(first, end - timedelta(days=days - 1))

    daily = queries.get_daily_sales(start.isoformat(), end.isoformat())
    if daily.empty:
        empty_state("در این بازه فروشی ثبت نشده است.")
        return

    st.plotly_chart(charts.sales_chart(daily, start, end),
                    config={"displayModeBar": False})
    st.caption(
        f"بازه: {to_gregorian_text(start)} تا {to_gregorian_text(end)} (میلادی) — "
        f"{to_jalali_text(start)} تا {to_jalali_text(end)} (شمسی) · "
        f"{fmt_int(daily['invoice_count'].sum())} فاکتور · "
        f"جمع فروش: {fmt_money(daily['total_amount'].sum())}. "
        "پایان بازه، آخرین روزِ دارای فروش در پایگاه‌داده است."
    )


# ---------------------------------------------------------------------------
# Inventory overview
# ---------------------------------------------------------------------------
def _product_columns(df: pd.DataFrame) -> dict:
    return {
        "دارو": df["drug_name"],
        "نام تجاری": df["brand_name"].fillna("—"),
        "دوز": df["dosage"],
        "شکل دارویی": df["dosage_form"],
    }


def _low_stock_table(df: pd.DataFrame) -> pd.DataFrame:
    cols = _product_columns(df)
    cols["تولیدکننده"] = df["manufacturer"]
    cols["موجودی قابل‌فروش"] = df["sellable_stock"].map(fmt_int)
    return pd.DataFrame(cols)


def _batch_table(df: pd.DataFrame, today: date, expired: bool) -> pd.DataFrame:
    days = (pd.to_datetime(df["expiry_date"]) - pd.Timestamp(today)).dt.days
    cols = _product_columns(df)
    cols["شماره سری"] = df["batch_number"]
    cols["انقضا (میلادی)"] = df["expiry_date"].map(to_gregorian_text)
    cols["انقضا (شمسی)"] = df["expiry_date"].map(to_jalali_text)
    if expired:
        cols["روز از انقضا"] = days.abs().map(fmt_int)
    else:
        cols["روز تا انقضا"] = days.map(fmt_int)
    cols["موجودی"] = df["current_stock"].map(fmt_int)
    if expired:
        cols[f"ارزش تقریبی ({config.CURRENCY})"] = (
            df["current_stock"] * df["unit_sale_price"]
        ).map(fmt_int)
    return pd.DataFrame(cols)


def _render_inventory(today: date) -> None:
    today_str = today.isoformat()
    until = today + timedelta(days=config.NEAR_EXPIRY_DAYS)

    section_title(
        "نمای کلی موجودی",
        "ارزش‌ها بر پایهٔ «قیمت فروش واحد» هر سری ساخت و فقط برای سری‌های منقضی‌نشده محاسبه می‌شوند.",
    )

    low = queries.get_low_stock(today_str, config.LOW_STOCK_THRESHOLD)
    near = queries.get_near_expiry_batches(today_str, until.isoformat())
    expired = queries.get_expired_batches(today_str)
    by_category = queries.get_inventory_by_category(today_str)

    _cards_row([
        dict(label="محصولات کم‌موجودی", value=fmt_int(len(low)),
             hint=f"موجودی قابل‌فروش حداکثر {fmt_int(config.LOW_STOCK_THRESHOLD)} واحد",
             icon="⚠️", tone="warn"),
        dict(label="سری‌های نزدیک به انقضا", value=fmt_int(len(near)),
             hint=f"انقضا تا {fmt_int(config.NEAR_EXPIRY_DAYS)} روز آینده",
             icon="⏳", tone="warn"),
        dict(label="سری‌های منقضی‌شده دارای موجودی", value=fmt_int(len(expired)),
             hint="نباید فروخته شوند", icon="⛔", tone="danger"),
    ])

    st.markdown(f"**ارزش تقریبی موجودی به تفکیک دستهٔ دارویی ({config.CURRENCY})**")
    if by_category.empty:
        empty_state("هیچ سری ساختِ منقضی‌نشده‌ای با موجودی وجود ندارد.")
    else:
        st.plotly_chart(charts.category_chart(by_category),
                        config={"displayModeBar": False})

    tab_low, tab_near, tab_expired = st.tabs([
        f"کمبود موجودی ({fmt_int(len(low))})",
        f"نزدیک به انقضا ({fmt_int(len(near))})",
        f"منقضی‌شده ({fmt_int(len(expired))})",
    ])

    with tab_low:
        st.caption(
            f"محصولاتی که مجموع موجودی قابل‌فروش آن‌ها (سری‌های منقضی‌نشده) حداکثر "
            f"{fmt_int(config.LOW_STOCK_THRESHOLD)} واحد است. آستانه در config.py قابل تغییر است. "
            "محصولاتی که هرگز سری ساخت نداشته‌اند در این فهرست نیستند."
        )
        if low.empty:
            empty_state("هیچ محصولی زیر آستانهٔ کم‌موجودی نیست.")
        else:
            show_table(_low_stock_table(low), height=360)

    with tab_near:
        st.caption(
            f"سری‌های دارای موجودی که از امروز تا {fmt_int(config.NEAR_EXPIRY_DAYS)} روز آینده "
            f"({to_gregorian_text(until)} | {to_jalali_text(until)}) منقضی می‌شوند."
        )
        if near.empty:
            empty_state("هیچ سری‌ای در این بازه منقضی نمی‌شود.")
        else:
            show_table(_batch_table(near, today, expired=False), height=360)

    with tab_expired:
        st.caption("سری‌هایی که تاریخ انقضایشان گذشته اما هنوز موجودی دارند.")
        if expired.empty:
            empty_state("هیچ سری منقضی‌شده‌ای با موجودی وجود ندارد.")
        else:
            show_table(_batch_table(expired, today, expired=True), height=360)


# ---------------------------------------------------------------------------
# Recent sales
# ---------------------------------------------------------------------------
def _render_recent_sales() -> None:
    section_title("آخرین فروش‌ها",
                  f"{fmt_int(config.RECENT_SALES_LIMIT)} فاکتور اخیر (زمان‌ها همان‌طور که در پایگاه‌داده ذخیره شده‌اند نمایش داده می‌شوند)")
    sales = queries.get_recent_sales(config.RECENT_SALES_LIMIT)
    if sales.empty:
        empty_state("هنوز هیچ فاکتوری ثبت نشده است.")
        return

    table = pd.DataFrame({
        "شماره فاکتور": sales["sale_id"].map(fa_digits),
        "تاریخ میلادی": sales["sale_date"].map(lambda v: to_gregorian_text(v, True)),
        "تاریخ شمسی": sales["sale_date"].map(lambda v: to_jalali_text(v, True)),
        "مشتری": sales["customer"].fillna("بدون مشتری ثبت‌شده"),
        "نسخه": sales["has_prescription"].map({1: "دارد", 0: "ندارد"}),
        f"مبلغ کل ({config.CURRENCY})": sales["total_amount"].map(fmt_int),
        "سهم بیمار": sales["patient_total"].map(fmt_int),
        "سهم بیمه": sales["insurance_total"].map(fmt_int),
    })
    show_table(table)