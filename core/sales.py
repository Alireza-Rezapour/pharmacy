"""Sales: FIFO batch allocation, insurance split, saving and reading invoices.

Rules (switches are in config.py):
  * Stock is taken FIFO: the oldest received batch first.
  * Expired batches, empty batches and batches received after the sale date
    are never used.
  * Line total = quantity x batch selling price. The price and the purchase
    cost are stored on each SaleItem as a snapshot.
  * Insurance share = line total x coverage percent (rounded as configured);
    the patient pays the rest, so patient + insurance = line total exactly.
  * The database triggers update the invoice totals and the batch stock.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

import pandas as pd
import streamlit as st

import config
from core.db import DatabaseError, run_query, run_transaction
from core.formatting import fmt_int

_cached = st.cache_data(ttl=config.CACHE_TTL_SECONDS, show_spinner=False)

# Batches that can be sold on a given date. FIFO order = oldest received first.
_AVAILABLE_SQL = """
SELECT b.batch_id, b.product_id, p.drug_id, d.name AS drug_name, p.brand_name,
       p.dosage, p.dosage_form, m.name AS manufacturer_name,
       d.requires_prescription, b.batch_number, b.received_date, b.expiry_date,
       b.current_stock, b.unit_sale_price,
       pit.unit_purchase_price AS unit_cost
FROM Batch b
JOIN Product      p   ON p.product_id         = b.product_id
JOIN Drug         d   ON d.drug_id            = p.drug_id
JOIN Manufacturer m   ON m.manufacturer_id    = p.manufacturer_id
JOIN PurchaseItem pit ON pit.purchase_item_id = b.purchase_item_id
WHERE b.current_stock > 0
  AND b.expiry_date   >= :sale_date
  AND b.received_date <= :sale_date
"""
_FIFO_ORDER = " ORDER BY b.product_id, b.received_date, b.batch_id"


# ---------------------------------------------------------------------------
# Pure calculation helpers (used by both the preview and the real save, so
# the numbers on screen are exactly the numbers that get stored)
# ---------------------------------------------------------------------------
def product_label(row) -> str:
    brand = f" ({row['brand_name']})" if pd.notna(row["brand_name"]) and row["brand_name"] else ""
    return (f"{row['drug_name']}{brand} — {row['dosage']} {row['dosage_form']}"
            f" — {row['manufacturer_name']}")


def split_share(line_total: int, percent: float | None) -> tuple[int, int]:
    """Return (insurance_share, patient_share) for one line, in whole Toman."""
    if percent is None or percent <= 0:
        return 0, int(line_total)
    raw = Decimal(int(line_total)) * Decimal(str(percent)) / Decimal(100)
    mode = ROUND_HALF_UP if config.INSURANCE_SHARE_ROUNDING == "nearest" else ROUND_FLOOR
    insurance = int(raw.to_integral_value(rounding=mode))
    insurance = max(0, min(insurance, int(line_total)))
    return insurance, int(line_total) - insurance


def allocate_fifo(batches: list[dict], quantity: int) -> list[dict] | None:
    """Take `quantity` units from `batches` (already oldest first).

    Returns the parts (each a batch dict plus "quantity"), or None when the
    total stock is not enough.
    """
    remaining = int(quantity)
    parts = []
    for batch in batches:
        if remaining <= 0:
            break
        use = min(remaining, int(batch["current_stock"]))
        if use > 0:
            parts.append({**batch, "quantity": use})
            remaining -= use
    return parts if remaining == 0 else None


def plan_sale(available: pd.DataFrame, cart: list[dict],
              coverage: dict | None, has_prescription: bool) -> dict:
    """Preview of a sale: invoice lines plus errors (block saving) and warnings."""
    lines, errors, warnings = [], [], []
    for item in cart:
        product_id, quantity = int(item["product_id"]), int(item["quantity"])
        rows = available[available["product_id"] == product_id]
        if rows.empty:
            errors.append("یکی از محصولات فاکتور در این تاریخ موجودی قابل‌فروش ندارد؛ آن را از فاکتور حذف کنید.")
            continue
        batches = rows.to_dict("records")
        first = batches[0]
        name = product_label(first)

        allocation = allocate_fifo(batches, quantity)
        if allocation is None:
            total = int(rows["current_stock"].sum())
            errors.append(f"موجودی «{name}» کافی نیست (موجودی قابل‌فروش: {fmt_int(total)} واحد).")
            continue

        if first["requires_prescription"] and not has_prescription:
            message = f"«{name}» داروی نسخه‌ای است؛ «نسخه دارد» را تیک بزنید."
            (errors if config.REQUIRE_PRESCRIPTION_FOR_RX_DRUGS else warnings).append(message)

        percent = None if coverage is None else coverage.get(int(first["drug_id"]))
        below_cost = False
        for part in allocation:
            price, cost = int(part["unit_sale_price"]), int(part["unit_cost"])
            line_total = part["quantity"] * price
            insurance, patient = split_share(line_total, percent)
            below_cost = below_cost or price < cost
            lines.append({
                "product_id": product_id, "label": name, "batch_id": int(part["batch_id"]),
                "batch_number": part["batch_number"], "expiry_date": part["expiry_date"],
                "quantity": part["quantity"], "unit_price": price, "unit_cost": cost,
                "line_total": line_total, "insurance_share": insurance,
                "patient_share": patient,
            })
        if below_cost:
            message = f"«{name}» پایین‌تر از قیمت خرید فروخته می‌شود."
            (errors if config.BLOCK_SALE_BELOW_COST else warnings).append(message)
    return {"lines": lines, "errors": errors, "warnings": warnings}


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
@_cached
def list_available_batches(sale_date: str) -> pd.DataFrame:
    """Every sellable batch on `sale_date`, oldest received first."""
    return run_query(_AVAILABLE_SQL + _FIFO_ORDER, {"sale_date": sale_date})


@_cached
def get_coverage_map(insurance_id: int) -> dict:
    """{drug_id: coverage_percent} for one insurance."""
    df = run_query(
        "SELECT drug_id, coverage_percent FROM DrugInsuranceCoverage "
        "WHERE insurance_id = :id", {"id": int(insurance_id)})
    return dict(zip(df["drug_id"].astype(int).tolist(),
                    df["coverage_percent"].astype(float).tolist()))


@_cached
def list_sales() -> pd.DataFrame:
    sql = """
    SELECT s.sale_id, s.sale_date, s.customer_id,
           c.first_name || ' ' || c.last_name AS customer_name,
           s.has_prescription, s.total_amount, s.patient_total, s.insurance_total,
           (SELECT COUNT(*) FROM SaleItem si WHERE si.sale_id = s.sale_id) AS item_count
    FROM Sale s
    LEFT JOIN Customer c ON c.customer_id = s.customer_id
    ORDER BY s.sale_date DESC, s.sale_id DESC
    """
    return run_query(sql)


@_cached
def get_sale_items(sale_id: int) -> pd.DataFrame:
    sql = """
    SELECT si.sale_item_id, d.name AS drug_name, p.brand_name, p.dosage,
           p.dosage_form, m.name AS manufacturer_name, b.batch_number,
           b.expiry_date, si.quantity, si.unit_sale_price, si.unit_cost,
           si.patient_share, si.insurance_share
    FROM SaleItem si
    JOIN Batch        b ON b.batch_id        = si.batch_id
    JOIN Product      p ON p.product_id      = b.product_id
    JOIN Drug         d ON d.drug_id         = p.drug_id
    JOIN Manufacturer m ON m.manufacturer_id = p.manufacturer_id
    WHERE si.sale_id = :id
    ORDER BY si.sale_item_id
    """
    return run_query(sql, {"id": int(sale_id)})


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def _rows(cursor) -> list[dict]:
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def create_sale(customer_id: int | None, sale_date: date, has_prescription: bool,
                apply_insurance: bool, cart: list[dict]) -> tuple[int, int, int, int]:
    """Save one invoice in ONE transaction. Everything is re-checked against the
    live stock first, so a stale screen can never oversell.

    Returns (sale_id, total_amount, patient_total, insurance_total).
    """
    if not cart:
        raise DatabaseError("فاکتور باید دست‌کم یک قلم داشته باشد.")
    if sale_date > date.today():
        raise DatabaseError("تاریخ فروش نمی‌تواند در آینده باشد.")

    wanted: dict[int, int] = {}                # same product twice -> one line
    for line in cart:
        product_id = int(line["product_id"])
        wanted[product_id] = wanted.get(product_id, 0) + int(line["quantity"])

    iso_date = sale_date.isoformat()
    moment = datetime.combine(sale_date, datetime.now().time()).replace(microsecond=0)

    def work(conn):
        insurance_id = None
        if customer_id is not None and apply_insurance:
            row = conn.execute(
                "SELECT insurance_id FROM Customer WHERE customer_id = :id",
                {"id": int(customer_id)}).fetchone()
            if row is None:
                raise DatabaseError("مشتری انتخاب‌شده پیدا نشد.")
            insurance_id = row[0]

        cursor = conn.execute(
            "INSERT INTO Sale (customer_id, sale_date, has_prescription) "
            "VALUES (:c, :d, :rx)",
            {"c": None if customer_id is None else int(customer_id),
             "d": moment.strftime("%Y-%m-%d %H:%M:%S"),
             "rx": 1 if has_prescription else 0})
        sale_id = cursor.lastrowid

        for product_id, quantity in wanted.items():
            if quantity <= 0:
                raise DatabaseError("تعداد هر قلم باید بیشتر از صفر باشد.")
            batches = _rows(conn.execute(
                _AVAILABLE_SQL + " AND b.product_id = :pid" + _FIFO_ORDER,
                {"sale_date": iso_date, "pid": product_id}))
            if not batches:
                raise DatabaseError("یکی از محصولات فاکتور دیگر موجودی قابل‌فروش ندارد.")
            first = batches[0]
            name = product_label(first)

            if (first["requires_prescription"] and not has_prescription
                    and config.REQUIRE_PRESCRIPTION_FOR_RX_DRUGS):
                raise DatabaseError(f"«{name}» داروی نسخه‌ای است و فروش آن بدون نسخه مجاز نیست.")
            parts = allocate_fifo(batches, quantity)
            if parts is None:
                have = sum(int(b["current_stock"]) for b in batches)
                raise DatabaseError(f"موجودی «{name}» کافی نیست (موجودی قابل‌فروش: {have} واحد).")

            percent = None
            if insurance_id is not None:
                found = conn.execute(
                    "SELECT coverage_percent FROM DrugInsuranceCoverage "
                    "WHERE insurance_id = :i AND drug_id = :d",
                    {"i": insurance_id, "d": first["drug_id"]}).fetchone()
                percent = None if found is None else float(found[0])

            for part in parts:
                price, cost = int(part["unit_sale_price"]), int(part["unit_cost"])
                if price < cost and config.BLOCK_SALE_BELOW_COST:
                    raise DatabaseError(f"فروش «{name}» پایین‌تر از قیمت خرید مجاز نیست.")
                insurance, patient = split_share(part["quantity"] * price, percent)
                conn.execute(
                    "INSERT INTO SaleItem (sale_id, batch_id, quantity, unit_sale_price, "
                    "unit_cost, patient_share, insurance_share) "
                    "VALUES (:s, :b, :q, :price, :cost, :patient, :insurance)",
                    {"s": sale_id, "b": part["batch_id"], "q": part["quantity"],
                     "price": price, "cost": cost, "patient": patient,
                     "insurance": insurance})

        # The database triggers have already updated the invoice totals.
        totals = conn.execute(
            "SELECT total_amount, patient_total, insurance_total FROM Sale "
            "WHERE sale_id = :id", {"id": sale_id}).fetchone()
        return sale_id, int(totals[0]), int(totals[1]), int(totals[2])

    return run_transaction(work, in_use_msg="مشتری یا کالای انتخاب‌شده معتبر نیست.")


def delete_sale(sale_id: int) -> None:
    """Cancel an invoice. The database triggers put the stock back."""
    if not config.ALLOW_DELETE_SALE:
        raise DatabaseError("حذف فاکتور در تنظیمات برنامه غیرفعال شده است.")

    def work(conn):
        conn.execute("DELETE FROM SaleItem WHERE sale_id = :id", {"id": int(sale_id)})
        cursor = conn.execute("DELETE FROM Sale WHERE sale_id = :id", {"id": int(sale_id)})
        if cursor.rowcount == 0:
            raise DatabaseError("این فاکتور پیدا نشد؛ ممکن است قبلاً حذف شده باشد.")

    run_transaction(work)