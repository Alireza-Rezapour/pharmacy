"""All read-only SQL queries used by the dashboard.

Definitions used throughout:
  * Drug     = a drug entry (Drug table)
  * Product  = drug + manufacturer + brand + dosage + form (Product table)
  * Batch    = one received lot of a product, with its own stock and expiry
  * "Sellable" stock = current_stock of batches that are NOT expired
    (expiry_date >= today).
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from core.db import run_query

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)


@_cached
def get_kpis(today: str) -> dict:
    """All headline numbers in one round-trip to the database."""
    sql = """
    SELECT
        (SELECT COUNT(*) FROM Drug)     AS drug_count,
        (SELECT COUNT(*) FROM Product)  AS product_count,
        (SELECT COUNT(*) FROM Customer) AS customer_count,
        (SELECT COUNT(DISTINCT product_id) FROM Batch
          WHERE current_stock > 0 AND expiry_date >= :today) AS products_in_stock,
        (SELECT COUNT(*) FROM Batch
          WHERE current_stock > 0 AND expiry_date >= :today) AS active_batches,
        (SELECT COUNT(*) FROM Sale
          WHERE sale_date >= :today AND sale_date < date(:today, '+1 day')) AS sales_count_today,
        (SELECT COALESCE(SUM(total_amount), 0) FROM Sale
          WHERE sale_date >= :today AND sale_date < date(:today, '+1 day')) AS sales_amount_today,
        (SELECT COALESCE(SUM(patient_total), 0) FROM Sale
          WHERE sale_date >= :today AND sale_date < date(:today, '+1 day')) AS patient_today,
        (SELECT COALESCE(SUM(insurance_total), 0) FROM Sale
          WHERE sale_date >= :today AND sale_date < date(:today, '+1 day')) AS insurance_today,
        (SELECT COALESCE(SUM(current_stock * unit_sale_price), 0) FROM Batch
          WHERE current_stock > 0 AND expiry_date >= :today) AS inventory_value
    """
    row = run_query(sql, {"today": today}).iloc[0]
    return {key: int(row[key]) for key in row.index}


@_cached
def get_sales_bounds() -> tuple:
    """First and last day that has at least one sale, or (None, None)."""
    sql = """
    SELECT MIN(date(sale_date)) AS first_day, MAX(date(sale_date)) AS last_day
    FROM Sale
    """
    row = run_query(sql).iloc[0]
    if row["first_day"] is None or pd.isna(row["first_day"]):
        return None, None
    return str(row["first_day"]), str(row["last_day"])


@_cached
def get_daily_sales(start: str, end: str) -> pd.DataFrame:
    """Sales aggregated per day between two dates (inclusive)."""
    sql = """
    SELECT date(sale_date)            AS day,
           COUNT(*)                   AS invoice_count,
           SUM(total_amount)          AS total_amount,
           SUM(patient_total)         AS patient_total,
           SUM(insurance_total)       AS insurance_total
    FROM Sale
    WHERE sale_date >= :start AND sale_date < date(:end, '+1 day')
    GROUP BY date(sale_date)
    ORDER BY day
    """
    return run_query(sql, {"start": start, "end": end})


@_cached
def get_inventory_by_category(today: str) -> pd.DataFrame:
    """Sellable stock (units and approximate value) per drug category."""
    sql = """
    SELECT c.name                                   AS category,
           SUM(b.current_stock)                     AS units,
           SUM(b.current_stock * b.unit_sale_price) AS stock_value
    FROM Batch b
    JOIN Product  p ON p.product_id  = b.product_id
    JOIN Drug     d ON d.drug_id     = p.drug_id
    JOIN Category c ON c.category_id = d.category_id
    WHERE b.current_stock > 0 AND b.expiry_date >= :today
    GROUP BY c.category_id
    ORDER BY stock_value DESC
    """
    return run_query(sql, {"today": today})


@_cached
def get_low_stock(today: str, threshold: int) -> pd.DataFrame:
    """Products whose sellable stock is at or below the threshold.

    Only products that have at least one batch on record are considered,
    so products that were never purchased do not clutter the list.
    """
    sql = """
    SELECT d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
           m.name AS manufacturer,
           COALESCE(SUM(CASE WHEN b.expiry_date >= :today
                        THEN b.current_stock ELSE 0 END), 0) AS sellable_stock
    FROM Product p
    JOIN Drug         d ON d.drug_id         = p.drug_id
    JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
    JOIN Batch        b ON b.product_id      = p.product_id
    GROUP BY p.product_id
    HAVING sellable_stock <= :threshold
    ORDER BY sellable_stock ASC, d.name ASC
    """
    return run_query(sql, {"today": today, "threshold": threshold})


@_cached
def get_near_expiry_batches(today: str, until: str) -> pd.DataFrame:
    """Batches with stock that expire between today and `until` (inclusive)."""
    sql = """
    SELECT d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
           b.batch_number, b.expiry_date, b.current_stock, b.unit_sale_price
    FROM Batch b
    JOIN Product p ON p.product_id = b.product_id
    JOIN Drug    d ON d.drug_id    = p.drug_id
    WHERE b.current_stock > 0
      AND b.expiry_date >= :today AND b.expiry_date <= :until
    ORDER BY b.expiry_date ASC, d.name ASC
    """
    return run_query(sql, {"today": today, "until": until})


@_cached
def get_expired_batches(today: str) -> pd.DataFrame:
    """Batches that are already expired but still have stock."""
    sql = """
    SELECT d.name AS drug_name, p.brand_name, p.dosage, p.dosage_form,
           b.batch_number, b.expiry_date, b.current_stock, b.unit_sale_price
    FROM Batch b
    JOIN Product p ON p.product_id = b.product_id
    JOIN Drug    d ON d.drug_id    = p.drug_id
    WHERE b.current_stock > 0 AND b.expiry_date < :today
    ORDER BY b.expiry_date ASC, d.name ASC
    """
    return run_query(sql, {"today": today})


@_cached
def get_recent_sales(limit: int) -> pd.DataFrame:
    """Most recent invoices with customer name (NULL when no customer)."""
    sql = """
    SELECT s.sale_id, s.sale_date,
           c.first_name || ' ' || c.last_name AS customer,
           s.has_prescription, s.total_amount, s.patient_total, s.insurance_total
    FROM Sale s
    LEFT JOIN Customer c ON c.customer_id = s.customer_id
    ORDER BY s.sale_date DESC, s.sale_id DESC
    LIMIT :limit
    """
    return run_query(sql, {"limit": limit})