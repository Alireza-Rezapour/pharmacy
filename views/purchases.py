"""خرید و تأمین‌کنندگان: new purchase, purchase history, suppliers."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

import config
from core import catalog, purchasing
from core.db import DatabaseError
from core.formatting import (
    fa_digits, fmt_int, fmt_money, to_gregorian_text, to_jalali_text,
)
from ui.components import (
    add_version, delete_section, empty_state, flash, page_header,
    reset_selection, select_table, show_flash, show_table,
)
from ui.crud import render_entity
from ui.shamsi import shamsi_date_input

ALL = "همه"
SELECT_HINT = "انتخاب کنید…"
CART = "po_cart"          # session key: lines of the purchase being built
CURRENCY = config.CURRENCY

SUPPLIER_SPEC = {
    "key": "supplier", "singular": "تأمین‌کننده",
    "empty": "هنوز تأمین‌کننده‌ای ثبت نشده است.",
    "id_col": "supplier_id", "load": purchasing.list_suppliers,
    "columns": [
        ("شناسه", "supplier_id", "id"), ("نام", "name", None),
        ("تلفن", "phone", None), ("ایمیل", "email", None),
        ("آدرس", "address", None), ("تعداد خریدها", "purchase_count", "int"),
        (f"جمع خریدها ({CURRENCY})", "purchase_total", "int"),
    ],
    "fields": [("name", "نام", True, "text"), ("phone", "تلفن", False, "text"),
               ("email", "ایمیل", False, "text"), ("address", "آدرس", False, "area")],
    "search": ["name", "phone", "email", "address"],
    "create": purchasing.create_supplier,
    "update": purchasing.update_supplier,
    "delete": purchasing.delete_supplier,
    "usage": [("purchase_count", "خرید")],
}


def render() -> None:
    page_header("خرید و تأمین‌کنندگان",
                "ثبت خرید، ورود کالا به انبار (سری‌های ساخت) و مدیریت تأمین‌کنندگان")
    show_flash()
    tab_new, tab_history, tab_suppliers = st.tabs(
        ["ثبت خرید جدید", "تاریخچهٔ خریدها", "تأمین‌کنندگان"]
    )
    with tab_new:
        _render_new_purchase()
    with tab_history:
        _render_history()
    with tab_suppliers:
        render_entity(SUPPLIER_SPEC)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _product_label(drug, brand, dosage, form, manufacturer) -> str:
    brand_text = f" ({brand})" if pd.notna(brand) and brand else ""
    return f"{drug}{brand_text} — {dosage} {form} — {manufacturer}"


def _product_labels(products: pd.DataFrame) -> dict:
    return {
        int(r["product_id"]): _product_label(
            r["drug_name"], r["brand_name"], r["dosage"], r["dosage_form"],
            r["manufacturer_name"])
        for r in products.to_dict("records")
    }


def _cart() -> list:
    return st.session_state.setdefault(CART, [])


# ---------------------------------------------------------------------------
# New purchase
# ---------------------------------------------------------------------------
def _render_new_purchase() -> None:
    today = date.today()
    suppliers = purchasing.list_suppliers()
    products = catalog.list_products(today.isoformat())

    if suppliers.empty:
        empty_state("ابتدا در تب «تأمین‌کنندگان» دست‌کم یک تأمین‌کننده ثبت کنید.")
        return
    if products.empty:
        empty_state("ابتدا در بخش «داروها و محصولات» دست‌کم یک محصول ثبت کنید.")
        return

    # ---- 1) invoice header ----
    st.markdown("**۱) اطلاعات فاکتور خرید**")
    supplier_labels = dict(zip(suppliers["supplier_id"].tolist(),
                               suppliers["name"].tolist()))
    supplier_id = st.selectbox(
        "تأمین‌کننده *", list(supplier_labels), index=None,
        format_func=supplier_labels.get, placeholder=SELECT_HINT, key="po_supplier")
    purchase_date = shamsi_date_input(
        "تاریخ خرید و دریافت کالا (شمسی) *", key="po_date",
        default=today, max_date=today)

    # ---- 2) add a line ----
    st.markdown("**۲) افزودن قلم به فاکتور**")
    _render_line_form(products, purchase_date)

    # ---- 3) cart + save ----
    st.markdown("**۳) اقلام فاکتور**")
    _render_cart(supplier_id, purchase_date)


def _render_line_form(products: pd.DataFrame, purchase_date: date) -> None:
    prefix = f"po_line_{add_version('po_line')}"
    labels = _product_labels(products)

    with st.container(border=True):
        product_id = st.selectbox(
            "محصول *", list(labels), index=None, format_func=labels.get,
            placeholder=SELECT_HINT, key=f"{prefix}_product")
        col1, col2, col3 = st.columns(3)
        quantity = col1.number_input("تعداد *", min_value=1, step=1, value=None,
                                     key=f"{prefix}_quantity")
        buy_price = col2.number_input(f"قیمت خرید هر واحد ({CURRENCY}) *",
                                      min_value=0, step=1000, value=None,
                                      key=f"{prefix}_buy")
        sell_price = col3.number_input(f"قیمت فروش هر واحد ({CURRENCY}) *",
                                       min_value=0, step=1000, value=None,
                                       key=f"{prefix}_sell")
        col4, col5 = st.columns(2)
        batch_number = col4.text_input("شماره سری ساخت *", key=f"{prefix}_batch")
        # The expiry date stays Gregorian (it is printed on the package that way).
        # The purchase date is part of the key so the field resets if it changes.
        expiry = col5.date_input(
            "تاریخ انقضا (میلادی) *", value=None,
            min_value=purchase_date + timedelta(days=1),
            key=f"{prefix}_expiry_{purchase_date.isoformat()}")
        if expiry:
            col5.caption(f"معادل شمسی: {to_jalali_text(expiry)}")

        if buy_price is not None and sell_price is not None and sell_price < buy_price:
            st.warning("قیمت فروش از قیمت خرید کمتر است. اگر عمدی است ادامه دهید.",
                       icon=":material/warning:")

        if st.button("افزودن به فاکتور", icon=":material/add:", key=f"{prefix}_add"):
            _add_line(product_id, quantity, buy_price, sell_price,
                      batch_number, expiry)


def _add_line(product_id, quantity, buy_price, sell_price, batch_number, expiry) -> None:
    batch = " ".join(str(batch_number or "").split())
    if (product_id is None or quantity is None or buy_price is None
            or sell_price is None or not batch or expiry is None):
        st.error("همهٔ فیلدهای ستاره‌دار را پر کنید.", icon=":material/error:")
        return
    cart = _cart()
    if any(l["product_id"] == product_id and l["batch_number"].lower() == batch.lower()
           for l in cart):
        st.error("این شمارهٔ سری برای این محصول قبلاً در همین فاکتور آمده است.",
                 icon=":material/error:")
        return
    try:
        already = purchasing.batch_exists(product_id, batch)
    except DatabaseError as exc:
        st.error(str(exc), icon=":material/error:")
        return
    if already:
        st.error("این شمارهٔ سری برای این محصول قبلاً در پایگاه‌داده ثبت شده است.",
                 icon=":material/error:")
        return

    seq = st.session_state.get("po_line_seq", 0) + 1
    st.session_state["po_line_seq"] = seq
    cart.append({
        "line_id": seq, "product_id": int(product_id), "quantity": int(quantity),
        "unit_purchase_price": int(buy_price), "unit_sale_price": int(sell_price),
        "batch_number": batch, "expiry_date": expiry,
    })
    st.session_state["po_line_add_ver"] = add_version("po_line") + 1  # empties the fields
    st.rerun()


def _render_cart(supplier_id, purchase_date: date) -> None:
    cart = _cart()
    if not cart:
        empty_state("هنوز قلمی به فاکتور اضافه نشده است.")
        return

    labels = _product_labels(catalog.list_products(date.today().isoformat()))
    table = pd.DataFrame({
        "ردیف": [fa_digits(i) for i in range(1, len(cart) + 1)],
        "محصول": [labels.get(l["product_id"], "—") for l in cart],
        "تعداد": [fmt_int(l["quantity"]) for l in cart],
        f"قیمت خرید واحد ({CURRENCY})": [fmt_int(l["unit_purchase_price"]) for l in cart],
        f"قیمت فروش واحد ({CURRENCY})": [fmt_int(l["unit_sale_price"]) for l in cart],
        f"جمع خرید ({CURRENCY})": [fmt_int(l["quantity"] * l["unit_purchase_price"]) for l in cart],
        "شماره سری": [l["batch_number"] for l in cart],
        "انقضا (میلادی)": [to_gregorian_text(l["expiry_date"]) for l in cart],
        "انقضا (شمسی)": [to_jalali_text(l["expiry_date"]) for l in cart],
    })
    selected = select_table(table, key="cart", ids=[l["line_id"] for l in cart])
    st.caption("برای حذف یک قلم، روی ردیف آن کلیک کنید.")

    total = sum(l["quantity"] * l["unit_purchase_price"] for l in cart)
    st.markdown(f"**جمع کل فاکتور: {fmt_money(total)}** — "
                f"{fmt_int(len(cart))} قلم (هر قلم یک سری ساخت جدید در انبار می‌سازد)")

    col_remove, col_clear, col_save = st.columns(3)
    if col_remove.button("حذف ردیف انتخاب‌شده", icon=":material/delete:",
                         disabled=selected is None):
        del cart[selected]
        reset_selection("cart")
        st.rerun()
    if col_clear.button("خالی کردن فاکتور", icon=":material/delete_sweep:"):
        cart.clear()
        reset_selection("cart")
        st.rerun()

    if supplier_id is None:
        st.info("برای ثبت نهایی، تأمین‌کننده را انتخاب کنید.", icon=":material/info:")
    if col_save.button("ثبت خرید و ورود به انبار", type="primary",
                       icon=":material/inventory:", disabled=supplier_id is None):
        _save_purchase(supplier_id, purchase_date, cart)


def _save_purchase(supplier_id, purchase_date: date, cart: list) -> None:
    try:
        purchase_id, total = purchasing.create_purchase(
            int(supplier_id), purchase_date, cart)
    except DatabaseError as exc:
        st.error(str(exc), icon=":material/error:")
        return
    count = len(cart)
    flash(f"خرید شمارهٔ {fa_digits(purchase_id)} با مبلغ {fmt_money(total)} ثبت شد "
          f"و {fmt_int(count)} سری ساخت به موجودی انبار اضافه شد.")
    cart.clear()
    reset_selection("cart")
    st.session_state["po_line_add_ver"] = add_version("po_line") + 1
    st.session_state.pop("po_supplier", None)
    st.rerun()


# ---------------------------------------------------------------------------
# Purchase history
# ---------------------------------------------------------------------------
def _render_history() -> None:
    purchases = purchasing.list_purchases()
    if purchases.empty:
        empty_state("هنوز خریدی ثبت نشده است.")
        return

    supplier = st.selectbox(
        "تأمین‌کننده", [ALL] + sorted(purchases["supplier_name"].unique().tolist()),
        key="ph_supplier")
    with st.expander("فیلتر بر اساس تاریخ خرید (شمسی)"):
        start = shamsi_date_input("از تاریخ", key="ph_start", optional=True)
        end = shamsi_date_input("تا تاریخ", key="ph_end", optional=True)
        if start and end and start > end:
            st.warning("«از تاریخ» دیرتر از «تا تاریخ» است؛ نتیجه‌ای نمایش داده نمی‌شود.")

    view = purchases.copy()
    if supplier != ALL:
        view = view[view["supplier_name"] == supplier]
    view["_day"] = pd.to_datetime(view["purchase_date"]).dt.date
    if start:
        view = view[view["_day"] >= start]
    if end:
        view = view[view["_day"] <= end]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("خریدی با این فیلترها پیدا نشد.")
        return

    table = pd.DataFrame({
        "شناسه": view["purchase_id"].map(fa_digits),
        "تاریخ میلادی": view["purchase_date"].map(to_gregorian_text),
        "تاریخ شمسی": view["purchase_date"].map(to_jalali_text),
        "تأمین‌کننده": view["supplier_name"],
        "تعداد اقلام": view["item_count"].map(fmt_int),
        f"مبلغ کل ({CURRENCY})": view["total_amount"].map(fmt_int),
    })
    st.caption(f"{fmt_int(len(view))} خرید از {fmt_int(len(purchases))} — "
               f"جمع مبلغ: {fmt_money(view['total_amount'].sum())} — "
               "برای دیدن جزئیات، روی یک ردیف کلیک کنید.")
    selected = select_table(table, key="purchase", ids=view["purchase_id"].tolist(),
                            height=340)
    if selected is not None:
        _render_purchase_detail(view.iloc[selected])


def _render_purchase_detail(row) -> None:
    purchase_id = int(row["purchase_id"])
    items = purchasing.get_purchase_items(purchase_id)
    prefix = f"purchase_view_{purchase_id}"

    with st.container(border=True):
        st.markdown(
            f"**خرید شمارهٔ {fa_digits(purchase_id)}** — {row['supplier_name']} — "
            f"{to_gregorian_text(row['purchase_date'])} | {to_jalali_text(row['purchase_date'])}")
        if items.empty:
            empty_state("این خرید قلمی ندارد.")
        else:
            show_table(pd.DataFrame({
                "محصول": [_product_label(r["drug_name"], r["brand_name"], r["dosage"],
                                         r["dosage_form"], r["manufacturer_name"])
                          for r in items.to_dict("records")],
                "تعداد خریداری‌شده": items["quantity"].map(fmt_int),
                f"قیمت خرید واحد ({CURRENCY})": items["unit_purchase_price"].map(fmt_int),
                f"جمع ({CURRENCY})": (items["quantity"] * items["unit_purchase_price"]).map(fmt_int),
                "شماره سری": items["batch_number"].fillna("—"),
                "انقضا (میلادی)": items["expiry_date"].map(to_gregorian_text),
                "انقضا (شمسی)": items["expiry_date"].map(to_jalali_text),
                "موجودی فعلی سری": items["current_stock"].map(fmt_int),
                f"قیمت فروش واحد ({CURRENCY})": items["unit_sale_price"].map(fmt_int),
            }))
        st.caption(f"جمع کل: {fmt_money(row['total_amount'])}")
        st.caption("حذف یک خرید، سری‌های ساخت ثبت‌شده با آن را هم از انبار برمی‌دارد. "
                   "اگر از این سری‌ها فروشی انجام شده باشد، حذف ممکن نیست.")
        delete_section(
            "خرید",
            [("ردیف فروش از سری‌های این خرید", int(row["sold_line_count"]))],
            prefix, lambda: purchasing.delete_purchase(purchase_id), "purchase",
        )