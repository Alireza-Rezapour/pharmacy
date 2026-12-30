"""موجودی و سری ساخت: stock per product, batches, and write-offs."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import config
from core import inventory
from core.formatting import (
    fa_digits, fmt_int, fmt_money, to_gregorian_text, to_jalali_text,
)
from ui.components import (
    add_version, delete_section, empty_state, filter_text, kpi_card,
    page_header, run_action, select_table, show_flash, show_table,
)
from ui.shamsi import shamsi_date_input

ALL = "همه"
HAS_EXPIRED = "دارای موجودی منقضی"
SELECT_HINT = "انتخاب کنید…"
CURRENCY = config.CURRENCY


def render() -> None:
    today = date.today()
    until = today + timedelta(days=config.NEAR_EXPIRY_DAYS)

    page_header("موجودی و سری ساخت",
                "موجودی هر محصول، سری‌های ساخت، تاریخ انقضا، قیمت فروش و ثبت ضایعات")
    show_flash()

    stock = inventory.add_product_status(
        inventory.list_product_stock(today.isoformat(), until.isoformat()),
        config.LOW_STOCK_THRESHOLD)
    batches = inventory.add_batch_status(inventory.list_batches(), today,
                                         config.NEAR_EXPIRY_DAYS)

    _render_summary(batches)

    tab_stock, tab_batches, tab_adjust = st.tabs(
        ["موجودی محصولات", "سری‌های ساخت", "ضایعات و تعدیل موجودی"])
    with tab_stock:
        _render_stock_tab(stock, batches)
    with tab_batches:
        _render_batches_tab(batches)
    with tab_adjust:
        _render_adjustments_tab(batches, today)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _product_label(drug, brand, dosage, form, manufacturer) -> str:
    brand_text = f" ({brand})" if pd.notna(brand) and brand else ""
    return f"{drug}{brand_text} — {dosage} {form} — {manufacturer}"


def _batch_table(df: pd.DataFrame, with_product: bool) -> pd.DataFrame:
    df = df.reset_index(drop=True)
    days = df["days_to_expiry"].map(
        lambda d: fmt_int(d) if d >= 0 else f"منقضی ({fmt_int(-d)} روز)")
    columns = {"شناسه سری": df["batch_id"].map(fa_digits)}
    if with_product:
        columns["محصول"] = [
            _product_label(r["drug_name"], r["brand_name"], r["dosage"],
                           r["dosage_form"], r["manufacturer_name"])
            for r in df.to_dict("records")
        ]
    columns.update({
        "شماره سری": df["batch_number"],
        "تاریخ دریافت (میلادی)": df["received_date"].map(to_gregorian_text),
        "تاریخ دریافت (شمسی)": df["received_date"].map(to_jalali_text),
        "انقضا (میلادی)": df["expiry_date"].map(to_gregorian_text),
        "انقضا (شمسی)": df["expiry_date"].map(to_jalali_text),
        "روز تا انقضا": days,
        "خریداری‌شده": df["purchased_quantity"].map(fmt_int),
        "فروخته‌شده": df["sold_quantity"].map(fmt_int),
        "ضایعات": df["adjusted_quantity"].map(fmt_int),
        "موجودی": df["current_stock"].map(fmt_int),
        f"قیمت فروش ({CURRENCY})": df["unit_sale_price"].map(fmt_int),
        f"ارزش موجودی ({CURRENCY})": (df["current_stock"] * df["unit_sale_price"]).map(fmt_int),
        "وضعیت": df["status"],
        "مغایرت موجودی": df["mismatch"].map({True: "⚠ دارد", False: "—"}),
    })
    return pd.DataFrame(columns)


# ---------------------------------------------------------------------------
# Summary cards
# ---------------------------------------------------------------------------
def _render_summary(batches: pd.DataFrame) -> None:
    sellable = batches[batches["status"].isin([inventory.BATCH_OK, inventory.BATCH_NEAR])]
    units = int(sellable["current_stock"].sum())
    value = int((sellable["current_stock"] * sellable["unit_sale_price"]).sum())
    near = int((batches["status"] == inventory.BATCH_NEAR).sum())
    expired = int((batches["status"] == inventory.BATCH_EXPIRED).sum())

    cols = st.columns(4)
    cards = [
        dict(label="کل واحدهای قابل‌فروش", value=fmt_int(units),
             hint="مجموع موجودی سری‌های منقضی‌نشده", icon="📦"),
        dict(label="ارزش تقریبی موجودی", value=fmt_int(value), unit=CURRENCY,
             hint="موجودی × قیمت فروش (سری‌های منقضی‌نشده)", icon="🏦"),
        dict(label="سری‌های نزدیک به انقضا", value=fmt_int(near),
             hint=f"انقضا تا {fmt_int(config.NEAR_EXPIRY_DAYS)} روز آینده",
             icon="⏳", tone="warn"),
        dict(label="سری‌های منقضی دارای موجودی", value=fmt_int(expired),
             hint="در تب ضایعات ثبت کنید", icon="⛔", tone="danger"),
    ]
    for col, card in zip(cols, cards):
        with col:
            kpi_card(**card)

    broken = int(batches["mismatch"].sum())
    if broken:
        st.warning(
            f"{fmt_int(broken)} سری ساخت مغایرت موجودی دارد: «خریداری‌شده − فروخته‌شده − ضایعات» "
            "با «موجودی» برابر نیست. این معمولاً یعنی داده مستقیماً در پایگاه‌داده تغییر کرده است. "
            "در تب «سری‌های ساخت» ستون «مغایرت موجودی» را ببینید.",
            icon=":material/warning:")


# ---------------------------------------------------------------------------
# Stock per product
# ---------------------------------------------------------------------------
def _render_stock_tab(stock: pd.DataFrame, batches: pd.DataFrame) -> None:
    if stock.empty:
        empty_state("هنوز محصولی ثبت نشده است.")
        return

    query = st.text_input("جستجو", key="stock_q",
                          placeholder="نام دارو، نام تجاری، تولیدکننده، دوز…")
    col_category, col_manufacturer, col_status = st.columns(3)
    category = col_category.selectbox(
        "دسته‌بندی", [ALL] + sorted(stock["category_name"].unique().tolist()),
        key="stock_category")
    manufacturer = col_manufacturer.selectbox(
        "تولیدکننده", [ALL] + sorted(stock["manufacturer_name"].unique().tolist()),
        key="stock_manufacturer")
    status = col_status.selectbox(
        "وضعیت",
        [ALL, inventory.PRODUCT_OUT, inventory.PRODUCT_LOW, inventory.PRODUCT_OK,
         inventory.PRODUCT_NO_BATCH, HAS_EXPIRED],
        key="stock_status")

    view = filter_text(stock, query, ["drug_name", "brand_name", "manufacturer_name",
                                      "dosage", "dosage_form"])
    if category != ALL:
        view = view[view["category_name"] == category]
    if manufacturer != ALL:
        view = view[view["manufacturer_name"] == manufacturer]
    if status == HAS_EXPIRED:
        view = view[view["expired_stock"] > 0]
    elif status != ALL:
        view = view[view["status"] == status]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("محصولی با این فیلترها پیدا نشد.")
        return

    table = pd.DataFrame({
        "شناسه": view["product_id"].map(fa_digits),
        "دارو": view["drug_name"],
        "نام تجاری": view["brand_name"].fillna("—"),
        "دوز": view["dosage"],
        "شکل دارویی": view["dosage_form"],
        "تولیدکننده": view["manufacturer_name"],
        "دسته‌بندی": view["category_name"],
        "تعداد سری": view["batch_count"].map(fmt_int),
        "موجودی قابل‌فروش": view["sellable_stock"].map(fmt_int),
        "نزدیک به انقضا": view["near_expiry_stock"].map(fmt_int),
        "موجودی منقضی": view["expired_stock"].map(fmt_int),
        f"ارزش تقریبی ({CURRENCY})": view["stock_value"].map(fmt_int),
        "نزدیک‌ترین انقضا (میلادی)": view["next_expiry"].map(to_gregorian_text),
        "نزدیک‌ترین انقضا (شمسی)": view["next_expiry"].map(to_jalali_text),
        "وضعیت": view["status"],
    })
    st.caption(
        f"{fmt_int(len(view))} محصول از {fmt_int(len(stock))} — "
        f"کمبود موجودی یعنی حداکثر {fmt_int(config.LOW_STOCK_THRESHOLD)} واحد قابل‌فروش "
        "(در config.py قابل تغییر است) — برای دیدن سری‌های یک محصول، روی ردیف آن کلیک کنید.")
    selected = select_table(table, key="stock", ids=view["product_id"].tolist(),
                            height=400)
    if selected is not None:
        _render_product_batches(view.iloc[selected], batches)


def _render_product_batches(row, batches: pd.DataFrame) -> None:
    product_id = int(row["product_id"])
    own = batches[batches["product_id"] == product_id]
    label = _product_label(row["drug_name"], row["brand_name"], row["dosage"],
                           row["dosage_form"], row["manufacturer_name"])
    with st.container(border=True):
        st.markdown(f"**سری‌های ساخت: {label}**")
        if own.empty:
            empty_state("برای این محصول هنوز سری ساختی ثبت نشده است. از بخش «خرید و تأمین‌کنندگان» خرید ثبت کنید.")
        else:
            show_table(_batch_table(own, with_product=False))
            st.caption("برای ویرایش قیمت یا تاریخ انقضا، به تب «سری‌های ساخت» بروید.")


# ---------------------------------------------------------------------------
# Batches
# ---------------------------------------------------------------------------
def _render_batches_tab(batches: pd.DataFrame) -> None:
    if batches.empty:
        empty_state("هنوز سری ساختی ثبت نشده است. سری‌ها با ثبت خرید ساخته می‌شوند.")
        return

    query = st.text_input("جستجو", key="batch_q",
                          placeholder="نام دارو، شمارهٔ سری، تأمین‌کننده، تولیدکننده…")
    status = st.selectbox(
        "وضعیت سری",
        [ALL, inventory.BATCH_OK, inventory.BATCH_NEAR, inventory.BATCH_EXPIRED,
         inventory.BATCH_EMPTY],
        key="batch_status")

    view = filter_text(batches, query, ["drug_name", "brand_name", "batch_number",
                                        "supplier_name", "manufacturer_name"])
    if status != ALL:
        view = view[view["status"] == status]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("سری‌ای با این فیلترها پیدا نشد.")
        return

    st.caption(f"{fmt_int(len(view))} سری از {fmt_int(len(batches))} — "
               "برای ویرایش، روی یک ردیف کلیک کنید.")
    selected = select_table(_batch_table(view, with_product=True), key="batch",
                            ids=view["batch_id"].tolist(), height=420)
    if selected is not None:
        _render_batch_edit(view.iloc[selected])


def _render_batch_edit(row) -> None:
    batch_id = int(row["batch_id"])
    prefix = f"batch_edit_{batch_id}"
    current_expiry = date.fromisoformat(str(row["expiry_date"]))
    buy_price = int(row["unit_purchase_price"])
    label = _product_label(row["drug_name"], row["brand_name"], row["dosage"],
                           row["dosage_form"], row["manufacturer_name"])

    with st.container(border=True):
        st.markdown(f"**ویرایش سری «{row['batch_number']}» — {label}**")
        st.caption(
            f"خرید شمارهٔ {fa_digits(row['purchase_id'])} از {row['supplier_name']} · "
            f"دریافت: {to_gregorian_text(row['received_date'])} | {to_jalali_text(row['received_date'])} · "
            f"خریداری‌شده {fmt_int(row['purchased_quantity'])} · "
            f"فروخته‌شده {fmt_int(row['sold_quantity'])} · "
            f"ضایعات {fmt_int(row['adjusted_quantity'])} · "
            f"موجودی {fmt_int(row['current_stock'])} · "
            f"قیمت خرید واحد {fmt_money(buy_price)}")
        if row["mismatch"]:
            st.warning("موجودی این سری با «خریداری‌شده − فروخته‌شده − ضایعات» برابر نیست. "
                       "ویرایش قیمت و تاریخ همچنان ممکن است، اما علت مغایرت را بررسی کنید.",
                       icon=":material/warning:")

        col_number, col_expiry, col_price = st.columns(3)
        batch_number = col_number.text_input(
            "شماره سری *", value=str(row["batch_number"]), key=f"{prefix}_number")
        expiry = col_expiry.date_input(
            "تاریخ انقضا (میلادی) *", value=current_expiry,
            min_value=date(2000, 1, 1), max_value=date(2100, 12, 31),
            key=f"{prefix}_expiry")
        if expiry:
            col_expiry.caption(f"معادل شمسی: {to_jalali_text(expiry)}")
        price = col_price.number_input(
            f"قیمت فروش هر واحد ({CURRENCY}) *", min_value=0, step=1000,
            value=int(row["unit_sale_price"]), key=f"{prefix}_price")

        if price < buy_price:
            st.warning("قیمت فروش از قیمت خرید این سری کمتر است. اگر عمدی است ادامه دهید.",
                       icon=":material/warning:")
        st.caption("تغییر قیمت فقط روی فروش‌های بعدی اثر دارد؛ فاکتورهای قبلی قیمت خود را نگه می‌دارند. "
                   "موجودی، محصول و تاریخ دریافت سری قابل ویرایش نیستند؛ برای کم کردن موجودی از تب «ضایعات و تعدیل موجودی» استفاده کنید.")

        if st.button("ذخیرهٔ تغییرات", type="primary", icon=":material/save:",
                     key=f"{prefix}_save"):
            if expiry is None:
                st.error("تاریخ انقضا را وارد کنید.", icon=":material/error:")
            else:
                run_action(
                    lambda: inventory.update_batch(batch_id, batch_number, expiry, price),
                    "سری ساخت ویرایش شد.", "batch")


# ---------------------------------------------------------------------------
# Write-offs (ضایعات)
# ---------------------------------------------------------------------------
def _render_adjustments_tab(batches: pd.DataFrame, today: date) -> None:
    adjustments = inventory.list_adjustments()
    st.caption("ضایعات یعنی کم کردن موجودی سری‌هایی که منقضی، آسیب‌دیده یا گم شده‌اند. "
               "هر ثبت، تاریخ و علت دارد و موجودی سری را خودکار کم می‌کند.")
    _render_adjustment_summary(adjustments)
    _render_new_adjustment(batches, today)
    _render_expired_bulk(batches, today)
    _render_adjustment_history(adjustments)


def _render_adjustment_summary(adj: pd.DataFrame) -> None:
    units = int(adj["quantity"].sum())
    cost = int((adj["quantity"] * adj["unit_purchase_price"]).sum())
    cols = st.columns(3)
    cards = [
        dict(label="تعداد ثبت‌ها", value=fmt_int(len(adj)),
             hint="کل رکوردهای ضایعات", icon="🧾"),
        dict(label="کل واحدهای ضایعات", value=fmt_int(units),
             hint="مجموع تعداد کسرشده از انبار", icon="🗑️", tone="warn"),
        dict(label="ارزش ضایعات", value=fmt_int(cost), unit=CURRENCY,
             hint="به قیمت خرید", icon="💸", tone="danger"),
    ]
    for col, card in zip(cols, cards):
        with col:
            kpi_card(**card)

    if not adj.empty:
        grouped = (adj.assign(cost=adj["quantity"] * adj["unit_purchase_price"])
                   .groupby("reason")
                   .agg(units=("quantity", "sum"), cost=("cost", "sum"))
                   .reset_index())
        show_table(pd.DataFrame({
            "علت": grouped["reason"].map(inventory.REASONS),
            "تعداد واحد": grouped["units"].map(fmt_int),
            f"ارزش به قیمت خرید ({CURRENCY})": grouped["cost"].map(fmt_int),
        }))


def _render_new_adjustment(batches: pd.DataFrame, today: date) -> None:
    available = batches[batches["current_stock"] > 0].reset_index(drop=True)
    prefix = f"adj_new_{add_version('adj')}"

    with st.expander("➕ ثبت ضایعات یا کسر موجودی یک سری"):
        if available.empty:
            empty_state("هیچ سری‌ای موجودی ندارد.")
            return

        labels = {
            int(r["batch_id"]): (
                f"{_product_label(r['drug_name'], r['brand_name'], r['dosage'], r['dosage_form'], r['manufacturer_name'])}"
                f" — سری {r['batch_number']} — موجودی {fmt_int(r['current_stock'])} — {r['status']}")
            for r in available.to_dict("records")
        }
        batch_id = st.selectbox("سری ساخت *", list(labels), index=None,
                                format_func=labels.get, placeholder=SELECT_HINT,
                                key=f"{prefix}_batch")
        batch = (None if batch_id is None
                 else available[available["batch_id"] == batch_id].iloc[0])

        if batch is not None:
            st.caption(
                f"انقضا: {to_gregorian_text(batch['expiry_date'])} | {to_jalali_text(batch['expiry_date'])} · "
                f"قیمت خرید واحد: {fmt_money(batch['unit_purchase_price'])}")

        reason_keys = list(inventory.REASONS)
        default_reason = (reason_keys.index("expired")
                          if batch is not None and batch["status"] == inventory.BATCH_EXPIRED
                          else None)
        col_quantity, col_reason = st.columns(2)
        quantity = col_quantity.number_input(
            "تعداد *", min_value=1, step=1, value=None,
            max_value=int(batch["current_stock"]) if batch is not None else None,
            disabled=batch is None, key=f"{prefix}_qty_{batch_id}")
        reason = col_reason.selectbox(
            "علت *", reason_keys, index=default_reason,
            format_func=inventory.REASONS.get, placeholder=SELECT_HINT,
            key=f"{prefix}_reason_{batch_id}")

        adj_date = shamsi_date_input("تاریخ ثبت (شمسی) *", key=f"{prefix}_date",
                                     default=today, max_date=today)
        note = st.text_input("توضیحات (اختیاری)", key=f"{prefix}_note")

        if batch is not None and quantity:
            st.caption(f"ارزش ضایعات (به قیمت خرید): "
                       f"{fmt_money(int(quantity) * int(batch['unit_purchase_price']))}")

        if st.button("ثبت ضایعات", type="primary", icon=":material/delete:",
                     key=f"{prefix}_save"):
            if batch_id is None or quantity is None or reason is None:
                st.error("سری، تعداد و علت را وارد کنید.", icon=":material/error:")
            else:
                moment = datetime.combine(adj_date, datetime.now().time()).replace(microsecond=0)
                run_action(
                    lambda: inventory.create_adjustment(
                        int(batch_id), int(quantity), reason, note, moment),
                    "ضایعات ثبت شد و از موجودی سری کم شد.", "adj")


def _render_expired_bulk(batches: pd.DataFrame, today: date) -> None:
    expired = batches[batches["status"] == inventory.BATCH_EXPIRED]
    with st.expander("🗑️ ثبت ضایعات برای همهٔ سری‌های منقضی"):
        if expired.empty:
            empty_state("هیچ سری منقضی‌ای با موجودی وجود ندارد.")
            return
        units = int(expired["current_stock"].sum())
        cost = int((expired["current_stock"] * expired["unit_purchase_price"]).sum())
        st.markdown(
            f"**{fmt_int(len(expired))} سری منقضی** با مجموع **{fmt_int(units)} واحد** موجودی — "
            f"ارزش به قیمت خرید: {fmt_money(cost)}")
        show_table(_batch_table(expired, with_product=True), height=240)
        confirm = st.checkbox(
            "کسر کل موجودی این سری‌ها را با علت «منقضی‌شده» تأیید می‌کنم",
            key=f"adj_bulk_confirm_{add_version('adj')}")
        if st.button("ثبت ضایعات همهٔ منقضی‌ها", type="primary",
                     icon=":material/delete_sweep:", disabled=not confirm,
                     key=f"adj_bulk_btn_{add_version('adj')}"):
            run_action(
                lambda: inventory.write_off_expired(today, datetime.now().replace(microsecond=0)),
                "ضایعات سری‌های منقضی ثبت شد و از موجودی کم شد.", "adj")


def _render_adjustment_history(adjustments: pd.DataFrame) -> None:
    st.markdown("**تاریخچهٔ ضایعات**")
    if adjustments.empty:
        empty_state("هنوز ضایعاتی ثبت نشده است.")
        return

    col_query, col_reason = st.columns([2, 1])
    query = col_query.text_input("جستجو", key="adj_q",
                                 placeholder="نام دارو، شمارهٔ سری، توضیحات…")
    reason_label = col_reason.selectbox(
        "علت", [ALL] + list(inventory.REASONS.values()), key="adj_reason_filter")

    view = filter_text(adjustments, query, ["drug_name", "brand_name", "batch_number",
                                            "note", "manufacturer_name"])
    if reason_label != ALL:
        code = next(k for k, v in inventory.REASONS.items() if v == reason_label)
        view = view[view["reason"] == code]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("موردی با این فیلترها پیدا نشد.")
        return

    table = pd.DataFrame({
        "شناسه": view["adjustment_id"].map(fa_digits),
        "تاریخ میلادی": view["adjusted_at"].map(lambda v: to_gregorian_text(v, True)),
        "تاریخ شمسی": view["adjusted_at"].map(lambda v: to_jalali_text(v, True)),
        "محصول": [
            _product_label(r["drug_name"], r["brand_name"], r["dosage"],
                           r["dosage_form"], r["manufacturer_name"])
            for r in view.to_dict("records")
        ],
        "شماره سری": view["batch_number"],
        "تعداد": view["quantity"].map(fmt_int),
        "علت": view["reason"].map(inventory.REASONS),
        f"ارزش به قیمت خرید ({CURRENCY})": (view["quantity"] * view["unit_purchase_price"]).map(fmt_int),
        "توضیحات": view["note"].fillna("—"),
    })
    st.caption(f"{fmt_int(len(view))} ثبت از {fmt_int(len(adjustments))} — "
               "برای حذف (اصلاح اشتباه)، روی یک ردیف کلیک کنید.")
    selected = select_table(table, key="adj", ids=view["adjustment_id"].tolist(),
                            height=340)
    if selected is not None:
        row = view.iloc[selected]
        adjustment_id = int(row["adjustment_id"])
        with st.container(border=True):
            st.markdown(
                f"**ثبت شمارهٔ {fa_digits(adjustment_id)}** — "
                f"{fmt_int(row['quantity'])} واحد از سری «{row['batch_number']}» — "
                f"{inventory.REASONS.get(row['reason'], row['reason'])}")
            st.caption("حذف این ثبت، تعداد آن را به موجودی سری برمی‌گرداند. فقط برای اصلاح ثبتِ اشتباه استفاده کنید.")
            delete_section("ثبت ضایعات", [], f"adj_row_{adjustment_id}",
                           lambda: inventory.delete_adjustment(adjustment_id), "adj")