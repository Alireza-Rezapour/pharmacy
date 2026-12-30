"""Customers and the insurance overview.

Rules enforced here:
  * first and last name are required;
  * the national ID is optional, but must be exactly 10 digits and unique
    (Persian and Arabic digits are converted to Latin digits);
  * the phone is optional: 7 to 15 digits, may start with +;
  * a customer who already has sales cannot be deleted (the database would
    silently erase the customer from those invoices).
"""
from __future__ import annotations

import re

import pandas as pd
import streamlit as st

import config
from core.db import DatabaseError, execute, run_query, run_transaction

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)

# Persian (۰-۹) and Arabic-Indic (٠-٩) digits -> Latin digits
_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


# ---------------------------------------------------------------------------
# Input cleaning
# ---------------------------------------------------------------------------
def _name(value, label: str) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise DatabaseError(f"«{label}» نباید خالی باشد.")
    return text


def _national_id(value) -> str | None:
    text = re.sub(r"[\s\-]", "", str(value or "").translate(_TO_LATIN))
    if not text:
        return None
    if not re.fullmatch(r"\d{10}", text):
        raise DatabaseError("کد ملی باید دقیقاً ۱۰ رقم باشد.")
    return text


def _phone(value) -> str | None:
    text = re.sub(r"[\s\-()]", "", str(value or "").translate(_TO_LATIN))
    if not text:
        return None
    if not re.fullmatch(r"\+?\d{7,15}", text):
        raise DatabaseError(
            "شمارهٔ تلفن باید فقط رقم باشد (۷ تا ۱۵ رقم؛ می‌تواند با + شروع شود).")
    return text


def _insurance(value) -> int | None:
    return None if value is None else int(value)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
@_cached
def list_customers() -> pd.DataFrame:
    sql = """
    SELECT c.customer_id, c.first_name, c.last_name, c.national_id, c.phone,
           c.insurance_id, i.name AS insurance_name,
           (SELECT COUNT(*) FROM Sale s
             WHERE s.customer_id = c.customer_id) AS sale_count,
           (SELECT COALESCE(SUM(s.total_amount), 0) FROM Sale s
             WHERE s.customer_id = c.customer_id) AS sale_total
    FROM Customer c
    LEFT JOIN Insurance i ON i.insurance_id = c.insurance_id
    ORDER BY c.last_name, c.first_name
    """
    return run_query(sql)


@_cached
def list_customer_sales(customer_id: int) -> pd.DataFrame:
    sql = """
    SELECT sale_id, sale_date, has_prescription, total_amount,
           patient_total, insurance_total
    FROM Sale
    WHERE customer_id = :id
    ORDER BY sale_date DESC, sale_id DESC
    """
    return run_query(sql, {"id": int(customer_id)})


@_cached
def list_insurance_overview() -> pd.DataFrame:
    sql = """
    SELECT i.insurance_id, i.name,
           (SELECT COUNT(*) FROM Customer c
             WHERE c.insurance_id = i.insurance_id) AS customer_count,
           (SELECT COUNT(*) FROM DrugInsuranceCoverage v
             WHERE v.insurance_id = i.insurance_id) AS drug_count,
           (SELECT AVG(v.coverage_percent) FROM DrugInsuranceCoverage v
             WHERE v.insurance_id = i.insurance_id) AS avg_coverage
    FROM Insurance i
    ORDER BY i.name
    """
    return run_query(sql)


@_cached
def list_insurance_customers(insurance_id: int) -> pd.DataFrame:
    sql = """
    SELECT customer_id, first_name, last_name, national_id, phone
    FROM Customer
    WHERE insurance_id = :id
    ORDER BY last_name, first_name
    """
    return run_query(sql, {"id": int(insurance_id)})


@_cached
def list_insurance_coverage(insurance_id: int) -> pd.DataFrame:
    sql = """
    SELECT d.name AS drug_name, c.name AS category_name, v.coverage_percent
    FROM DrugInsuranceCoverage v
    JOIN Drug     d ON d.drug_id     = v.drug_id
    JOIN Category c ON c.category_id = d.category_id
    WHERE v.insurance_id = :id
    ORDER BY d.name
    """
    return run_query(sql, {"id": int(insurance_id)})


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
_DUPLICATE = "مشتری‌ای با این کد ملی قبلاً ثبت شده است."
_BAD_INSURANCE = "بیمهٔ انتخاب‌شده معتبر نیست."


def create_customer(first_name: str, last_name: str, national_id: str = "",
                    phone: str = "", insurance_id: int | None = None) -> int:
    return execute(
        "INSERT INTO Customer (first_name, last_name, national_id, phone, insurance_id) "
        "VALUES (:first, :last, :nid, :phone, :ins)",
        {"first": _name(first_name, "نام"), "last": _name(last_name, "نام خانوادگی"),
         "nid": _national_id(national_id), "phone": _phone(phone),
         "ins": _insurance(insurance_id)},
        duplicate_msg=_DUPLICATE, in_use_msg=_BAD_INSURANCE,
    )


def update_customer(customer_id: int, first_name: str, last_name: str,
                    national_id: str = "", phone: str = "",
                    insurance_id: int | None = None) -> int:
    return execute(
        "UPDATE Customer SET first_name = :first, last_name = :last, "
        "national_id = :nid, phone = :phone, insurance_id = :ins "
        "WHERE customer_id = :id",
        {"id": int(customer_id), "first": _name(first_name, "نام"),
         "last": _name(last_name, "نام خانوادگی"),
         "nid": _national_id(national_id), "phone": _phone(phone),
         "ins": _insurance(insurance_id)},
        duplicate_msg=_DUPLICATE, in_use_msg=_BAD_INSURANCE,
    )


def delete_customer(customer_id: int) -> None:
    def work(conn):
        used = conn.execute(
            "SELECT COUNT(*) FROM Sale WHERE customer_id = :id",
            {"id": int(customer_id)},
        ).fetchone()[0]
        if used:
            raise DatabaseError(
                "برای این مشتری فاکتور فروش ثبت شده است و حذف نمی‌شود.")
        cursor = conn.execute("DELETE FROM Customer WHERE customer_id = :id",
                              {"id": int(customer_id)})
        if cursor.rowcount == 0:
            raise DatabaseError("این مشتری پیدا نشد؛ ممکن است قبلاً حذف شده باشد.")

    run_transaction(work)