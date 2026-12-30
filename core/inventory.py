"""Inventory: stock per product, batches, batch editing and write-offs.

Definitions:
  * Batch (سری ساخت) = one received lot of a product with its own stock,
    expiry date and selling price. It is created by a purchase.
  * Sellable stock = stock of batches that are NOT expired.
  * Stock identity (checked on screen):
        current_stock = purchased quantity - quantity sold from the batch
                        - quantity written off (StockAdjustment)
"""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import streamlit as st

import config
from core.db import DatabaseError, run_query, run_transaction

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)

# Batch statuses
BATCH_OK = "قابل فروش"
BATCH_NEAR = "نزدیک به انقضا"
BATCH_EXPIRED = "منقضی"
BATCH_EMPTY = "تمام‌شده"

# Product statuses
PRODUCT_OK = "عادی"
PRODUCT_LOW = "کمبود موجودی"
PRODUCT_OUT = "ناموجود"
PRODUCT_NO_BATCH = "بدون سری ساخت"

# Write-off reasons: database value -> Persian label
REASONS = {
    "expired": "منقضی‌شده",
    "damaged": "آسیب‌دیده یا شکسته",
    "lost": "مفقود‌شده",
    "other": "سایر",
}


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
@_cached
def list_product_stock(today: str, until: str) -> pd.DataFrame:
    """One row per product with its stock figures.

    `today` splits sellable from expired stock; `until` is the end of the
    "near expiry" window.
    """
    sql = """
    SELECT p.product_id, d.name AS drug_name, p.brand_name, p.dosage,
           p.dosage_form, m.name AS manufacturer_name, c.name AS category_name,
           COUNT(b.batch_id) AS batch_count,
           COALESCE(SUM(CASE WHEN b.expiry_date >= :today
                             THEN b.current_stock ELSE 0 END), 0) AS sellable_stock,
           COALESCE(SUM(CASE WHEN b.expiry_date >= :today AND b.expiry_date <= :until
                             THEN b.current_stock ELSE 0 END), 0) AS near_expiry_stock,
           COALESCE(SUM(CASE WHEN b.expiry_date < :today
                             THEN b.current_stock ELSE 0 END), 0) AS expired_stock,
           COALESCE(SUM(CASE WHEN b.expiry_date >= :today
                             THEN b.current_stock * b.unit_sale_price ELSE 0 END), 0) AS stock_value,
           MIN(CASE WHEN b.current_stock > 0 AND b.expiry_date >= :today
                    THEN b.expiry_date END) AS next_expiry
    FROM Product p
    JOIN Drug         d ON d.drug_id         = p.drug_id
    JOIN Category     c ON c.category_id     = d.category_id
    JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
    LEFT JOIN Batch   b ON b.product_id      = p.product_id
    GROUP BY p.product_id
    ORDER BY d.name, p.brand_name, p.dosage
    """
    return run_query(sql, {"today": today, "until": until})


@_cached
def list_batches() -> pd.DataFrame:
    """Every batch with its purchase, supplier, sold and written-off quantity."""
    sql = """
    SELECT b.batch_id, b.product_id, d.name AS drug_name, p.brand_name,
           p.dosage, p.dosage_form, m.name AS manufacturer_name,
           b.batch_number, b.received_date, b.expiry_date,
           b.current_stock, b.unit_sale_price,
           pit.quantity AS purchased_quantity, pit.unit_purchase_price,
           pu.purchase_id, s.name AS supplier_name,
           (SELECT COALESCE(SUM(si.quantity), 0) FROM SaleItem si
             WHERE si.batch_id = b.batch_id) AS sold_quantity,
           (SELECT COALESCE(SUM(sa.quantity), 0) FROM StockAdjustment sa
             WHERE sa.batch_id = b.batch_id) AS adjusted_quantity
    FROM Batch b
    JOIN Product      p   ON p.product_id         = b.product_id
    JOIN Drug         d   ON d.drug_id            = p.drug_id
    JOIN Manufacturer m   ON m.manufacturer_id    = p.manufacturer_id
    JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
    JOIN Purchase     pu  ON pu.purchase_id       = pit.purchase_id
    JOIN Supplier     s   ON s.supplier_id        = pu.supplier_id
    ORDER BY b.expiry_date ASC, d.name ASC, b.batch_number ASC
    """
    return run_query(sql)


@_cached
def list_adjustments() -> pd.DataFrame:
    """All write-offs, newest first, with the batch purchase price (for cost)."""
    sql = """
    SELECT sa.adjustment_id, sa.batch_id, sa.quantity, sa.reason, sa.note,
           sa.adjusted_at, d.name AS drug_name, p.brand_name, p.dosage,
           p.dosage_form, m.name AS manufacturer_name, b.batch_number,
           b.expiry_date, pit.unit_purchase_price
    FROM StockAdjustment sa
    JOIN Batch        b   ON b.batch_id           = sa.batch_id
    JOIN Product      p   ON p.product_id         = b.product_id
    JOIN Drug         d   ON d.drug_id            = p.drug_id
    JOIN Manufacturer m   ON m.manufacturer_id    = p.manufacturer_id
    JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
    ORDER BY sa.adjusted_at DESC, sa.adjustment_id DESC
    """
    return run_query(sql)


# ---------------------------------------------------------------------------
# Status columns (calculated in pandas so the rules are easy to read)
# ---------------------------------------------------------------------------
def add_batch_status(df: pd.DataFrame, today: date, near_days: int) -> pd.DataFrame:
    """Adds: days_to_expiry, status, mismatch (stock identity broken)."""
    out = df.copy()
    out["days_to_expiry"] = (
        pd.to_datetime(out["expiry_date"]) - pd.Timestamp(today)
    ).dt.days
    status = pd.Series(BATCH_OK, index=out.index, dtype="object")
    status = status.mask(out["days_to_expiry"] <= near_days, BATCH_NEAR)
    status = status.mask(out["days_to_expiry"] < 0, BATCH_EXPIRED)
    status = status.mask(out["current_stock"] == 0, BATCH_EMPTY)   # strongest rule
    out["status"] = status
    out["mismatch"] = (
        out["purchased_quantity"] - out["sold_quantity"] - out["adjusted_quantity"]
    ) != out["current_stock"]
    return out


def add_product_status(df: pd.DataFrame, low_threshold: int) -> pd.DataFrame:
    """Adds: status for each product."""
    out = df.copy()
    status = pd.Series(PRODUCT_OK, index=out.index, dtype="object")
    status = status.mask(out["sellable_stock"] <= low_threshold, PRODUCT_LOW)
    status = status.mask(out["sellable_stock"] == 0, PRODUCT_OUT)
    status = status.mask(out["batch_count"] == 0, PRODUCT_NO_BATCH)
    out["status"] = status
    return out


# ---------------------------------------------------------------------------
# Writing: batches
# ---------------------------------------------------------------------------
def update_batch(batch_id: int, batch_number: str, expiry_date: date,
                 unit_sale_price: int) -> None:
    """Edit the batch number, expiry date and selling price of ONE batch.

    Stock, product and received date are never changed here.
    """
    number = " ".join(str(batch_number or "").split())
    if not number:
        raise DatabaseError("«شماره سری» نباید خالی باشد.")
    if not isinstance(expiry_date, date):
        raise DatabaseError("تاریخ انقضا را وارد کنید.")
    price = int(unit_sale_price)
    if price < 0:
        raise DatabaseError("قیمت فروش نمی‌تواند منفی باشد.")

    def work(conn):
        row = conn.execute(
            "SELECT product_id, received_date FROM Batch WHERE batch_id = :id",
            {"id": int(batch_id)},
        ).fetchone()
        if row is None:
            raise DatabaseError("این سری ساخت پیدا نشد؛ ممکن است حذف شده باشد.")
        product_id, received = row
        if expiry_date.isoformat() <= received:
            raise DatabaseError("تاریخ انقضا باید بعد از تاریخ دریافت سری باشد.")
        taken = conn.execute(
            "SELECT 1 FROM Batch WHERE product_id = :p AND batch_number = :b "
            "AND batch_id <> :id",
            {"p": product_id, "b": number, "id": int(batch_id)},
        ).fetchone()
        if taken:
            raise DatabaseError("این شمارهٔ سری برای همین محصول قبلاً ثبت شده است.")
        conn.execute(
            "UPDATE Batch SET batch_number = :b, expiry_date = :exp, "
            "unit_sale_price = :price WHERE batch_id = :id",
            {"b": number, "exp": expiry_date.isoformat(), "price": price,
             "id": int(batch_id)},
        )

    run_transaction(
        work,
        duplicate_msg="این شمارهٔ سری برای همین محصول قبلاً ثبت شده است.",
    )


# ---------------------------------------------------------------------------
# Writing: write-offs (StockAdjustment)
# The database triggers reduce / restore Batch.current_stock automatically.
# ---------------------------------------------------------------------------
def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def create_adjustment(batch_id: int, quantity: int, reason: str, note: str,
                      moment: datetime) -> int:
    """Write off `quantity` units of one batch."""
    if reason not in REASONS:
        raise DatabaseError("علت ضایعات را انتخاب کنید.")
    units = int(quantity)
    if units <= 0:
        raise DatabaseError("تعداد باید بیشتر از صفر باشد.")
    text = str(note or "").strip() or None

    def work(conn):
        row = conn.execute(
            "SELECT current_stock FROM Batch WHERE batch_id = :id",
            {"id": int(batch_id)},
        ).fetchone()
        if row is None:
            raise DatabaseError("این سری ساخت پیدا نشد.")
        if units > row[0]:
            raise DatabaseError(f"تعداد از موجودی سری ({row[0]} واحد) بیشتر است.")
        cursor = conn.execute(
            "INSERT INTO StockAdjustment (batch_id, quantity, reason, note, adjusted_at) "
            "VALUES (:b, :q, :r, :n, :at)",
            {"b": int(batch_id), "q": units, "r": reason, "n": text,
             "at": _stamp(moment)},
        )
        return cursor.lastrowid

    return run_transaction(work)


def delete_adjustment(adjustment_id: int) -> None:
    """Undo a write-off (the trigger puts the quantity back into the batch)."""
    def work(conn):
        cursor = conn.execute(
            "DELETE FROM StockAdjustment WHERE adjustment_id = :id",
            {"id": int(adjustment_id)},
        )
        if cursor.rowcount == 0:
            raise DatabaseError("این ثبت پیدا نشد؛ ممکن است قبلاً حذف شده باشد.")

    run_transaction(work)


def write_off_expired(today: date, moment: datetime) -> tuple[int, int]:
    """Write off the whole remaining stock of every expired batch.

    Returns (number of batches, number of units).
    """
    def work(conn):
        rows = conn.execute(
            "SELECT batch_id, current_stock FROM Batch "
            "WHERE current_stock > 0 AND expiry_date < :today",
            {"today": today.isoformat()},
        ).fetchall()
        for batch_id, stock in rows:
            conn.execute(
                "INSERT INTO StockAdjustment (batch_id, quantity, reason, note, adjusted_at) "
                "VALUES (:b, :q, 'expired', :n, :at)",
                {"b": batch_id, "q": stock, "n": "ثبت گروهی سری‌های منقضی",
                 "at": _stamp(moment)},
            )
        return len(rows), sum(stock for _, stock in rows)

    return run_transaction(work)