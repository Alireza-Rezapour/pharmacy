"""Reports: data builders for the reports screen and for Excel / PDF export.

Every builder returns a Report:
  columns  [(header, data key, kind)]   how the table is laid out
  data     raw numbers and dates (Excel receives the raw numbers)
  summary  [(label, value, kind)]       the headline figures
  notes    sentences shown under the table (limits of the report)
  chart    optional bar-chart description

Column kinds:
  text, digits (text shown with Persian digits), id, int, money, percent,
  gdate / gdatetime (Gregorian), jdate / jdatetime (Shamsi)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import jdatetime
import pandas as pd
import streamlit as st

import config
from core.db import run_query
from core.formatting import (
    fa_digits, fmt_int, fmt_money, to_gregorian_text, to_jalali_text,
)
from core.inventory import REASONS

CUR = config.CURRENCY
MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)

# Sale rows inside the chosen dates (the sale date also holds a time of day).
SALE_RANGE = "s.sale_date >= :start AND s.sale_date < date(:end, '+1 day')"
NO_START, NO_END = "1900-01-01", "2999-12-31"      # "all dates"


@dataclass
class Report:
    key: str
    title: str
    subtitle: str
    columns: list
    data: pd.DataFrame
    summary: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    chart: dict | None = None


# ---------------------------------------------------------------------------
# Formatting (screen / PDF) and raw values (Excel)
# ---------------------------------------------------------------------------
_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٬٪", "0123456789,%")


def to_latin(text) -> str:
    """Persian digits and separators -> Latin ones (used for Excel and PDF)."""
    return str(text).translate(_TO_LATIN)


def _missing(value) -> bool:
    return value is None or (not isinstance(value, str) and pd.isna(value))


def format_value(value, kind: str) -> str:
    if _missing(value):
        return "—"
    if kind in ("int", "money"):
        return fmt_int(value)
    if kind == "id":
        return fa_digits(int(value))
    if kind == "percent":
        return f"{fa_digits(f'{float(value):.1f}')}٪"
    if kind == "digits":
        return fa_digits(value)
    if kind == "gdate":
        return to_gregorian_text(value)
    if kind == "gdatetime":
        return to_gregorian_text(value, True)
    if kind == "jdate":
        return to_jalali_text(value)
    if kind == "jdatetime":
        return to_jalali_text(value, True)
    return str(value)


def format_summary(value, kind: str) -> str:
    return fmt_money(value) if kind == "money" else format_value(value, kind)


def format_table(report: Report) -> pd.DataFrame:
    """The report as display text (what the screen and the PDF show)."""
    return pd.DataFrame({
        header: report.data[key].map(lambda v, k=kind: format_value(v, k))
        for header, key, kind in report.columns
    })


def excel_value(value, kind: str):
    """A value for an Excel cell: real numbers stay numbers, dates are text."""
    if _missing(value):
        return None if kind in ("int", "money", "id", "percent") else ""
    if kind in ("int", "money", "id"):
        return int(round(float(value)))
    if kind == "percent":
        return round(float(value), 1)
    if kind == "gdate":
        return to_gregorian_text(value)
    if kind == "gdatetime":
        return to_gregorian_text(value, True)
    if kind == "jdate":
        return to_latin(to_jalali_text(value))
    if kind == "jdatetime":
        return to_latin(to_jalali_text(value, True))
    return str(value)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _p(start: str, end: str, **extra) -> dict:
    return {"start": start, "end": end, **extra}


def _total(df: pd.DataFrame, column: str) -> int:
    return int(df[column].sum()) if len(df) else 0


def _product_text(df: pd.DataFrame) -> pd.Series:
    brand = df["brand_name"].map(lambda b: f" ({b})" if pd.notna(b) and b else "")
    return df["drug_name"] + brand + " — " + df["dosage"] + " " + df["dosage_form"]


def _margin(profit: pd.Series, revenue: pd.Series) -> pd.Series:
    return profit / revenue.where(revenue > 0) * 100


def _range_text(start: str, end: str) -> str:
    if start <= NO_START and end >= NO_END:
        return "کل بازه (همهٔ تاریخ‌ها)"
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    return (f"از {to_jalali_text(s)} تا {to_jalali_text(e)} (شمسی) — "
            f"{to_gregorian_text(s)} تا {to_gregorian_text(e)} (میلادی)")


def _asof_text(today: str) -> str:
    d = date.fromisoformat(today)
    return f"وضعیت در تاریخ {to_jalali_text(d)} (شمسی) — {to_gregorian_text(d)} (میلادی)"


# ---------------------------------------------------------------------------
# Sales reports
# ---------------------------------------------------------------------------
def sales_daily(start, end, today, days) -> Report:
    df = run_query(f"""
        SELECT date(s.sale_date) AS day, COUNT(*) AS invoice_count,
               SUM(s.total_amount) AS total, SUM(s.patient_total) AS patient,
               SUM(s.insurance_total) AS insurance
        FROM Sale s
        WHERE {SALE_RANGE}
        GROUP BY date(s.sale_date)
        ORDER BY day
    """, _p(start, end))
    invoices, total = _total(df, "invoice_count"), _total(df, "total")
    return Report(
        key="sales_daily", title="گزارش فروش روزانه", subtitle=_range_text(start, end),
        columns=[("تاریخ میلادی", "day", "gdate"), ("تاریخ شمسی", "day", "jdate"),
                 ("تعداد فاکتور", "invoice_count", "int"),
                 (f"جمع فروش ({CUR})", "total", "money"),
                 (f"سهم بیمار ({CUR})", "patient", "money"),
                 (f"سهم بیمه ({CUR})", "insurance", "money")],
        data=df,
        summary=[("تعداد فاکتورها", invoices, "int"), ("جمع فروش", total, "money"),
                 ("میانگین هر فاکتور", total / invoices if invoices else 0, "money"),
                 ("سهم بیماران", _total(df, "patient"), "money"),
                 ("سهم بیمه‌ها", _total(df, "insurance"), "money")],
        chart={"x": "day", "x_kind": "jdate", "stacked": True,
               "series": [("سهم بیمار", "patient"), ("سهم بیمه", "insurance")]},
    )


def sales_by_product(start, end, today, days) -> Report:
    df = run_query(f"""
        SELECT d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
               m.name AS manufacturer_name,
               SUM(si.quantity) AS quantity,
               SUM(si.quantity * si.unit_sale_price) AS revenue,
               SUM(si.quantity * si.unit_cost) AS cost
        FROM SaleItem si
        JOIN Sale         s ON s.sale_id         = si.sale_id
        JOIN Batch        b ON b.batch_id        = si.batch_id
        JOIN Product      p ON p.product_id      = b.product_id
        JOIN Drug         d ON d.drug_id         = p.drug_id
        JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
        WHERE {SALE_RANGE}
        GROUP BY p.product_id
        ORDER BY revenue DESC
    """, _p(start, end))
    df["product"] = _product_text(df)
    df["profit"] = df["revenue"] - df["cost"]
    df["margin"] = _margin(df["profit"], df["revenue"])
    revenue, profit = _total(df, "revenue"), _total(df, "profit")
    return Report(
        key="sales_by_product", title="گزارش فروش به تفکیک محصول",
        subtitle=_range_text(start, end),
        columns=[("محصول", "product", "text"), ("تولیدکننده", "manufacturer_name", "text"),
                 ("تعداد فروخته‌شده", "quantity", "int"),
                 (f"فروش ({CUR})", "revenue", "money"),
                 (f"بهای تمام‌شده ({CUR})", "cost", "money"),
                 (f"سود ناخالص ({CUR})", "profit", "money"),
                 ("حاشیهٔ سود", "margin", "percent")],
        data=df,
        summary=[("محصولات فروخته‌شده", len(df), "int"),
                 ("واحدهای فروخته‌شده", _total(df, "quantity"), "int"),
                 ("جمع فروش", revenue, "money"), ("سود ناخالص", profit, "money"),
                 ("حاشیهٔ سود کل", profit / revenue * 100 if revenue else None, "percent")],
        notes=["بهای تمام‌شده از قیمت خریدِ ثبت‌شده روی هر ردیف فاکتور محاسبه شده است."],
    )


def sales_by_customer(start, end, today, days) -> Report:
    df = run_query(f"""
        SELECT COALESCE(c.first_name || ' ' || c.last_name, 'مشتری آزاد') AS customer,
               COUNT(*) AS invoice_count, SUM(s.total_amount) AS total,
               SUM(s.patient_total) AS patient, SUM(s.insurance_total) AS insurance
        FROM Sale s
        LEFT JOIN Customer c ON c.customer_id = s.customer_id
        WHERE {SALE_RANGE}
        GROUP BY s.customer_id
        ORDER BY total DESC
    """, _p(start, end))
    df["average"] = df["total"] / df["invoice_count"]
    return Report(
        key="sales_by_customer", title="گزارش فروش به تفکیک مشتری",
        subtitle=_range_text(start, end),
        columns=[("مشتری", "customer", "text"), ("تعداد فاکتور", "invoice_count", "int"),
                 (f"جمع فروش ({CUR})", "total", "money"),
                 (f"میانگین هر فاکتور ({CUR})", "average", "money"),
                 (f"سهم بیمار ({CUR})", "patient", "money"),
                 (f"سهم بیمه ({CUR})", "insurance", "money")],
        data=df,
        summary=[("تعداد مشتریان (با فروش آزاد)", len(df), "int"),
                 ("تعداد فاکتورها", _total(df, "invoice_count"), "int"),
                 ("جمع فروش", _total(df, "total"), "money")],
        notes=["فروش‌های بدون مشتری ثبت‌شده در یک ردیف با نام «مشتری آزاد» جمع شده‌اند."],
    )


def invoice_list(start, end, today, days) -> Report:
    df = run_query(f"""
        SELECT s.sale_id, s.sale_date,
               COALESCE(c.first_name || ' ' || c.last_name, 'مشتری آزاد') AS customer,
               s.has_prescription, s.total_amount, s.patient_total, s.insurance_total,
               (SELECT COUNT(*) FROM SaleItem si WHERE si.sale_id = s.sale_id) AS item_count
        FROM Sale s
        LEFT JOIN Customer c ON c.customer_id = s.customer_id
        WHERE {SALE_RANGE}
        ORDER BY s.sale_date, s.sale_id
    """, _p(start, end))
    df["rx"] = df["has_prescription"].map({1: "دارد", 0: "ندارد"})
    return Report(
        key="invoice_list", title="فهرست فاکتورهای فروش", subtitle=_range_text(start, end),
        columns=[("شماره", "sale_id", "id"), ("تاریخ میلادی", "sale_date", "gdatetime"),
                 ("تاریخ شمسی", "sale_date", "jdatetime"), ("مشتری", "customer", "text"),
                 ("نسخه", "rx", "text"), ("تعداد ردیف", "item_count", "int"),
                 (f"مبلغ کل ({CUR})", "total_amount", "money"),
                 (f"سهم بیمار ({CUR})", "patient_total", "money"),
                 (f"سهم بیمه ({CUR})", "insurance_total", "money")],
        data=df,
        summary=[("تعداد فاکتورها", len(df), "int"),
                 ("جمع فروش", _total(df, "total_amount"), "money"),
                 ("سهم بیماران", _total(df, "patient_total"), "money"),
                 ("سهم بیمه‌ها", _total(df, "insurance_total"), "money")],
    )


# ---------------------------------------------------------------------------
# Inventory reports
# ---------------------------------------------------------------------------
def inventory_stock(start, end, today, days) -> Report:
    df = run_query("""
        SELECT d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
               m.name AS manufacturer_name, c.name AS category_name,
               COUNT(b.batch_id) AS batch_count,
               COALESCE(SUM(CASE WHEN b.expiry_date >= :today
                                 THEN b.current_stock ELSE 0 END), 0) AS sellable,
               COALESCE(SUM(CASE WHEN b.expiry_date < :today
                                 THEN b.current_stock ELSE 0 END), 0) AS expired,
               COALESCE(SUM(CASE WHEN b.expiry_date >= :today
                                 THEN b.current_stock * b.unit_sale_price ELSE 0 END), 0) AS sale_value,
               COALESCE(SUM(CASE WHEN b.expiry_date >= :today
                                 THEN b.current_stock * pit.unit_purchase_price ELSE 0 END), 0) AS cost_value
        FROM Product p
        JOIN Drug         d ON d.drug_id         = p.drug_id
        JOIN Category     c ON c.category_id     = d.category_id
        JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
        LEFT JOIN Batch        b   ON b.product_id = p.product_id
        LEFT JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
        GROUP BY p.product_id
        HAVING sellable > 0 OR expired > 0
        ORDER BY d.name, p.brand_name
    """, {"today": today})
    df["product"] = _product_text(df)
    return Report(
        key="inventory_stock", title="گزارش موجودی و ارزش انبار", subtitle=_asof_text(today),
        columns=[("محصول", "product", "text"), ("تولیدکننده", "manufacturer_name", "text"),
                 ("دسته‌بندی", "category_name", "text"), ("تعداد سری", "batch_count", "int"),
                 ("موجودی قابل‌فروش", "sellable", "int"), ("موجودی منقضی", "expired", "int"),
                 (f"ارزش به قیمت فروش ({CUR})", "sale_value", "money"),
                 (f"ارزش به قیمت خرید ({CUR})", "cost_value", "money")],
        data=df,
        summary=[("محصولات دارای موجودی", len(df), "int"),
                 ("واحدهای قابل‌فروش", _total(df, "sellable"), "int"),
                 ("ارزش به قیمت فروش", _total(df, "sale_value"), "money"),
                 ("ارزش به قیمت خرید", _total(df, "cost_value"), "money"),
                 ("واحدهای منقضی", _total(df, "expired"), "int")],
        notes=["ارزش‌ها فقط برای سری‌های منقضی‌نشده محاسبه شده‌اند."],
    )


def expiry_report(start, end, today, days) -> Report:
    until = (date.fromisoformat(today) + timedelta(days=days)).isoformat()
    df = run_query("""
        SELECT d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
               b.batch_number, b.expiry_date, b.current_stock,
               b.unit_sale_price, pit.unit_purchase_price AS unit_cost
        FROM Batch b
        JOIN Product      p   ON p.product_id         = b.product_id
        JOIN Drug         d   ON d.drug_id            = p.drug_id
        JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
        WHERE b.current_stock > 0 AND b.expiry_date <= :until
        ORDER BY b.expiry_date, d.name
    """, {"until": until})
    df["product"] = _product_text(df)
    df["days_left"] = (pd.to_datetime(df["expiry_date"]) - pd.Timestamp(today)).dt.days
    df["status"] = df["days_left"].map(lambda d: "منقضی" if d < 0 else "نزدیک به انقضا")
    df["cost_value"] = df["current_stock"] * df["unit_cost"]
    df["sale_value"] = df["current_stock"] * df["unit_sale_price"]
    expired, near = df[df["days_left"] < 0], df[df["days_left"] >= 0]
    return Report(
        key="expiry", title="گزارش سری‌های نزدیک به انقضا و منقضی",
        subtitle=f"{_asof_text(today)} — انقضا تا {days} روز آینده",
        columns=[("محصول", "product", "text"), ("شماره سری", "batch_number", "text"),
                 ("انقضا (میلادی)", "expiry_date", "gdate"),
                 ("انقضا (شمسی)", "expiry_date", "jdate"),
                 ("روز تا انقضا", "days_left", "int"), ("وضعیت", "status", "text"),
                 ("موجودی", "current_stock", "int"),
                 (f"ارزش به قیمت خرید ({CUR})", "cost_value", "money"),
                 (f"ارزش به قیمت فروش ({CUR})", "sale_value", "money")],
        data=df,
        summary=[("سری‌های منقضی دارای موجودی", len(expired), "int"),
                 ("واحدهای منقضی", _total(expired, "current_stock"), "int"),
                 ("ارزش منقضی‌ها (قیمت خرید)", _total(expired, "cost_value"), "money"),
                 ("سری‌های نزدیک به انقضا", len(near), "int"),
                 ("واحدهای نزدیک به انقضا", _total(near, "current_stock"), "int")],
        notes=["«روز تا انقضا» منفی یعنی سری قبلاً منقضی شده است."],
    )


def writeoffs(start, end, today, days) -> Report:
    df = run_query("""
        SELECT sa.adjusted_at, d.name AS drug_name, p.brand_name, p.dosage,
               p.dosage_form, b.batch_number, sa.quantity, sa.reason, sa.note,
               pit.unit_purchase_price
        FROM StockAdjustment sa
        JOIN Batch        b   ON b.batch_id           = sa.batch_id
        JOIN Product      p   ON p.product_id         = b.product_id
        JOIN Drug         d   ON d.drug_id            = p.drug_id
        JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
        WHERE sa.adjusted_at >= :start AND sa.adjusted_at < date(:end, '+1 day')
        ORDER BY sa.adjusted_at
    """, _p(start, end))
    df["product"] = _product_text(df)
    df["reason_text"] = df["reason"].map(REASONS)
    df["cost_value"] = df["quantity"] * df["unit_purchase_price"]
    return Report(
        key="writeoffs", title="گزارش ضایعات", subtitle=_range_text(start, end),
        columns=[("تاریخ میلادی", "adjusted_at", "gdatetime"),
                 ("تاریخ شمسی", "adjusted_at", "jdatetime"),
                 ("محصول", "product", "text"), ("شماره سری", "batch_number", "text"),
                 ("تعداد", "quantity", "int"), ("علت", "reason_text", "text"),
                 (f"ارزش به قیمت خرید ({CUR})", "cost_value", "money"),
                 ("توضیحات", "note", "text")],
        data=df,
        summary=[("تعداد ثبت‌ها", len(df), "int"),
                 ("واحدهای ضایعات", _total(df, "quantity"), "int"),
                 ("ارزش ضایعات (قیمت خرید)", _total(df, "cost_value"), "money")],
    )


# ---------------------------------------------------------------------------
# Purchase reports
# ---------------------------------------------------------------------------
def purchases_by_supplier(start, end, today, days) -> Report:
    df = run_query("""
        SELECT s.name AS supplier, COUNT(DISTINCT pu.purchase_id) AS purchase_count,
               COUNT(pit.purchase_item_id) AS item_count,
               COALESCE(SUM(pit.quantity * pit.unit_purchase_price), 0) AS total
        FROM Purchase pu
        JOIN Supplier s ON s.supplier_id = pu.supplier_id
        LEFT JOIN PurchaseItem pit ON pit.purchase_id = pu.purchase_id
        WHERE pu.purchase_date BETWEEN :start AND :end
        GROUP BY s.supplier_id
        ORDER BY total DESC
    """, _p(start, end))
    return Report(
        key="purchases_by_supplier", title="گزارش خرید به تفکیک تأمین‌کننده",
        subtitle=_range_text(start, end),
        columns=[("تأمین‌کننده", "supplier", "text"), ("تعداد خرید", "purchase_count", "int"),
                 ("تعداد اقلام", "item_count", "int"),
                 (f"جمع خرید ({CUR})", "total", "money")],
        data=df,
        summary=[("تعداد تأمین‌کنندگان", len(df), "int"),
                 ("تعداد خریدها", _total(df, "purchase_count"), "int"),
                 ("جمع خرید", _total(df, "total"), "money")],
    )


def purchase_items(start, end, today, days) -> Report:
    df = run_query("""
        SELECT pu.purchase_id, pu.purchase_date, s.name AS supplier,
               d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
               b.batch_number, b.expiry_date, pit.quantity, pit.unit_purchase_price
        FROM PurchaseItem pit
        JOIN Purchase pu ON pu.purchase_id = pit.purchase_id
        JOIN Supplier s  ON s.supplier_id  = pu.supplier_id
        JOIN Product  p  ON p.product_id   = pit.product_id
        JOIN Drug     d  ON d.drug_id      = p.drug_id
        LEFT JOIN Batch b ON b.purchase_item_id = pit.purchase_item_id
        WHERE pu.purchase_date BETWEEN :start AND :end
        ORDER BY pu.purchase_date, pu.purchase_id, pit.purchase_item_id
    """, _p(start, end))
    df["product"] = _product_text(df)
    df["line_total"] = df["quantity"] * df["unit_purchase_price"]
    return Report(
        key="purchase_items", title="گزارش ریز اقلام خرید", subtitle=_range_text(start, end),
        columns=[("شمارهٔ خرید", "purchase_id", "id"),
                 ("تاریخ میلادی", "purchase_date", "gdate"),
                 ("تاریخ شمسی", "purchase_date", "jdate"),
                 ("تأمین‌کننده", "supplier", "text"), ("محصول", "product", "text"),
                 ("شماره سری", "batch_number", "text"),
                 ("انقضا (میلادی)", "expiry_date", "gdate"),
                 ("تعداد", "quantity", "int"),
                 (f"قیمت خرید واحد ({CUR})", "unit_purchase_price", "money"),
                 (f"جمع ({CUR})", "line_total", "money")],
        data=df,
        summary=[("تعداد اقلام", len(df), "int"),
                 ("واحدهای خریداری‌شده", _total(df, "quantity"), "int"),
                 ("جمع خرید", _total(df, "line_total"), "money")],
    )


# ---------------------------------------------------------------------------
# Financial reports
# ---------------------------------------------------------------------------
_FINANCE_NOTES = [
    "این گزارش بر پایهٔ فاکتورها، قیمت خریدِ ثبت‌شده روی هر ردیف فاکتور، خریدها و ضایعات ساخته شده است.",
    "پرداخت‌ها و بدهی‌ها در سیستم ثبت نمی‌شوند و هزینه‌هایی مثل اجاره و حقوق در آن نیست؛ پس این گزارش صورت مالی کامل نیست.",
]


def financial_summary(start, end, today, days) -> Report:
    params = _p(start, end)
    sales = run_query(f"""
        SELECT COUNT(*) AS invoices, COALESCE(SUM(s.total_amount), 0) AS revenue,
               COALESCE(SUM(s.patient_total), 0) AS patient,
               COALESCE(SUM(s.insurance_total), 0) AS insurance
        FROM Sale s WHERE {SALE_RANGE}
    """, params).iloc[0]
    cogs = run_query(f"""
        SELECT COALESCE(SUM(si.quantity * si.unit_cost), 0) AS cogs
        FROM SaleItem si JOIN Sale s ON s.sale_id = si.sale_id WHERE {SALE_RANGE}
    """, params).iloc[0]["cogs"]
    bought = run_query("""
        SELECT COALESCE(SUM(total_amount), 0) AS purchases FROM Purchase
        WHERE purchase_date BETWEEN :start AND :end
    """, params).iloc[0]["purchases"]
    lost = run_query("""
        SELECT COALESCE(SUM(sa.quantity * pit.unit_purchase_price), 0) AS writeoff
        FROM StockAdjustment sa
        JOIN Batch b         ON b.batch_id = sa.batch_id
        JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
        WHERE sa.adjusted_at >= :start AND sa.adjusted_at < date(:end, '+1 day')
    """, params).iloc[0]["writeoff"]

    revenue, cogs, bought, lost = (int(revenue) for revenue in
                                   (sales["revenue"], cogs, bought, lost))
    gross = revenue - cogs
    rows = [
        ("درآمد فروش", revenue, "جمع مبلغ فاکتورها"),
        ("بهای تمام‌شدهٔ کالای فروخته‌شده", cogs, "تعداد × قیمت خریدِ ثبت‌شده روی هر ردیف فاکتور"),
        ("سود ناخالص", gross, "درآمد فروش منهای بهای تمام‌شده"),
        ("ضایعات (به قیمت خرید)", lost, "کسر موجودی منقضی، آسیب‌دیده یا مفقود"),
        ("سود ناخالص پس از ضایعات", gross - lost, "سود ناخالص منهای ضایعات"),
        ("دریافتی از بیماران", int(sales["patient"]), "جمع سهم بیمار در فاکتورها"),
        ("مطالبات از بیمه‌ها", int(sales["insurance"]), "جمع سهم بیمه در فاکتورها"),
        ("خرید از تأمین‌کنندگان", bought, "جمع خریدهای ثبت‌شده در این بازه"),
    ]
    return Report(
        key="financial_summary", title="خلاصهٔ مالی", subtitle=_range_text(start, end),
        columns=[("شاخص", "label", "text"), (f"مبلغ ({CUR})", "amount", "money"),
                 ("توضیح", "note", "text")],
        data=pd.DataFrame(rows, columns=["label", "amount", "note"]),
        summary=[("درآمد فروش", revenue, "money"), ("سود ناخالص", gross, "money"),
                 ("حاشیهٔ سود ناخالص", gross / revenue * 100 if revenue else None, "percent"),
                 ("سود ناخالص پس از ضایعات", gross - lost, "money")],
        notes=list(_FINANCE_NOTES),
    )


def financial_monthly(start, end, today, days) -> Report:
    params = _p(start, end)
    sales = run_query(f"""
        SELECT date(s.sale_date) AS day,
               SUM(si.quantity * si.unit_sale_price) AS revenue,
               SUM(si.quantity * si.unit_cost) AS cost
        FROM SaleItem si JOIN Sale s ON s.sale_id = si.sale_id
        WHERE {SALE_RANGE} GROUP BY date(s.sale_date)
    """, params)
    bought = run_query("""
        SELECT purchase_date AS day, SUM(total_amount) AS purchases FROM Purchase
        WHERE purchase_date BETWEEN :start AND :end GROUP BY purchase_date
    """, params)
    lost = run_query("""
        SELECT date(sa.adjusted_at) AS day,
               SUM(sa.quantity * pit.unit_purchase_price) AS writeoff
        FROM StockAdjustment sa
        JOIN Batch b         ON b.batch_id = sa.batch_id
        JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
        WHERE sa.adjusted_at >= :start AND sa.adjusted_at < date(:end, '+1 day')
        GROUP BY date(sa.adjusted_at)
    """, params)

    numbers = ["revenue", "cost", "purchases", "writeoff"]
    parts = [frame.set_index("day") for frame in (sales, bought, lost) if not frame.empty]
    if parts:
        daily = pd.concat(parts, axis=1)            # outer join on the day
        for column in numbers:
            if column not in daily:
                daily[column] = 0
        daily = daily.fillna(0).reset_index()
        shamsi = daily["day"].map(
            lambda d: jdatetime.date.fromgregorian(date=date.fromisoformat(d)))
        daily["jy"] = shamsi.map(lambda j: j.year)
        daily["jm"] = shamsi.map(lambda j: j.month)
        monthly = (daily.groupby(["jy", "jm"], as_index=False)[numbers].sum()
                   .sort_values(["jy", "jm"]).reset_index(drop=True))
        monthly["month"] = [f"{MONTHS[m - 1]} {fa_digits(y)}"
                            for y, m in zip(monthly["jy"], monthly["jm"])]
        monthly["profit"] = monthly["revenue"] - monthly["cost"]
        monthly["margin"] = _margin(monthly["profit"], monthly["revenue"])
    else:
        monthly = pd.DataFrame(columns=["month", "revenue", "cost", "profit",
                                        "margin", "purchases", "writeoff"])

    revenue, profit = _total(monthly, "revenue"), _total(monthly, "profit")
    return Report(
        key="financial_monthly", title="گزارش مالی ماهانه (ماه شمسی)",
        subtitle=_range_text(start, end),
        columns=[("ماه", "month", "text"), (f"درآمد فروش ({CUR})", "revenue", "money"),
                 (f"بهای تمام‌شده ({CUR})", "cost", "money"),
                 (f"سود ناخالص ({CUR})", "profit", "money"),
                 ("حاشیهٔ سود", "margin", "percent"),
                 (f"خرید ({CUR})", "purchases", "money"),
                 (f"ضایعات ({CUR})", "writeoff", "money")],
        data=monthly,
        summary=[("تعداد ماه‌ها", len(monthly), "int"), ("درآمد فروش", revenue, "money"),
                 ("سود ناخالص", profit, "money"),
                 ("جمع خرید", _total(monthly, "purchases"), "money")],
        notes=list(_FINANCE_NOTES),
        chart={"x": "month", "x_kind": "text", "stacked": False,
               "series": [("درآمد فروش", "revenue"), ("بهای تمام‌شده", "cost"),
                          ("سود ناخالص", "profit")]},
    )


# ---------------------------------------------------------------------------
# Insurance reports
# ---------------------------------------------------------------------------
_INSURANCE_NOTE = (
    "فاکتور ذخیره نمی‌کند که از کدام بیمه استفاده شده است؛ گروه‌بندی بر پایهٔ بیمهٔ فعلیِ "
    "پروندهٔ مشتری است. خودِ سهم بیمه در هر فاکتور دقیق است."
)


def insurance_summary(start, end, today, days) -> Report:
    df = run_query(f"""
        SELECT COALESCE(i.name, 'بدون بیمه / مشتری آزاد') AS insurance,
               COUNT(*) AS invoice_count, SUM(s.total_amount) AS total,
               SUM(s.insurance_total) AS insurance_share, SUM(s.patient_total) AS patient
        FROM Sale s
        LEFT JOIN Customer  c ON c.customer_id  = s.customer_id
        LEFT JOIN Insurance i ON i.insurance_id = c.insurance_id
        WHERE {SALE_RANGE}
        GROUP BY i.insurance_id
        ORDER BY insurance_share DESC
    """, _p(start, end))
    share, total = _total(df, "insurance_share"), _total(df, "total")
    return Report(
        key="insurance_summary", title="خلاصهٔ بیمه‌ها (مطالبات)",
        subtitle=_range_text(start, end),
        columns=[("بیمه", "insurance", "text"), ("تعداد فاکتور", "invoice_count", "int"),
                 (f"جمع فروش ({CUR})", "total", "money"),
                 (f"سهم بیمه ــ مطالبات ({CUR})", "insurance_share", "money"),
                 (f"سهم بیمار ({CUR})", "patient", "money")],
        data=df,
        summary=[("مطالبات از بیمه‌ها", share, "money"), ("جمع فروش", total, "money"),
                 ("سهم بیمه از کل فروش", share / total * 100 if total else None, "percent")],
        notes=[_INSURANCE_NOTE],
    )


def insurance_by_customer(start, end, today, days) -> Report:
    df = run_query(f"""
        SELECT c.first_name || ' ' || c.last_name AS customer, c.national_id,
               i.name AS insurance, COUNT(*) AS invoice_count,
               SUM(s.total_amount) AS total, SUM(s.insurance_total) AS insurance_share,
               SUM(s.patient_total) AS patient
        FROM Sale s
        JOIN Customer c ON c.customer_id = s.customer_id
        LEFT JOIN Insurance i ON i.insurance_id = c.insurance_id
        WHERE {SALE_RANGE}
        GROUP BY s.customer_id
        HAVING SUM(s.insurance_total) > 0
        ORDER BY insurance_share DESC
    """, _p(start, end))
    return Report(
        key="insurance_by_customer", title="سهم بیمه به تفکیک مشتری",
        subtitle=_range_text(start, end),
        columns=[("مشتری", "customer", "text"), ("کد ملی", "national_id", "digits"),
                 ("بیمهٔ فعلی مشتری", "insurance", "text"),
                 ("تعداد فاکتور", "invoice_count", "int"),
                 (f"جمع فروش ({CUR})", "total", "money"),
                 (f"سهم بیمه ({CUR})", "insurance_share", "money"),
                 (f"سهم بیمار ({CUR})", "patient", "money")],
        data=df,
        summary=[("مشتریان دارای سهم بیمه", len(df), "int"),
                 ("جمع سهم بیمه", _total(df, "insurance_share"), "money")],
        notes=[_INSURANCE_NOTE],
    )


# ---------------------------------------------------------------------------
# Registry used by the screen
# needs: "range" = date filter, "asof" = today's state, "expiry" = day window
# ---------------------------------------------------------------------------
BUILDERS = {
    "sales_daily": sales_daily, "sales_by_product": sales_by_product,
    "sales_by_customer": sales_by_customer, "invoice_list": invoice_list,
    "inventory_stock": inventory_stock, "expiry": expiry_report, "writeoffs": writeoffs,
    "purchases_by_supplier": purchases_by_supplier, "purchase_items": purchase_items,
    "financial_summary": financial_summary, "financial_monthly": financial_monthly,
    "insurance_summary": insurance_summary, "insurance_by_customer": insurance_by_customer,
}

REPORT_GROUPS = [
    {"key": "sales", "label": "فروش", "reports": [
        {"key": "sales_daily", "title": "فروش روزانه", "needs": "range",
         "description": "جمع فروش هر روز، به تفکیک سهم بیمار و بیمه."},
        {"key": "sales_by_product", "title": "فروش به تفکیک محصول", "needs": "range",
         "description": "تعداد فروش، درآمد، بهای تمام‌شده و سود هر محصول."},
        {"key": "sales_by_customer", "title": "فروش به تفکیک مشتری", "needs": "range",
         "description": "جمع خرید هر مشتری در بازه."},
        {"key": "invoice_list", "title": "فهرست فاکتورها", "needs": "range",
         "description": "همهٔ فاکتورهای بازه با مبلغ و سهم‌ها."},
    ]},
    {"key": "inventory", "label": "موجودی", "reports": [
        {"key": "inventory_stock", "title": "موجودی و ارزش انبار", "needs": "asof",
         "description": "موجودی قابل‌فروش و منقضی هر محصول و ارزش آن."},
        {"key": "expiry", "title": "سری‌های نزدیک به انقضا و منقضی", "needs": "expiry",
         "description": "سری‌های دارای موجودی که منقضی شده‌اند یا به‌زودی می‌شوند."},
        {"key": "writeoffs", "title": "ضایعات", "needs": "range",
         "description": "موجودی کم‌شده به علت انقضا، آسیب یا گم شدن."},
    ]},
    {"key": "purchases", "label": "خرید", "reports": [
        {"key": "purchases_by_supplier", "title": "خرید به تفکیک تأمین‌کننده", "needs": "range",
         "description": "تعداد و مبلغ خرید از هر تأمین‌کننده."},
        {"key": "purchase_items", "title": "ریز اقلام خرید", "needs": "range",
         "description": "هر قلم خریداری‌شده با سری، انقضا و قیمت."},
    ]},
    {"key": "financial", "label": "مالی", "reports": [
        {"key": "financial_summary", "title": "خلاصهٔ مالی", "needs": "range",
         "description": "درآمد، بهای تمام‌شده، سود ناخالص، ضایعات، مطالبات بیمه و خرید."},
        {"key": "financial_monthly", "title": "گزارش مالی ماهانه (ماه شمسی)", "needs": "range",
         "description": "درآمد، هزینه و سود ناخالص هر ماه شمسی."},
    ]},
    {"key": "insurance", "label": "بیمه", "reports": [
        {"key": "insurance_summary", "title": "خلاصهٔ بیمه‌ها (مطالبات)", "needs": "range",
         "description": "سهم بیمه و بیمار به تفکیک بیمه."},
        {"key": "insurance_by_customer", "title": "سهم بیمه به تفکیک مشتری", "needs": "range",
         "description": "مشتریانی که فاکتورشان سهم بیمه دارد."},
    ]},
]


@_cached
def run_report(report_key: str, start: str, end: str, today: str, days: int) -> Report:
    """Build one report (results are cached for a minute)."""
    return BUILDERS[report_key](start, end, today, days)