"""Catalog data: categories, manufacturers, insurances, drugs, products, coverage.

Definitions:
  * Drug    = a drug entry that belongs to one category.
  * Product = a drug made by one manufacturer with a brand, dosage and form.
  * Coverage = the percentage an insurance pays for a drug.

Every write goes through core.db.execute (one transaction, foreign keys ON).
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from core.db import DatabaseError, execute, run_query

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)


# ---------------------------------------------------------------------------
# Input cleaning
# ---------------------------------------------------------------------------
def _required(value, label: str) -> str:
    """Trim, collapse repeated spaces, and refuse empty text."""
    text = " ".join(str(value or "").split())
    if not text:
        raise DatabaseError(f"«{label}» نباید خالی باشد.")
    return text


def _optional(value) -> str | None:
    """Short optional text: trimmed, empty becomes NULL."""
    text = " ".join(str(value or "").split())
    return text or None


def _note(value) -> str | None:
    """Long optional text (keeps line breaks): trimmed, empty becomes NULL."""
    text = str(value or "").strip()
    return text or None


# ---------------------------------------------------------------------------
# Reads (cached; cleared automatically after every write)
# ---------------------------------------------------------------------------
@_cached
def list_categories() -> pd.DataFrame:
    sql = """
    SELECT c.category_id, c.name, c.description,
           (SELECT COUNT(*) FROM Drug d WHERE d.category_id = c.category_id) AS drug_count
    FROM Category c
    ORDER BY c.name
    """
    return run_query(sql)


@_cached
def list_manufacturers() -> pd.DataFrame:
    sql = """
    SELECT m.manufacturer_id, m.name, m.country, m.phone,
           (SELECT COUNT(*) FROM Product p
             WHERE p.manufacturer_id = m.manufacturer_id) AS product_count
    FROM Manufacturer m
    ORDER BY m.name
    """
    return run_query(sql)


@_cached
def list_insurances() -> pd.DataFrame:
    sql = """
    SELECT i.insurance_id, i.name,
           (SELECT COUNT(*) FROM Customer c
             WHERE c.insurance_id = i.insurance_id) AS customer_count,
           (SELECT COUNT(*) FROM DrugInsuranceCoverage v
             WHERE v.insurance_id = i.insurance_id) AS coverage_count
    FROM Insurance i
    ORDER BY i.name
    """
    return run_query(sql)


@_cached
def list_drugs() -> pd.DataFrame:
    sql = """
    SELECT d.drug_id, d.name, d.category_id, c.name AS category_name,
           d.description, d.requires_prescription,
           (SELECT COUNT(*) FROM Product p WHERE p.drug_id = d.drug_id) AS product_count,
           (SELECT COUNT(*) FROM DrugInsuranceCoverage v
             WHERE v.drug_id = d.drug_id) AS coverage_count
    FROM Drug d
    JOIN Category c ON c.category_id = d.category_id
    ORDER BY d.name
    """
    return run_query(sql)


@_cached
def list_products(today: str) -> pd.DataFrame:
    """Products with usage counts and sellable stock (non-expired batches)."""
    sql = """
    SELECT p.product_id, p.drug_id, d.name AS drug_name,
           d.category_id, c.name AS category_name,
           p.manufacturer_id, m.name AS manufacturer_name,
           p.brand_name, p.dosage, p.dosage_form, d.requires_prescription,
           (SELECT COUNT(*) FROM Batch b
             WHERE b.product_id = p.product_id) AS batch_count,
           (SELECT COUNT(*) FROM PurchaseItem pit
             WHERE pit.product_id = p.product_id) AS purchase_item_count,
           (SELECT COALESCE(SUM(b.current_stock), 0) FROM Batch b
             WHERE b.product_id = p.product_id
               AND b.expiry_date >= :today) AS sellable_stock
    FROM Product p
    JOIN Drug         d ON d.drug_id         = p.drug_id
    JOIN Category     c ON c.category_id     = d.category_id
    JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
    ORDER BY d.name, p.brand_name, p.dosage
    """
    return run_query(sql, {"today": today})


@_cached
def list_coverage(drug_id: int) -> pd.DataFrame:
    sql = """
    SELECT v.insurance_id, i.name AS insurance_name, v.coverage_percent
    FROM DrugInsuranceCoverage v
    JOIN Insurance i ON i.insurance_id = v.insurance_id
    WHERE v.drug_id = :drug_id
    ORDER BY i.name
    """
    return run_query(sql, {"drug_id": int(drug_id)})


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------
def create_category(name: str, description: str = "") -> int:
    return execute(
        "INSERT INTO Category (name, description) VALUES (:name, :description)",
        {"name": _required(name, "نام"), "description": _note(description)},
        duplicate_msg="دسته‌بندی‌ای با این نام قبلاً ثبت شده است.",
    )


def update_category(category_id: int, name: str, description: str = "") -> int:
    return execute(
        "UPDATE Category SET name = :name, description = :description "
        "WHERE category_id = :id",
        {"id": int(category_id), "name": _required(name, "نام"),
         "description": _note(description)},
        duplicate_msg="دسته‌بندی‌ای با این نام قبلاً ثبت شده است.",
    )


def delete_category(category_id: int) -> int:
    return execute(
        "DELETE FROM Category WHERE category_id = :id", {"id": int(category_id)},
        in_use_msg="این دسته‌بندی دارای دارو است و حذف نمی‌شود.",
    )


# ---------------------------------------------------------------------------
# Manufacturers
# ---------------------------------------------------------------------------
def create_manufacturer(name: str, country: str = "", phone: str = "") -> int:
    return execute(
        "INSERT INTO Manufacturer (name, country, phone) "
        "VALUES (:name, :country, :phone)",
        {"name": _required(name, "نام"), "country": _optional(country),
         "phone": _optional(phone)},
        duplicate_msg="تولیدکننده‌ای با این نام قبلاً ثبت شده است.",
    )


def update_manufacturer(manufacturer_id: int, name: str, country: str = "",
                        phone: str = "") -> int:
    return execute(
        "UPDATE Manufacturer SET name = :name, country = :country, phone = :phone "
        "WHERE manufacturer_id = :id",
        {"id": int(manufacturer_id), "name": _required(name, "نام"),
         "country": _optional(country), "phone": _optional(phone)},
        duplicate_msg="تولیدکننده‌ای با این نام قبلاً ثبت شده است.",
    )


def delete_manufacturer(manufacturer_id: int) -> int:
    return execute(
        "DELETE FROM Manufacturer WHERE manufacturer_id = :id",
        {"id": int(manufacturer_id)},
        in_use_msg="این تولیدکننده دارای محصول است و حذف نمی‌شود.",
    )


# ---------------------------------------------------------------------------
# Insurances
# ---------------------------------------------------------------------------
def create_insurance(name: str) -> int:
    return execute(
        "INSERT INTO Insurance (name) VALUES (:name)",
        {"name": _required(name, "نام")},
        duplicate_msg="بیمه‌ای با این نام قبلاً ثبت شده است.",
    )


def update_insurance(insurance_id: int, name: str) -> int:
    return execute(
        "UPDATE Insurance SET name = :name WHERE insurance_id = :id",
        {"id": int(insurance_id), "name": _required(name, "نام")},
        duplicate_msg="بیمه‌ای با این نام قبلاً ثبت شده است.",
    )


def delete_insurance(insurance_id: int) -> int:
    # The database would silently set Customer.insurance_id to NULL, which
    # would change customer data without anyone noticing. So we block it.
    used = run_query(
        "SELECT COUNT(*) AS n FROM Customer WHERE insurance_id = :id",
        {"id": int(insurance_id)},
    ).iloc[0]["n"]
    if used:
        raise DatabaseError("این بیمه برای مشتریان ثبت شده است و حذف نمی‌شود.")
    return execute(
        "DELETE FROM Insurance WHERE insurance_id = :id", {"id": int(insurance_id)},
        in_use_msg="این بیمه دارای پوشش دارویی است و حذف نمی‌شود.",
    )


# ---------------------------------------------------------------------------
# Drugs
# ---------------------------------------------------------------------------
def _check_drug_duplicate(name: str, category_id: int, exclude_id: int = -1) -> None:
    found = run_query(
        "SELECT drug_id FROM Drug WHERE lower(name) = lower(:name) "
        "AND category_id = :cid AND drug_id <> :exclude",
        {"name": name, "cid": int(category_id), "exclude": int(exclude_id)},
    )
    if not found.empty:
        raise DatabaseError("دارویی با همین نام در این دسته‌بندی قبلاً ثبت شده است.")


def create_drug(name: str, category_id: int, requires_prescription: bool = False,
                description: str = "") -> int:
    clean_name = _required(name, "نام دارو")
    _check_drug_duplicate(clean_name, category_id)
    return execute(
        "INSERT INTO Drug (category_id, name, description, requires_prescription) "
        "VALUES (:cid, :name, :description, :rx)",
        {"cid": int(category_id), "name": clean_name,
         "description": _note(description), "rx": 1 if requires_prescription else 0},
    )


def update_drug(drug_id: int, name: str, category_id: int,
                requires_prescription: bool = False, description: str = "") -> int:
    clean_name = _required(name, "نام دارو")
    _check_drug_duplicate(clean_name, category_id, exclude_id=drug_id)
    return execute(
        "UPDATE Drug SET category_id = :cid, name = :name, "
        "description = :description, requires_prescription = :rx "
        "WHERE drug_id = :id",
        {"id": int(drug_id), "cid": int(category_id), "name": clean_name,
         "description": _note(description), "rx": 1 if requires_prescription else 0},
    )


def delete_drug(drug_id: int) -> int:
    return execute(
        "DELETE FROM Drug WHERE drug_id = :id", {"id": int(drug_id)},
        in_use_msg="این دارو دارای محصول یا پوشش بیمه‌ای است و حذف نمی‌شود.",
    )


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
_PRODUCT_DUPLICATE = (
    "این محصول (دارو، تولیدکننده، نام تجاری، دوز و شکل دارویی یکسان) "
    "قبلاً ثبت شده است."
)


def create_product(drug_id: int, manufacturer_id: int, brand_name: str,
                   dosage: str, dosage_form: str) -> int:
    return execute(
        "INSERT INTO Product (drug_id, manufacturer_id, brand_name, dosage, dosage_form) "
        "VALUES (:drug_id, :manufacturer_id, :brand_name, :dosage, :dosage_form)",
        {"drug_id": int(drug_id), "manufacturer_id": int(manufacturer_id),
         "brand_name": _optional(brand_name),   # blank -> NULL (never '')
         "dosage": _required(dosage, "دوز"),
         "dosage_form": _required(dosage_form, "شکل دارویی")},
        duplicate_msg=_PRODUCT_DUPLICATE,
    )


def update_product(product_id: int, drug_id: int, manufacturer_id: int,
                   brand_name: str, dosage: str, dosage_form: str) -> int:
    return execute(
        "UPDATE Product SET drug_id = :drug_id, manufacturer_id = :manufacturer_id, "
        "brand_name = :brand_name, dosage = :dosage, dosage_form = :dosage_form "
        "WHERE product_id = :id",
        {"id": int(product_id), "drug_id": int(drug_id),
         "manufacturer_id": int(manufacturer_id),
         "brand_name": _optional(brand_name),
         "dosage": _required(dosage, "دوز"),
         "dosage_form": _required(dosage_form, "شکل دارویی")},
        duplicate_msg=_PRODUCT_DUPLICATE,
    )


def delete_product(product_id: int) -> int:
    return execute(
        "DELETE FROM Product WHERE product_id = :id", {"id": int(product_id)},
        in_use_msg="این محصول در خرید یا سری ساخت استفاده شده و حذف نمی‌شود.",
    )


# ---------------------------------------------------------------------------
# Insurance coverage (per drug)
# ---------------------------------------------------------------------------
def set_coverage(insurance_id: int, drug_id: int, percent: float) -> int:
    """Insert the coverage, or update it when it already exists."""
    if percent is None or not 0 <= float(percent) <= 100:
        raise DatabaseError("درصد پوشش باید بین ۰ و ۱۰۰ باشد.")
    return execute(
        "INSERT INTO DrugInsuranceCoverage (insurance_id, drug_id, coverage_percent) "
        "VALUES (:insurance_id, :drug_id, :percent) "
        "ON CONFLICT(insurance_id, drug_id) "
        "DO UPDATE SET coverage_percent = excluded.coverage_percent",
        {"insurance_id": int(insurance_id), "drug_id": int(drug_id),
         "percent": float(percent)},
    )


def remove_coverage(insurance_id: int, drug_id: int) -> int:
    return execute(
        "DELETE FROM DrugInsuranceCoverage "
        "WHERE insurance_id = :insurance_id AND drug_id = :drug_id",
        {"insurance_id": int(insurance_id), "drug_id": int(drug_id)},
    )