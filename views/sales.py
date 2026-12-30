"""فروش و فاکتورها: new sale (FIFO + insurance split) and invoice history."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import config
from core import customers as customers_core
from core import sales as sales_core
from core.db import DatabaseError
from core.formatting import (
    fa_digits, fmt_int, fmt_money, to_gregorian_text, to_jalali_text,
)
from ui.components import (
    add_version, delete_section, empty_state, filter_text, flash, kpi_card,
    page_header, reset_selection, select_table, show_flash, show_table,
)
from ui.invoice import invoice_html
from ui.shamsi import shamsi_date_input

CURRENCY = config.CURRENCY
SELECT_HINT = "انتخاب کنید…"
CART = "sale_cart"          # session key: [{"product_id", "quantity"}, ...]
FREE_CUSTOMER = "مشتری آزاد (بدون ثبت مشخصات)"

# Open the print dialog automatically after saving a new invoice.
# (Optional: add  AUTO_PRINT_NEW_INVOICE = False  to config.py to turn it off.)
AUTO_PRINT = getattr(config, "AUTO_PRINT_NEW_INVOICE", True)


def render() -> None:
    page_header("فروش و فاکتورها",
                "ثبت فروش با انتخاب خودکار سری (FIFO)، محاسبهٔ سهم بیمار و بیمه، و چاپ فاکتور")
    show_flash()
    tab_new, tab_history = st.tabs(["ثبت فروش جدید", "فاکتورها"])
    with tab_new:
        _render_new_sale()
    with tab_history:
        _render_history()


def _cart() -> list:
    return st.session_state.setdefault(CART, [])


# ---------------------------------------------------------------------------
# Printing a saved invoice (used right after saving a new sale)
# ---------------------------------------------------------------------------
def _render_invoice_panel(sale_id: int, auto_print: bool) -> None:
    """Show one saved invoice with a print button. With auto_print=True the
    browser's print dialog opens as soon as the invoice appears."""
    invoices = sales_core.list_sales()
    match = invoices[invoices["sale_id"] == sale_id]
    if match.empty:                                   # the invoice was cancelled
        st.session_state.pop("last_sale_id", None)
        return
    row = match.iloc[0]
    items = sales_core.get_sale_items(sale_id)
    customer_name = row["customer_name"] if pd.notna(row["customer_name"]) else "مشتری آزاد"
    sale = row.to_dict()

    st.markdown(f"**فاکتور شمارهٔ {fa_digits(sale_id)}** — {customer_name}")
    if auto_print:
        st.caption("پنجرهٔ چاپ به‌طور خودکار باز می‌شود. اگر باز نشد یا آن را بستید، "
                   "دکمهٔ «چاپ فاکتور» بالای فاکتور را بزنید.")
    components.html(invoice_html(sale, items, customer_name, True, auto_print),
                    height=640, scrolling=True)
    st.download_button(
        "دانلود فاکتور (HTML)",
        data=invoice_html(sale, items, customer_name, False).encode("utf-8"),
        file_name=f"invoice_{sale_id}.html", mime="text/html",
        icon=":material/download:", key=f"panel_dl_{sale_id}_{int(auto_print)}")


# ---------------------------------------------------------------------------
# New sale
# ---------------------------------------------------------------------------
def _render_new_sale() -> None:
    # A sale was just saved: show its invoice (and print it) before anything else.
    print_id = st.session_state.pop("print_sale_id", None)
    last_id = st.session_state.get("last_sale_id")
    if print_id is not None:
        with st.container(border=True):
            _render_invoice_panel(int(print_id), auto_print=True)
    elif last_id is not None:
        with st.expander(f"آخرین فاکتور ثبت‌شده (شمارهٔ {fa_digits(last_id)}) — چاپ مجدد"):
            _render_invoice_panel(int(last_id), auto_print=False)

    today = date.today()
    customers = customers_core.list_customers()

    # ---- 1) invoice header ----
    st.markdown("**۱) اطلاعات فاکتور**")
    info = {int(r["customer_id"]): r for r in customers.to_dict("records")}

    def customer_label(customer_id) -> str:
        if customer_id is None:
            return FREE_CUSTOMER
        r = info[customer_id]
        text = f"{r['first_name']} {r['last_name']}"
        if pd.notna(r["national_id"]) and r["national_id"]:
            text += f" — {fa_digits(r['national_id'])}"
        if pd.notna(r["insurance_name"]):
            text += f" — بیمه: {r['insurance_name']}"
        return text

    customer_id = st.selectbox("مشتری", [None] + list(info), index=0,
                               format_func=customer_label, key="sale_customer")
    sale_date = shamsi_date_input("تاریخ فروش (شمسی) *", key="sale_date",
                                  default=today, max_date=today)

    insurance_id, insurance_name = None, None
    if customer_id is not None and pd.notna(info[customer_id]["insurance_id"]):
        insurance_id = int(info[customer_id]["insurance_id"])
        insurance_name = info[customer_id]["insurance_name"]

    col_rx, col_insurance = st.columns(2)
    has_prescription = col_rx.checkbox("نسخه دارد", key="sale_rx")
    apply_insurance, coverage = False, None
    if insurance_id is not None:
        apply_insurance = col_insurance.checkbox(
            f"اعمال بیمه ({insurance_name})", value=True,
            key=f"sale_apply_insurance_{customer_id}")
        if apply_insurance:
            coverage = sales_core.get_coverage_map(insurance_id)
    elif customer_id is None:
        col_insurance.caption("بدون مشتری ثبت‌شده، بیمه اعمال نمی‌شود.")
    else:
        col_insurance.caption("این مشتری بیمه ندارد؛ کل مبلغ را بیمار می‌پردازد.")

    available = sales_core.list_available_batches(sale_date.isoformat())

    # ---- 2) add a product ----
    st.markdown("**۲) افزودن محصول**")
    _render_add_line(available)

    # ---- 3) invoice lines and save ----
    st.markdown("**۳) اقلام فاکتور**")
    _render_cart(available, coverage, has_prescription, customer_id, sale_date,
                 apply_insurance)


def _render_add_line(available: pd.DataFrame) -> None:
    if available.empty:
        empty_state("در این تاریخ هیچ محصولی موجودی قابل‌فروش ندارد "
                    "(سری‌های منقضی‌شده یا دریافت‌نشده در نظر گرفته نمی‌شوند).")
        return

    cart = _cart()
    in_cart = {line["product_id"]: line["quantity"] for line in cart}
    products = (
        available.groupby("product_id", sort=False)
        .agg(drug_name=("drug_name", "first"), brand_name=("brand_name", "first"),
             dosage=("dosage", "first"), dosage_form=("dosage_form", "first"),
             manufacturer_name=("manufacturer_name", "first"),
             requires_prescription=("requires_prescription", "first"),
             stock=("current_stock", "sum"), first_price=("unit_sale_price", "first"))
        .reset_index()
        .sort_values(["drug_name", "brand_name"], na_position="last")
    )
    labels, stocks = {}, {}
    for r in products.to_dict("records"):
        product_id = int(r["product_id"])
        rx = " — نسخه‌ای" if r["requires_prescription"] else ""
        labels[product_id] = (f"{sales_core.product_label(r)} — موجودی {fmt_int(r['stock'])}"
                              f" — قیمت {fmt_int(r['first_price'])}{rx}")
        stocks[product_id] = int(r["stock"])

    prefix = f"sale_line_{add_version('sale_line')}"
    with st.container(border=True):
        product_id = st.selectbox("محصول *", list(labels), index=None,
                                  format_func=labels.get, placeholder=SELECT_HINT,
                                  key=f"{prefix}_product")
        remaining = 0 if product_id is None else stocks[product_id] - in_cart.get(product_id, 0)
        quantity = st.number_input(
            "تعداد *", min_value=1, max_value=remaining if remaining >= 1 else None,
            step=1, value=None, disabled=product_id is None or remaining < 1,
            key=f"{prefix}_qty_{product_id}")
        if product_id is not None and remaining < 1:
            st.info("کل موجودی این محصول در فاکتور آمده است.", icon=":material/info:")

        if st.button("افزودن به فاکتور", icon=":material/add:", key=f"{prefix}_add"):
            if product_id is None or quantity is None:
                st.error("محصول و تعداد را وارد کنید.", icon=":material/error:")
            else:
                existing = next((l for l in cart if l["product_id"] == product_id), None)
                if existing:
                    existing["quantity"] += int(quantity)
                else:
                    cart.append({"product_id": int(product_id), "quantity": int(quantity)})
                st.session_state["sale_line_add_ver"] = add_version("sale_line") + 1
                st.rerun()


def _render_cart(available: pd.DataFrame, coverage, has_prescription: bool,
                 customer_id, sale_date: date, apply_insurance: bool) -> None:
    cart = _cart()
    if not cart:
        empty_state("هنوز محصولی به فاکتور اضافه نشده است.")
        return

    plan = sales_core.plan_sale(available, cart, coverage, has_prescription)
    lines = plan["lines"]

    if lines:
        show_table(pd.DataFrame({
            "ردیف": [fa_digits(i) for i in range(1, len(lines) + 1)],
            "محصول": [l["label"] for l in lines],
            "شماره سری": [l["batch_number"] for l in lines],
            "انقضا (میلادی)": [to_gregorian_text(l["expiry_date"]) for l in lines],
            "انقضا (شمسی)": [to_jalali_text(l["expiry_date"]) for l in lines],
            "تعداد": [fmt_int(l["quantity"]) for l in lines],
            f"قیمت واحد ({CURRENCY})": [fmt_int(l["unit_price"]) for l in lines],
            f"جمع ({CURRENCY})": [fmt_int(l["line_total"]) for l in lines],
            "سهم بیمه": [fmt_int(l["insurance_share"]) for l in lines],
            "سهم بیمار": [fmt_int(l["patient_share"]) for l in lines],
        }))
        st.caption("هر ردیف یک سری ساخت است. اگر تعداد یک محصول از یک سری بیشتر باشد، "
                   "به‌ترتیب ورود (FIFO) از چند سری برداشته می‌شود.")

    total = sum(l["line_total"] for l in lines)
    insurance = sum(l["insurance_share"] for l in lines)
    patient = sum(l["patient_share"] for l in lines)
    cols = st.columns(3)
    for col, card in zip(cols, [
        dict(label="جمع کل فاکتور", value=fmt_int(total), unit=CURRENCY, icon="🧾",
             hint=f"{fmt_int(len(lines))} ردیف از {fmt_int(len(cart))} محصول"),
        dict(label="سهم بیمه", value=fmt_int(insurance), unit=CURRENCY, icon="🛡️",
             hint="درصد پوشش دارو × مبلغ ردیف (رو به پایین گرد می‌شود)"
             if config.INSURANCE_SHARE_ROUNDING == "down" else "درصد پوشش دارو × مبلغ ردیف"),
        dict(label="مبلغ قابل پرداخت بیمار", value=fmt_int(patient), unit=CURRENCY,
             icon="💳", hint="جمع کل منهای سهم بیمه"),
    ]):
        with col:
            kpi_card(**card)

    for message in plan["errors"]:
        st.error(message, icon=":material/error:")
    for message in plan["warnings"]:
        st.warning(message, icon=":material/warning:")

    # remove one product
    names = {l["product_id"]: l["label"] for l in lines}
    remove_labels = {int(l["product_id"]): names.get(int(l["product_id"]),
                     f"محصول شمارهٔ {fa_digits(l['product_id'])}") for l in cart}
    col_pick, col_remove, col_clear, col_save = st.columns([3, 1, 1, 2], vertical_alignment="bottom")
    remove_id = col_pick.selectbox("حذف یک محصول از فاکتور", list(remove_labels),
                                   index=None, format_func=remove_labels.get,
                                   placeholder=SELECT_HINT, key=f"sale_remove_{len(cart)}")
    if col_remove.button("حذف", icon=":material/delete:", disabled=remove_id is None):
        cart[:] = [l for l in cart if l["product_id"] != remove_id]
        st.rerun()
    if col_clear.button("خالی کردن", icon=":material/delete_sweep:"):
        cart.clear()
        st.rerun()

    can_save = bool(lines) and not plan["errors"]
    if col_save.button("ثبت فروش", type="primary", icon=":material/point_of_sale:",
                       disabled=not can_save):
        _save_sale(customer_id, sale_date, has_prescription, apply_insurance, cart)


def _save_sale(customer_id, sale_date: date, has_prescription: bool,
               apply_insurance: bool, cart: list) -> None:
    try:
        sale_id, total, patient, insurance = sales_core.create_sale(
            customer_id, sale_date, has_prescription, apply_insurance, cart)
    except DatabaseError as exc:
        st.error(str(exc), icon=":material/error:")
        return
    message = (f"فاکتور شمارهٔ {fa_digits(sale_id)} ثبت شد — جمع کل: {fmt_money(total)} — "
               f"سهم بیمه: {fmt_money(insurance)} — مبلغ قابل پرداخت بیمار: {fmt_money(patient)}.")
    if AUTO_PRINT:
        message += " پنجرهٔ چاپ فاکتور باز می‌شود."
        st.session_state["print_sale_id"] = int(sale_id)     # printed once, right after the rerun
    flash(message)
    st.session_state["last_sale_id"] = int(sale_id)          # stays available for re-printing
    cart.clear()
    st.session_state["sale_line_add_ver"] = add_version("sale_line") + 1
    st.session_state.pop("sale_customer", None)
    st.session_state.pop("sale_rx", None)
    st.rerun()


# ---------------------------------------------------------------------------
# Invoice history
# ---------------------------------------------------------------------------
def _render_history() -> None:
    invoices = sales_core.list_sales()
    if invoices.empty:
        empty_state("هنوز فاکتوری ثبت نشده است.")
        return

    invoices = invoices.assign(
        customer_name=invoices["customer_name"].fillna("مشتری آزاد"),
        sale_id_text=invoices["sale_id"].astype(str))

    query = st.text_input("جستجو", key="sh_q", placeholder="شمارهٔ فاکتور یا نام مشتری…")
    with st.expander("فیلتر بر اساس تاریخ فروش (شمسی)"):
        start = shamsi_date_input("از تاریخ", key="sh_start", optional=True)
        end = shamsi_date_input("تا تاریخ", key="sh_end", optional=True)
        if start and end and start > end:
            st.warning("«از تاریخ» دیرتر از «تا تاریخ» است؛ نتیجه‌ای نمایش داده نمی‌شود.")

    view = filter_text(invoices, query, ["sale_id_text", "customer_name"]).copy()
    view["_day"] = pd.to_datetime(view["sale_date"]).dt.date
    if start:
        view = view[view["_day"] >= start]
    if end:
        view = view[view["_day"] <= end]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("فاکتوری با این فیلترها پیدا نشد.")
        return

    table = pd.DataFrame({
        "شماره": view["sale_id"].map(fa_digits),
        "تاریخ میلادی": view["sale_date"].map(lambda v: to_gregorian_text(v, True)),
        "تاریخ شمسی": view["sale_date"].map(lambda v: to_jalali_text(v, True)),
        "مشتری": view["customer_name"],
        "نسخه": view["has_prescription"].map({1: "دارد", 0: "ندارد"}),
        "تعداد ردیف": view["item_count"].map(fmt_int),
        f"مبلغ کل ({CURRENCY})": view["total_amount"].map(fmt_int),
        "سهم بیمار": view["patient_total"].map(fmt_int),
        "سهم بیمه": view["insurance_total"].map(fmt_int),
    })
    st.caption(f"{fmt_int(len(view))} فاکتور از {fmt_int(len(invoices))} — "
               f"جمع فروش: {fmt_money(view['total_amount'].sum())} — "
               "برای دیدن جزئیات و چاپ، روی یک ردیف کلیک کنید.")
    selected = select_table(table, key="sale", ids=view["sale_id"].tolist(), height=360)
    if selected is not None:
        _render_sale_detail(view.iloc[selected])


def _render_sale_detail(row) -> None:
    sale_id = int(row["sale_id"])
    items = sales_core.get_sale_items(sale_id)
    prefix = f"sale_view_{sale_id}"

    with st.container(border=True):
        st.markdown(
            f"**فاکتور شمارهٔ {fa_digits(sale_id)}** — {row['customer_name']} — "
            f"{to_gregorian_text(row['sale_date'], True)} | {to_jalali_text(row['sale_date'], True)}")

        if items.empty:
            empty_state("این فاکتور ردیفی ندارد.")
        else:
            profit = int(((items["unit_sale_price"] - items["unit_cost"]) * items["quantity"]).sum())
            show_table(pd.DataFrame({
                "محصول": [sales_core.product_label(r) for r in items.to_dict("records")],
                "شماره سری": items["batch_number"],
                "انقضا (میلادی)": items["expiry_date"].map(to_gregorian_text),
                "انقضا (شمسی)": items["expiry_date"].map(to_jalali_text),
                "تعداد": items["quantity"].map(fmt_int),
                f"قیمت واحد ({CURRENCY})": items["unit_sale_price"].map(fmt_int),
                f"جمع ({CURRENCY})": (items["quantity"] * items["unit_sale_price"]).map(fmt_int),
                "سهم بیمه": items["insurance_share"].map(fmt_int),
                "سهم بیمار": items["patient_share"].map(fmt_int),
                f"قیمت خرید واحد ({CURRENCY})": items["unit_cost"].map(fmt_int),
            }))
            st.caption(f"جمع کل: {fmt_money(row['total_amount'])} — "
                       f"سهم بیمه: {fmt_money(row['insurance_total'])} — "
                       f"سهم بیمار: {fmt_money(row['patient_total'])} — "
                       f"سود ناخالص (فروش منهای قیمت خرید): {fmt_money(profit)}")

            sale = row.to_dict()
            page = invoice_html(sale, items, row["customer_name"])
            with st.expander("نمای چاپ فاکتور"):
                components.html(page, height=640, scrolling=True)
            st.download_button(
                "دانلود فاکتور (HTML)", data=invoice_html(sale, items, row["customer_name"], False).encode("utf-8"),
                file_name=f"invoice_{sale_id}.html", mime="text/html",
                icon=":material/download:", key=f"{prefix}_download")

        if config.ALLOW_DELETE_SALE:
            st.caption("حذف فاکتور آن را کاملاً پاک می‌کند و موجودی سری‌ها را برمی‌گرداند. "
                       "فقط برای فاکتور اشتباه استفاده کنید.")
            delete_section("فاکتور", [], prefix,
                           lambda: sales_core.delete_sale(sale_id), "sale")