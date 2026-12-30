"""SQLite access: read-only queries (run_query) and controlled writes."""
from __future__ import annotations

import sqlite3
from contextlib import closing

import pandas as pd
import streamlit as st

import config


class DatabaseError(Exception):
    """Raised with a user-friendly (Persian) message when the database fails."""


def _connect(read_only: bool = True) -> sqlite3.Connection:
    """Open a connection to the existing database (it is never created)."""
    path = config.DB_PATH
    if not path.is_file():
        raise DatabaseError(
            "فایل پایگاه‌داده پیدا نشد. این مسیر بررسی شد:\n"
            f"{path}\n"
            "مسیر را در فایل config.py (متغیر DB_PATH) بررسی کنید."
        )
    # mode=ro: every write is refused.  mode=rw: writes allowed, but SQLite
    # never creates a new file (unlike the default mode).
    mode = "ro" if read_only else "rw"
    uri = f"{path.resolve().as_uri()}?mode={mode}"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        if read_only:
            conn.execute("PRAGMA query_only = ON")
        else:
            # SQLite ignores FOREIGN KEY rules unless this is switched on for
            # every connection. Without it, RESTRICT rules would not protect you.
            conn.execute("PRAGMA foreign_keys = ON")
        return conn
    except sqlite3.Error as exc:
        raise DatabaseError(f"اتصال به پایگاه‌داده ممکن نشد: {exc}") from exc


def run_query(sql: str, params: dict | None = None) -> pd.DataFrame:
    """Run a SELECT query (read-only connection) and return a DataFrame."""
    try:
        with closing(_connect(read_only=True)) as conn:
            return pd.read_sql_query(sql, conn, params=params)
    except DatabaseError:
        raise
    except (sqlite3.Error, pd.errors.DatabaseError) as exc:
        raise DatabaseError(f"خطا در اجرای کوئری: {exc}") from exc


def _explain_integrity_error(exc: sqlite3.IntegrityError,
                             duplicate_msg: str | None,
                             in_use_msg: str | None) -> str:
    text = str(exc).upper()
    if "INSUFFICIENT BATCH STOCK" in text:
        return "موجودی سری ساخت برای این عملیات کافی نیست."
    if "UNIQUE" in text:
        return duplicate_msg or "این مقدار قبلاً ثبت شده است."
    if "FOREIGN KEY" in text:
        return in_use_msg or "این عملیات به دلیل ارتباط با داده‌های دیگر ممکن نیست."
    if "CHECK" in text:
        return "مقدار واردشده مجاز نیست (محدودیت‌های پایگاه‌داده)."
    if "NOT NULL" in text:
        return "یکی از فیلدهای ضروری خالی است."
    return f"خطای یکپارچگی داده: {exc}"


def run_transaction(work, *, duplicate_msg: str | None = None,
                    in_use_msg: str | None = None):
    """Run work(conn) inside ONE transaction (all-or-nothing).

    `work` receives an open sqlite3 connection and may run several statements.
    * If it returns normally, everything is committed.
    * If it raises (any error), everything is rolled back.
    * Database errors become DatabaseError with a clear Persian message.
    * On success, cached query results are cleared so screens show fresh data.
    """
    try:
        with closing(_connect(read_only=False)) as conn:
            with conn:  # commit on success, rollback on exception
                result = work(conn)
    except DatabaseError:
        raise
    except sqlite3.IntegrityError as exc:
        raise DatabaseError(
            _explain_integrity_error(exc, duplicate_msg, in_use_msg)
        ) from exc
    except sqlite3.Error as exc:
        raise DatabaseError(
            f"خطا در ذخیره‌سازی: {exc}\n"
            "اگر پایگاه‌داده در برنامهٔ دیگری (مثل DB Browser) باز است، تغییرات آن را ذخیره یا برنامه را ببندید."
        ) from exc
    st.cache_data.clear()
    return result


def execute(sql: str, params: dict | None = None, *,
            duplicate_msg: str | None = None,
            in_use_msg: str | None = None) -> int:
    """Run ONE INSERT / UPDATE / DELETE as a transaction. Returns the new row id."""
    def work(conn: sqlite3.Connection) -> int:
        cursor = conn.execute(sql, params or {})
        if cursor.rowcount == 0:
            raise DatabaseError(
                "هیچ رکوردی تغییر نکرد؛ ممکن است قبلاً حذف شده باشد."
            )
        return cursor.lastrowid

    return run_transaction(work, duplicate_msg=duplicate_msg, in_use_msg=in_use_msg)


@st.cache_data(ttl=60, show_spinner=False)
def check_database() -> bool:
    """Verify that the file opens and contains the expected tables."""
    tables = run_query("SELECT name FROM sqlite_master WHERE type = 'table'")
    existing = {name.lower() for name in tables["name"]}
    missing = [t for t in config.REQUIRED_TABLES if t.lower() not in existing]
    if missing:
        message = "جدول‌های زیر در پایگاه‌داده وجود ندارند: " + "، ".join(missing)
        if "StockAdjustment" in missing:
            message += (
                "\n\nبرای ساخت جدول StockAdjustment، برنامه را متوقف کنید و در ترمینال "
                "(با فعال بودن .venv) این دستور را اجرا کنید:\n\n"
                "`python scripts\\apply_migration.py migrations\\001_stock_adjustment.sql`"
            )
        raise DatabaseError(message)
    return True