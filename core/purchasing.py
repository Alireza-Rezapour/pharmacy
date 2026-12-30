"""Suppliers and purchases (stock receiving).

A purchase has several items. Every purchase item creates exactly one batch,
which is how stock enters the pharmacy:

    Purchase -> PurchaseItem -> Batch (current_stock = purchased quantity)

The database triggers keep Purchase.total_amount up to date, so we never
calculate it ourselves.
"""
from __future__ import annotations

import re
from datetime import date

import pandas as pd
import streamlit as st

import config
from core.db import DatabaseError, execute, run_query, run_transaction

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)


# ---------------------------------------------------------------------------
# Input cleaning
# ---------------------------------------------------------------------------
def _required(value, label: str) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise DatabaseError(f"«{label}» نباید خالی باشد.")
    return text


def _optional(value) -> str | None:
    text = " ".join(str(value or "").split())
    return text or None


def _note(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def _clean_email(value) -> str | None:
    email = _optional(value)
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise DatabaseError("قالب ایمیل درست نیست.")
    return email


# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------
@_cached
def list_suppliers() -> pd.DataFrame:
    sql = """
    SELECT s.supplier_id, s.name, s.phone, s.email, s.address,
           (SELECT COUNT(*) FROM Purchase p
             WHERE p.supplier_id = s.supplier_id) AS purchase_count,
           (SELECT COALESCE(SUM(p.total_amount), 0) FROM Purchase p
             WHERE p.supplier_id = s.supplier_id) AS purchase_total
    FROM Supplier s
    ORDER BY s.name
    """
    return run_query(sql)


def create_supplier(name: str, phone: str = "", email: str = "",
                    address: str = "") -> int:
    return execute(
        "INSERT INTO Supplier (name, phone, email, address) "
        "VALUES (:name, :phone, :email, :address)",
        {"name": _required(name, "نام"), "phone": _optional(phone),
         "email": _clean_email(email), "address": _note(address)},
    )


def update_supplier(supplier_id: int, name: str, phone: str = "",
                    email: str = "", address: str = "") -> int:
    return execute(
        "UPDATE Supplier SET name = :name, phone = :phone, email = :email, "
        "address = :address WHERE supplier_id = :id",
        {"id": int(supplier_id), "name": _required(name, "نام"),
         "phone": _optional(phone), "email": _clean_email(email),
         "address": _note(address)},
    )


def delete_supplier(supplier_id: int) -> int:
    return execute(
        "DELETE FROM Supplier WHERE supplier_id = :id", {"id": int(supplier_id)},
        in_use_msg="این تأمین‌کننده دارای خرید است و حذف نمی‌شود.",
    )


# ---------------------------------------------------------------------------
# Purchases: reading
# ---------------------------------------------------------------------------
@_cached
def list_purchases() -> pd.DataFrame:
    """All purchases, newest first, with item count and how many sale lines
    already used stock from them (those purchases cannot be deleted)."""
    sql = """
    SELECT p.purchase_id, p.purchase_date, p.supplier_id,
           s.name AS supplier_name, p.total_amount,
           (SELECT COUNT(*) FROM PurchaseItem pit
             WHERE pit.purchase_id = p.purchase_id) AS item_count,
           (SELECT COUNT(*) FROM SaleItem si
              JOIN Batch b         ON b.batch_id = si.batch_id
              JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
             WHERE pit.purchase_id = p.purchase_id) AS sold_line_count
    FROM Purchase p
    JOIN Supplier s ON s.supplier_id = p.supplier_id
    ORDER BY p.purchase_date DESC, p.purchase_id DESC
    """
    return run_query(sql)


@_cached
def get_purchase_items(purchase_id: int) -> pd.DataFrame:
    sql = """
    SELECT pit.purchase_item_id, d.name AS drug_name, p.brand_name,
           p.dosage, p.dosage_form, m.name AS manufacturer_name,
           pit.quantity, pit.unit_purchase_price,
           b.batch_number, b.expiry_date, b.current_stock, b.unit_sale_price
    FROM PurchaseItem pit
    JOIN Product      p ON p.product_id      = pit.product_id
    JOIN Drug         d ON d.drug_id         = p.drug_id
    JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
    LEFT JOIN Batch   b ON b.purchase_item_id = pit.purchase_item_id
    WHERE pit.purchase_id = :id
    ORDER BY pit.purchase_item_id
    """
    return run_query(sql, {"id": int(purchase_id)})


def batch_exists(product_id: int, batch_number: str) -> bool:
    """True when this product already has a batch with this number."""
    found = run_query(
        "SELECT 1 FROM Batch WHERE product_id = :p AND batch_number = :b",
        {"p": int(product_id), "b": " ".join(str(batch_number).split())},
    )
    return not found.empty


# ---------------------------------------------------------------------------
# Purchases: writing
# ---------------------------------------------------------------------------
def _validate_lines(purchase_date: date, lines: list[dict]) -> list[dict]:
    """Check every line and return cleaned copies. Raises DatabaseError."""
    if not lines:
        raise DatabaseError("فاکتور خرید باید دست‌کم یک قلم داشته باشد.")
    cleaned, seen = [], set()
    for number, line in enumerate(lines, start=1):
        batch = _required(line["batch_number"], f"شماره سری (ردیف {number})")
        quantity = int(line["quantity"])
        buy_price = int(line["unit_purchase_price"])
        sell_price = int(line["unit_sale_price"])
        expiry = line["expiry_date"]
        if quantity <= 0:
            raise DatabaseError(f"ردیف {number}: تعداد باید بیشتر از صفر باشد.")
        if buy_price < 0 or sell_price < 0:
            raise DatabaseError(f"ردیف {number}: قیمت نمی‌تواند منفی باشد.")
        if not isinstance(expiry, date) or expiry <= purchase_date:
            raise DatabaseError(
                f"ردیف {number}: تاریخ انقضا باید بعد از تاریخ خرید باشد.")
        identity = (int(line["product_id"]), batch.lower())
        if identity in seen:
            raise DatabaseError(
                f"ردیف {number}: شمارهٔ سری «{batch}» برای این محصول تکراری است.")
        seen.add(identity)
        cleaned.append({
            "product_id": int(line["product_id"]), "quantity": quantity,
            "unit_purchase_price": buy_price, "unit_sale_price": sell_price,
            "batch_number": batch, "expiry_date": expiry.isoformat(),
        })
    return cleaned


def create_purchase(supplier_id: int, purchase_date: date,
                    lines: list[dict]) -> tuple[int, int]:
    """Save a purchase, its items and their batches in ONE transaction.

    Each line needs: product_id, quantity, unit_purchase_price, unit_sale_price,
    batch_number, expiry_date (a date). Returns (purchase_id, total_amount).
    """
    cleaned = _validate_lines(purchase_date, lines)
    received = purchase_date.isoformat()

    def work(conn):
        cursor = conn.execute(
            "INSERT INTO Purchase (supplier_id, purchase_date) VALUES (:s, :d)",
            {"s": int(supplier_id), "d": received},
        )
        purchase_id = cursor.lastrowid
        for number, line in enumerate(cleaned, start=1):
            taken = conn.execute(
                "SELECT 1 FROM Batch WHERE product_id = :p AND batch_number = :b",
                {"p": line["product_id"], "b": line["batch_number"]},
            ).fetchone()
            if taken:
                raise DatabaseError(
                    f"ردیف {number}: شمارهٔ سری «{line['batch_number']}» "
                    "برای این محصول قبلاً ثبت شده است.")
            item = conn.execute(
                "INSERT INTO PurchaseItem (purchase_id, product_id, quantity, "
                "unit_purchase_price) VALUES (:pu, :p, :q, :price)",
                {"pu": purchase_id, "p": line["product_id"],
                 "q": line["quantity"], "price": line["unit_purchase_price"]},
            )
            conn.execute(
                "INSERT INTO Batch (purchase_item_id, product_id, batch_number, "
                "expiry_date, received_date, current_stock, unit_sale_price) "
                "VALUES (:item, :p, :b, :exp, :rec, :stock, :sale)",
                {"item": item.lastrowid, "p": line["product_id"],
                 "b": line["batch_number"], "exp": line["expiry_date"],
                 "rec": received, "stock": line["quantity"],
                 "sale": line["unit_sale_price"]},
            )
        # The trigger on PurchaseItem has already calculated the total.
        total = conn.execute(
            "SELECT total_amount FROM Purchase WHERE purchase_id = :id",
            {"id": purchase_id},
        ).fetchone()[0]
        return purchase_id, int(total)

    return run_transaction(
        work,
        duplicate_msg="یکی از سری‌ها (شمارهٔ سری برای یک محصول) تکراری است.",
        in_use_msg="تأمین‌کننده یا محصول انتخاب‌شده معتبر نیست.",
    )


def delete_purchase(purchase_id: int) -> None:
    """Undo a purchase: removes its batches, items and the purchase itself.

    Refused when any of its batches has already been sold.
    """
    def work(conn):
        sold = conn.execute(
            "SELECT COUNT(*) FROM SaleItem si "
            "JOIN Batch b ON b.batch_id = si.batch_id "
            "JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id "
            "WHERE pit.purchase_id = :id", {"id": int(purchase_id)},
        ).fetchone()[0]
        if sold:
            raise DatabaseError(
                "از سری‌های این خرید فروش انجام شده است و حذف آن ممکن نیست.")
        conn.execute(
            "DELETE FROM Batch WHERE purchase_item_id IN "
            "(SELECT purchase_item_id FROM PurchaseItem WHERE purchase_id = :id)",
            {"id": int(purchase_id)})
        conn.execute("DELETE FROM PurchaseItem WHERE purchase_id = :id",
                     {"id": int(purchase_id)})
        cursor = conn.execute("DELETE FROM Purchase WHERE purchase_id = :id",
                              {"id": int(purchase_id)})
        if cursor.rowcount == 0:
            raise DatabaseError("این خرید پیدا نشد؛ ممکن است قبلاً حذف شده باشد.")

    run_transaction(work, in_use_msg="این خرید با داده‌های دیگر مرتبط است و حذف نمی‌شود.")