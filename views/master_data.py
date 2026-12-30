"""اطلاعات پایه: categories, manufacturers and insurances.

Each tab is described by a small dictionary in ENTITIES. The shared add / edit /
delete panel lives in ui/crud.py (see its docstring for the dictionary keys).
"""
from __future__ import annotations

import streamlit as st

from core import catalog
from ui.components import page_header, show_flash
from ui.crud import render_entity

ENTITIES = [
    {
        "key": "category", "tab": "دسته‌بندی‌ها", "singular": "دسته‌بندی",
        "empty": "هنوز دسته‌بندی‌ای ثبت نشده است.",
        "id_col": "category_id", "load": catalog.list_categories,
        "columns": [
            ("شناسه", "category_id", "id"), ("نام", "name", None),
            ("توضیحات", "description", None), ("تعداد داروها", "drug_count", "int"),
        ],
        "fields": [("name", "نام", True, "text"),
                   ("description", "توضیحات", False, "area")],
        "search": ["name", "description"],
        "create": catalog.create_category,
        "update": catalog.update_category,
        "delete": catalog.delete_category,
        "usage": [("drug_count", "دارو")],
    },
    {
        "key": "manufacturer", "tab": "تولیدکنندگان", "singular": "تولیدکننده",
        "empty": "هنوز تولیدکننده‌ای ثبت نشده است.",
        "id_col": "manufacturer_id", "load": catalog.list_manufacturers,
        "columns": [
            ("شناسه", "manufacturer_id", "id"), ("نام", "name", None),
            ("کشور", "country", None), ("تلفن", "phone", None),
            ("تعداد محصولات", "product_count", "int"),
        ],
        "fields": [("name", "نام", True, "text"),
                   ("country", "کشور", False, "text"),
                   ("phone", "تلفن", False, "text")],
        "search": ["name", "country", "phone"],
        "create": catalog.create_manufacturer,
        "update": catalog.update_manufacturer,
        "delete": catalog.delete_manufacturer,
        "usage": [("product_count", "محصول")],
    },
    {
        "key": "insurance", "tab": "بیمه‌ها", "singular": "بیمه",
        "empty": "هنوز بیمه‌ای ثبت نشده است.",
        "id_col": "insurance_id", "load": catalog.list_insurances,
        "columns": [
            ("شناسه", "insurance_id", "id"), ("نام", "name", None),
            ("تعداد مشتریان", "customer_count", "int"),
            ("تعداد داروهای تحت پوشش", "coverage_count", "int"),
        ],
        "fields": [("name", "نام", True, "text")],
        "search": ["name"],
        "create": catalog.create_insurance,
        "update": catalog.update_insurance,
        "delete": catalog.delete_insurance,
        "usage": [("coverage_count", "داروی تحت پوشش"), ("customer_count", "مشتری")],
    },
]


def render() -> None:
    page_header("اطلاعات پایه", "مدیریت دسته‌بندی‌ها، تولیدکنندگان و بیمه‌ها")
    show_flash()
    tabs = st.tabs([spec["tab"] for spec in ENTITIES])
    for tab, spec in zip(tabs, ENTITIES):
        with tab:
            render_entity(spec)