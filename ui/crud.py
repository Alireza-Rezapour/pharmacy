"""Generic add / edit / delete panel for simple tables.

render_entity(spec) draws: search box, "add new" form, a clickable table, and an
edit + delete panel for the clicked row.

`spec` is a dictionary with these keys:
  key       short unique name, e.g. "category"
  singular  Persian word for one record, e.g. "دسته‌بندی"
  empty     message shown when the table has no rows
  id_col    name of the id column in the loaded DataFrame
  load      function returning the DataFrame
  columns   [(table header, DataFrame column, kind)]  kind: None | "id" | "int"
  fields    [(argument name, label, required, "text" | "area")]
  search    DataFrame columns the search box looks at
  create / update / delete   functions from core (update and delete receive the id first)
  usage     [(DataFrame column holding a count, label)]; a count > 0 blocks deleting
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core.formatting import fa_digits, fmt_int
from ui.components import (
    add_version, delete_section, empty_state, filter_text, run_action,
    select_table,
)


def render_entity(spec: dict) -> None:
    key = spec["key"]
    data = spec["load"]()

    query = st.text_input("جستجو", key=f"{key}_q",
                          placeholder="بخشی از نام را وارد کنید…")
    _render_add(spec)

    view = filter_text(data, query, spec["search"]).reset_index(drop=True)
    if view.empty:
        empty_state("موردی پیدا نشد." if len(data) else spec["empty"])
        return

    st.caption(f"{fmt_int(len(view))} مورد از {fmt_int(len(data))} — "
               "برای ویرایش یا حذف، روی یک ردیف کلیک کنید.")
    selected = select_table(_build_table(view, spec["columns"]), key=key,
                            ids=view[spec["id_col"]].tolist(), height=320)
    if selected is not None:
        _render_edit(spec, view.iloc[selected])


def _build_table(df: pd.DataFrame, columns: list) -> pd.DataFrame:
    table = {}
    for header, column, kind in columns:
        series = df[column]
        if kind == "id":
            table[header] = series.map(fa_digits)
        elif kind == "int":
            table[header] = series.map(fmt_int)
        else:
            table[header] = series.fillna("—")
    return pd.DataFrame(table)


def _inputs(spec: dict, row, prefix: str) -> dict:
    """Draw the form fields (prefilled when `row` is given)."""
    values = {}
    for name, label, required, kind in spec["fields"]:
        current = ""
        if row is not None and pd.notna(row[name]):
            current = str(row[name])
        widget = st.text_area if kind == "area" else st.text_input
        values[name] = widget(label + (" *" if required else ""),
                              value=current, key=f"{prefix}_{name}")
    return values


def _render_add(spec: dict) -> None:
    key = spec["key"]
    prefix = f"{key}_add_{add_version(key)}"
    with st.expander(f"➕ افزودن {spec['singular']} جدید"):
        with st.form(f"{prefix}_form"):
            values = _inputs(spec, None, prefix)
            submitted = st.form_submit_button("افزودن", type="primary")
        if submitted:
            run_action(lambda: spec["create"](**values),
                       f"{spec['singular']} جدید ثبت شد.", key)


def _render_edit(spec: dict, row) -> None:
    key = spec["key"]
    record_id = int(row[spec["id_col"]])
    prefix = f"{key}_edit_{record_id}"
    with st.container(border=True):
        st.markdown(f"**ویرایش {spec['singular']}: {row['name']}**")
        with st.form(f"{prefix}_form"):
            values = _inputs(spec, row, prefix)
            submitted = st.form_submit_button("ذخیرهٔ تغییرات", type="primary")
        if submitted:
            run_action(lambda: spec["update"](record_id, **values),
                       f"{spec['singular']} ویرایش شد.", key)
        delete_section(
            spec["singular"],
            [(label, int(row[column])) for column, label in spec["usage"]],
            prefix, lambda: spec["delete"](record_id), key,
        )