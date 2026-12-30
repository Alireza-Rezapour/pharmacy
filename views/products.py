"""داروها و محصولات: products, drugs and insurance coverage per drug."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core import catalog
from core.formatting import fa_digits, fmt_int
from ui.components import (
    add_version, delete_section, empty_state, filter_text, page_header,
    run_action, select_table, show_flash, show_table,
)

YES_NO = {1: "دارد", 0: "ندارد"}
ALL = "همه"
SELECT_HINT = "انتخاب کنید…"


def render() -> None:
    page_header("داروها و محصولات",
                "مدیریت داروها، محصولات (نام تجاری، دوز، شکل دارویی) و پوشش بیمه‌ای")
    show_flash()
    tab_products, tab_drugs, tab_coverage = st.tabs(
        ["محصولات", "داروها", "پوشش بیمه‌ای"]
    )
    with tab_products:
        _render_products()
    with tab_drugs:
        _render_drugs()
    with tab_coverage:
        _render_coverage()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _drug_labels(drugs: pd.DataFrame) -> dict:
    """{drug_id: 'name — category'} (the category tells equal names apart)."""
    labels = (drugs["name"] + " — " + drugs["category_name"]).tolist()
    return dict(zip(drugs["drug_id"].tolist(), labels))


def _text(row, column: str) -> str:
    return "" if row is None or pd.isna(row[column]) else str(row[column])


# ---------------------------------------------------------------------------
# Products tab
# ---------------------------------------------------------------------------
def _render_products() -> None:
    products = catalog.list_products(date.today().isoformat())
    drugs = catalog.list_drugs()
    manufacturers = catalog.list_manufacturers()
    categories = catalog.list_categories()

    st.caption("هر محصول یک دارو است که توسط یک تولیدکننده، با نام تجاری، دوز و شکل دارویی مشخص تولید می‌شود.")

    col_query, col_category, col_manufacturer = st.columns([2, 1, 1])
    query = col_query.text_input("جستجو", key="prod_q",
                                 placeholder="نام دارو، نام تجاری، تولیدکننده، دوز…")
    category = col_category.selectbox(
        "دسته‌بندی", [ALL] + categories["name"].tolist(), key="prod_category")
    manufacturer = col_manufacturer.selectbox(
        "تولیدکننده", [ALL] + manufacturers["name"].tolist(), key="prod_manufacturer")

    _render_product_add(drugs, manufacturers)

    view = filter_text(products, query, ["drug_name", "brand_name",
                                         "manufacturer_name", "dosage", "dosage_form"])
    if category != ALL:
        view = view[view["category_name"] == category]
    if manufacturer != ALL:
        view = view[view["manufacturer_name"] == manufacturer]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("محصولی با این فیلترها پیدا نشد." if len(products)
                    else "هنوز محصولی ثبت نشده است.")
        return

    table = pd.DataFrame({
        "شناسه": view["product_id"].map(fa_digits),
        "دارو": view["drug_name"],
        "نام تجاری": view["brand_name"].fillna("—"),
        "دوز": view["dosage"],
        "شکل دارویی": view["dosage_form"],
        "تولیدکننده": view["manufacturer_name"],
        "دسته‌بندی": view["category_name"],
        "نیاز به نسخه": view["requires_prescription"].map(YES_NO),
        "تعداد سری": view["batch_count"].map(fmt_int),
        "موجودی قابل‌فروش": view["sellable_stock"].map(fmt_int),
    })
    st.caption(f"{fmt_int(len(view))} محصول از {fmt_int(len(products))} — "
               "برای ویرایش یا حذف، روی یک ردیف کلیک کنید.")
    selected = select_table(table, key="prod", ids=view["product_id"].tolist(),
                            height=380)
    if selected is not None:
        _render_product_edit(view.iloc[selected], drugs, manufacturers)


def _product_fields(prefix: str, drugs, manufacturers, row=None, lock: bool = False) -> dict:
    drug_labels = _drug_labels(drugs)
    man_labels = dict(zip(manufacturers["manufacturer_id"].tolist(),
                          manufacturers["name"].tolist()))
    drug_ids, man_ids = list(drug_labels), list(man_labels)
    drug_index = drug_ids.index(int(row["drug_id"])) if row is not None else None
    man_index = man_ids.index(int(row["manufacturer_id"])) if row is not None else None
    return {
        "drug_id": st.selectbox("دارو *", drug_ids, index=drug_index,
                                format_func=drug_labels.get, placeholder=SELECT_HINT,
                                key=f"{prefix}_drug", disabled=lock),
        "manufacturer_id": st.selectbox("تولیدکننده *", man_ids, index=man_index,
                                        format_func=man_labels.get, placeholder=SELECT_HINT,
                                        key=f"{prefix}_manufacturer", disabled=lock),
        "brand_name": st.text_input("نام تجاری (اختیاری)", value=_text(row, "brand_name"),
                                    key=f"{prefix}_brand"),
        "dosage": st.text_input("دوز *", value=_text(row, "dosage"),
                                key=f"{prefix}_dosage"),
        "dosage_form": st.text_input("شکل دارویی *", value=_text(row, "dosage_form"),
                                     key=f"{prefix}_form_type"),
    }


def _render_product_add(drugs, manufacturers) -> None:
    prefix = f"prod_add_{add_version('prod')}"
    with st.expander("➕ افزودن محصول جدید"):
        if drugs.empty or manufacturers.empty:
            empty_state("برای ثبت محصول، ابتدا دست‌کم یک دارو و یک تولیدکننده ثبت کنید.")
            return
        with st.form(f"{prefix}_form"):
            values = _product_fields(prefix, drugs, manufacturers)
            submitted = st.form_submit_button("افزودن", type="primary")
        if submitted:
            if values["drug_id"] is None or values["manufacturer_id"] is None:
                st.error("دارو و تولیدکننده را انتخاب کنید.", icon=":material/error:")
            else:
                run_action(lambda: catalog.create_product(**values),
                           "محصول جدید ثبت شد.", "prod")


def _render_product_edit(row, drugs, manufacturers) -> None:
    product_id = int(row["product_id"])
    prefix = f"prod_edit_{product_id}"
    batches, purchases = int(row["batch_count"]), int(row["purchase_item_count"])
    in_use = batches + purchases > 0

    with st.container(border=True):
        st.markdown(f"**ویرایش محصول شمارهٔ {fa_digits(product_id)}: {row['drug_name']}**")
        if in_use:
            st.info("این محصول در خرید یا سری ساخت استفاده شده است؛ دارو و تولیدکننده "
                    "قابل تغییر نیستند و تغییر دوز یا شکل دارویی روی سوابق قبلی هم اثر می‌گذارد.",
                    icon=":material/info:")
        with st.form(f"{prefix}_form"):
            values = _product_fields(prefix, drugs, manufacturers, row, lock=in_use)
            submitted = st.form_submit_button("ذخیرهٔ تغییرات", type="primary")
        if submitted:
            run_action(lambda: catalog.update_product(product_id, **values),
                       "محصول ویرایش شد.", "prod")
        delete_section("محصول",
                       [("سری ساخت", batches), ("ردیف خرید", purchases)],
                       prefix, lambda: catalog.delete_product(product_id), "prod")


# ---------------------------------------------------------------------------
# Drugs tab
# ---------------------------------------------------------------------------
def _render_drugs() -> None:
    drugs = catalog.list_drugs()
    categories = catalog.list_categories()

    st.caption("«دارو» عنوان کلی دارو است (مثلاً یک ماده یا نام دارویی)؛ نسخه‌های تجاری آن در تب «محصولات» ثبت می‌شوند.")
    col_query, col_category = st.columns([2, 1])
    query = col_query.text_input("جستجو", key="drug_q",
                                 placeholder="نام یا توضیحات دارو…")
    category = col_category.selectbox(
        "دسته‌بندی", [ALL] + categories["name"].tolist(), key="drug_category")

    _render_drug_add(categories)

    view = filter_text(drugs, query, ["name", "description"])
    if category != ALL:
        view = view[view["category_name"] == category]
    view = view.reset_index(drop=True)

    if view.empty:
        empty_state("داروی مطابق با فیلترها پیدا نشد." if len(drugs)
                    else "هنوز دارویی ثبت نشده است.")
        return

    table = pd.DataFrame({
        "شناسه": view["drug_id"].map(fa_digits),
        "نام دارو": view["name"],
        "دسته‌بندی": view["category_name"],
        "نیاز به نسخه": view["requires_prescription"].map(YES_NO),
        "توضیحات": view["description"].fillna("—"),
        "تعداد محصولات": view["product_count"].map(fmt_int),
        "تعداد بیمه‌های تحت پوشش": view["coverage_count"].map(fmt_int),
    })
    st.caption(f"{fmt_int(len(view))} دارو از {fmt_int(len(drugs))} — "
               "برای ویرایش یا حذف، روی یک ردیف کلیک کنید.")
    selected = select_table(table, key="drug", ids=view["drug_id"].tolist(), height=380)
    if selected is not None:
        _render_drug_edit(view.iloc[selected], categories)


def _drug_fields(prefix: str, categories, row=None) -> dict:
    cat_ids = categories["category_id"].tolist()
    cat_labels = dict(zip(cat_ids, categories["name"].tolist()))
    cat_index = cat_ids.index(int(row["category_id"])) if row is not None else None
    return {
        "name": st.text_input("نام دارو *", value=_text(row, "name"),
                              key=f"{prefix}_name"),
        "category_id": st.selectbox("دسته‌بندی *", cat_ids, index=cat_index,
                                    format_func=cat_labels.get, placeholder=SELECT_HINT,
                                    key=f"{prefix}_category"),
        "requires_prescription": st.checkbox(
            "نیاز به نسخه دارد",
            value=bool(row["requires_prescription"]) if row is not None else False,
            key=f"{prefix}_rx"),
        "description": st.text_area("توضیحات", value=_text(row, "description"),
                                    key=f"{prefix}_description"),
    }


def _render_drug_add(categories) -> None:
    prefix = f"drug_add_{add_version('drug')}"
    with st.expander("➕ افزودن دارو جدید"):
        if categories.empty:
            empty_state("برای ثبت دارو، ابتدا در «اطلاعات پایه» یک دسته‌بندی ثبت کنید.")
            return
        with st.form(f"{prefix}_form"):
            values = _drug_fields(prefix, categories)
            submitted = st.form_submit_button("افزودن", type="primary")
        if submitted:
            if values["category_id"] is None:
                st.error("دسته‌بندی را انتخاب کنید.", icon=":material/error:")
            else:
                run_action(lambda: catalog.create_drug(**values),
                           "دارو جدید ثبت شد.", "drug")


def _render_drug_edit(row, categories) -> None:
    drug_id = int(row["drug_id"])
    prefix = f"drug_edit_{drug_id}"
    with st.container(border=True):
        st.markdown(f"**ویرایش دارو: {row['name']}**")
        with st.form(f"{prefix}_form"):
            values = _drug_fields(prefix, categories, row)
            submitted = st.form_submit_button("ذخیرهٔ تغییرات", type="primary")
        if submitted:
            run_action(lambda: catalog.update_drug(drug_id, **values),
                       "دارو ویرایش شد.", "drug")
        delete_section("دارو",
                       [("محصول", int(row["product_count"])),
                        ("پوشش بیمه‌ای", int(row["coverage_count"]))],
                       prefix, lambda: catalog.delete_drug(drug_id), "drug")


# ---------------------------------------------------------------------------
# Insurance coverage tab
# ---------------------------------------------------------------------------
def _percent_text(value: float) -> str:
    return f"{fa_digits(f'{value:g}')}٪"


def _render_coverage() -> None:
    drugs = catalog.list_drugs()
    insurances = catalog.list_insurances()
    if drugs.empty:
        empty_state("ابتدا یک دارو ثبت کنید.")
        return
    if insurances.empty:
        empty_state("ابتدا از «اطلاعات پایه > بیمه‌ها» دست‌کم یک بیمه ثبت کنید.")
        return

    st.caption("درصدی از قیمت دارو که هر بیمه پرداخت می‌کند. بقیه را بیمار می‌پردازد.")
    drug_labels = _drug_labels(drugs)
    drug_id = st.selectbox("دارو", list(drug_labels), format_func=drug_labels.get,
                           key="cov_drug")
    coverage = catalog.list_coverage(drug_id)

    if coverage.empty:
        empty_state("برای این دارو هنوز پوشش بیمه‌ای ثبت نشده است.")
    else:
        show_table(pd.DataFrame({
            "بیمه": coverage["insurance_name"],
            "درصد پوشش بیمه": coverage["coverage_percent"].map(_percent_text),
            "سهم بیمار": (100 - coverage["coverage_percent"]).map(_percent_text),
        }))

    ins_labels = dict(zip(insurances["insurance_id"].tolist(),
                          insurances["name"].tolist()))
    prefix = f"cov_add_{drug_id}_{add_version('cov')}"
    with st.container(border=True):
        st.markdown("**ثبت یا تغییر پوشش بیمه‌ای**")
        st.caption("اگر برای این بیمه قبلاً پوششی ثبت شده باشد، درصد آن به‌روزرسانی می‌شود.")
        with st.form(f"{prefix}_form"):
            insurance_id = st.selectbox("بیمه *", list(ins_labels), index=None,
                                        format_func=ins_labels.get, placeholder=SELECT_HINT,
                                        key=f"{prefix}_insurance")
            percent = st.number_input("درصد پوشش (۰ تا ۱۰۰) *", min_value=0.0,
                                      max_value=100.0, value=None, step=5.0,
                                      key=f"{prefix}_percent")
            submitted = st.form_submit_button("ذخیره", type="primary")
        if submitted:
            if insurance_id is None or percent is None:
                st.error("بیمه و درصد پوشش را وارد کنید.", icon=":material/error:")
            else:
                run_action(lambda: catalog.set_coverage(insurance_id, drug_id, percent),
                           "پوشش بیمه‌ای ذخیره شد.", "cov")

    if not coverage.empty:
        cov_labels = dict(zip(coverage["insurance_id"].tolist(),
                              coverage["insurance_name"].tolist()))
        with st.container(border=True):
            st.markdown("**حذف پوشش بیمه‌ای**")
            remove_id = st.selectbox("بیمه", list(cov_labels), format_func=cov_labels.get,
                                     key=f"cov_remove_{drug_id}")
            if st.button("حذف پوشش", key=f"cov_remove_btn_{drug_id}",
                         icon=":material/delete:"):
                run_action(lambda: catalog.remove_coverage(remove_id, drug_id),
                           "پوشش بیمه‌ای حذف شد.", "cov")