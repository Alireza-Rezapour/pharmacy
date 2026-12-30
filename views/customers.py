"""مشتریان و بیمه‌ها: customers (add / edit / delete) and an insurance overview."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from core import catalog, customers as customers_core
from core.formatting import (
    fa_digits, fmt_int, fmt_money, to_gregorian_text, to_jalali_text,
)
from ui.components import (
    add_version, delete_section, empty_state, filter_text, page_header,
    run_action, select_table, show_flash, show_table,
)

ALL = "همه"
NO_INSURANCE = "بدون بیمه"
CURRENCY = config.CURRENCY


def render() -> None:
    page_header("مشتریان و بیمه‌ها",
                "مدیریت مشتریان، بیمهٔ هر مشتری، سابقهٔ خرید و مرور بیمه‌ها")
    show_flash()
    tab_customers, tab_insurances = st.tabs(["مشتریان", "بیمه‌ها"])
    with tab_customers:
        _render_customers()
    with tab_insurances:
        _render_insurances()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _text(row, column: str) -> str:
    return "" if row is None or pd.isna(row[column]) else str(row[column])


def _percent(value) -> str:
    return "—" if pd.isna(value) else f"{fa_digits(f'{value:g}')}٪"


def _sales_table(sales: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "شماره فاکتور": sales["sale_id"].map(fa_digits),
        "تاریخ میلادی": sales["sale_date"].map(lambda v: to_gregorian_text(v, True)),
        "تاریخ شمسی": sales["sale_date"].map(lambda v: to_jalali_text(v, True)),
        "نسخه": sales["has_prescription"].map({1: "دارد", 0: "ندارد"}),
        f"مبلغ کل ({CURRENCY})": sales["total_amount"].map(fmt_int),
        "سهم بیمار": sales["patient_total"].map(fmt_int),
        "سهم بیمه": sales["insurance_total"].map(fmt_int),
    })


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
def _render_customers() -> None:
    customers = customers_core.list_customers()
    insurances = catalog.list_insurances()

    customers = customers.assign(
        full_name=customers["first_name"] + " " + customers["last_name"])

    col_query, col_insurance = st.columns([2, 1])
    query = col_query.text_input(
        "جستجو", key="cust_q", placeholder="نام، کد ملی، تلفن، بیمه…")
    insurance_filter = col_insurance.selectbox(
        "بیمه", [ALL, NO_INSURANCE] + sorted(insurances["name"].tolist()),
        key="cust_insurance")

    _render_customer_add(insurances)

    view = filter_text(customers, query, ["full_name", "national_id", "phone",
                                          "insurance_name"])
    if insurance_filter == NO_INSURANCE:
        view = view[view["insurance_id"].isna()]
    elif insurance_filter != ALL:
        view = view[view["insurance_name"] == insurance_filter]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("مشتری‌ای با این فیلترها پیدا نشد." if len(customers)
                    else "هنوز مشتری‌ای ثبت نشده است.")
        return

    table = pd.DataFrame({
        "شناسه": view["customer_id"].map(fa_digits),
        "نام": view["first_name"],
        "نام خانوادگی": view["last_name"],
        "کد ملی": view["national_id"].map(lambda v: "—" if pd.isna(v) else fa_digits(v)),
        "تلفن": view["phone"].map(lambda v: "—" if pd.isna(v) else fa_digits(v)),
        "بیمه": view["insurance_name"].fillna(NO_INSURANCE),
        "تعداد فاکتورها": view["sale_count"].map(fmt_int),
        f"جمع خرید ({CURRENCY})": view["sale_total"].map(fmt_int),
    })
    st.caption(f"{fmt_int(len(view))} مشتری از {fmt_int(len(customers))} — "
               "برای ویرایش، سابقهٔ خرید یا حذف، روی یک ردیف کلیک کنید.")
    selected = select_table(table, key="customer", ids=view["customer_id"].tolist(),
                            height=380)
    if selected is not None:
        _render_customer_edit(view.iloc[selected], insurances)


def _customer_fields(prefix: str, insurances: pd.DataFrame, row=None) -> dict:
    ids = [None] + insurances["insurance_id"].tolist()
    names = dict(zip(insurances["insurance_id"].tolist(), insurances["name"].tolist()))
    current = None if row is None or pd.isna(row["insurance_id"]) else int(row["insurance_id"])

    col_first, col_last = st.columns(2)
    first_name = col_first.text_input("نام *", value=_text(row, "first_name"),
                                      key=f"{prefix}_first")
    last_name = col_last.text_input("نام خانوادگی *", value=_text(row, "last_name"),
                                    key=f"{prefix}_last")
    col_nid, col_phone = st.columns(2)
    national_id = col_nid.text_input("کد ملی (۱۰ رقم)", value=_text(row, "national_id"),
                                     key=f"{prefix}_nid")
    phone = col_phone.text_input("تلفن", value=_text(row, "phone"),
                                 key=f"{prefix}_phone")
    insurance_id = st.selectbox(
        "بیمه", ids, index=ids.index(current),
        format_func=lambda i: NO_INSURANCE if i is None else names[i],
        key=f"{prefix}_insurance")
    return {"first_name": first_name, "last_name": last_name,
            "national_id": national_id, "phone": phone, "insurance_id": insurance_id}


def _render_customer_add(insurances: pd.DataFrame) -> None:
    prefix = f"customer_add_{add_version('customer')}"
    with st.expander("➕ افزودن مشتری جدید"):
        with st.form(f"{prefix}_form"):
            values = _customer_fields(prefix, insurances)
            submitted = st.form_submit_button("افزودن", type="primary")
        if submitted:
            run_action(lambda: customers_core.create_customer(**values),
                       "مشتری جدید ثبت شد.", "customer")


def _render_customer_edit(row, insurances: pd.DataFrame) -> None:
    customer_id = int(row["customer_id"])
    prefix = f"customer_edit_{customer_id}"
    with st.container(border=True):
        st.markdown(f"**ویرایش مشتری: {row['first_name']} {row['last_name']}**")
        with st.form(f"{prefix}_form"):
            values = _customer_fields(prefix, insurances, row)
            submitted = st.form_submit_button("ذخیرهٔ تغییرات", type="primary")
        if submitted:
            run_action(lambda: customers_core.update_customer(customer_id, **values),
                       "مشتری ویرایش شد.", "customer")

        sales = customers_core.list_customer_sales(customer_id)
        with st.expander(f"سابقهٔ خرید این مشتری ({fmt_int(len(sales))} فاکتور)"):
            if sales.empty:
                empty_state("برای این مشتری هنوز فاکتوری ثبت نشده است.")
            else:
                show_table(_sales_table(sales))
                st.caption(f"جمع کل خرید: {fmt_money(sales['total_amount'].sum())} — "
                           f"سهم بیمار: {fmt_money(sales['patient_total'].sum())} — "
                           f"سهم بیمه: {fmt_money(sales['insurance_total'].sum())}")

        delete_section("مشتری", [("فاکتور فروش", int(row["sale_count"]))], prefix,
                       lambda: customers_core.delete_customer(customer_id), "customer")


# ---------------------------------------------------------------------------
# Insurance overview
# ---------------------------------------------------------------------------
def _render_insurances() -> None:
    overview = customers_core.list_insurance_overview()
    st.caption("افزودن یا ویرایش بیمه: «اطلاعات پایه > بیمه‌ها» — "
               "تعیین درصد پوشش دارو: «داروها و محصولات > پوشش بیمه‌ای» — "
               "تعیین بیمهٔ هر مشتری: تب «مشتریان».")
    if overview.empty:
        empty_state("هنوز بیمه‌ای ثبت نشده است. از «اطلاعات پایه > بیمه‌ها» بیمه اضافه کنید.")
        return

    table = pd.DataFrame({
        "شناسه": overview["insurance_id"].map(fa_digits),
        "بیمه": overview["name"],
        "تعداد مشتریان": overview["customer_count"].map(fmt_int),
        "تعداد داروهای تحت پوشش": overview["drug_count"].map(fmt_int),
        "میانگین درصد پوشش": overview["avg_coverage"].map(
            lambda v: "—" if pd.isna(v) else f"{fa_digits(f'{v:.1f}')}٪"),
    })
    st.caption("برای دیدن مشتریان و داروهای تحت پوشش یک بیمه، روی ردیف آن کلیک کنید.")
    selected = select_table(table, key="insov", ids=overview["insurance_id"].tolist())
    if selected is None:
        return

    row = overview.iloc[selected]
    insurance_id = int(row["insurance_id"])
    with st.container(border=True):
        st.markdown(f"**بیمه: {row['name']}**")

        st.markdown("مشتریان این بیمه")
        people = customers_core.list_insurance_customers(insurance_id)
        if people.empty:
            empty_state("هیچ مشتری‌ای با این بیمه ثبت نشده است.")
        else:
            show_table(pd.DataFrame({
                "شناسه": people["customer_id"].map(fa_digits),
                "نام": people["first_name"],
                "نام خانوادگی": people["last_name"],
                "کد ملی": people["national_id"].map(lambda v: "—" if pd.isna(v) else fa_digits(v)),
                "تلفن": people["phone"].map(lambda v: "—" if pd.isna(v) else fa_digits(v)),
            }), height=260)

        st.markdown("داروهای تحت پوشش")
        covered = customers_core.list_insurance_coverage(insurance_id)
        if covered.empty:
            empty_state("برای این بیمه هنوز پوشش دارویی ثبت نشده است.")
        else:
            show_table(pd.DataFrame({
                "دارو": covered["drug_name"],
                "دسته‌بندی": covered["category_name"],
                "درصد پوشش بیمه": covered["coverage_percent"].map(_percent),
                "سهم بیمار": (100 - covered["coverage_percent"]).map(_percent),
            }), height=300)