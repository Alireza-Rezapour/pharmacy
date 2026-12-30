"""Number and date formatting helpers (Persian digits, Gregorian + Shamsi)."""
from __future__ import annotations

from datetime import date, datetime

import jdatetime
import pandas as pd

import config

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa_digits(value) -> str:
    """Convert Latin digits to Persian digits (if enabled in config.py)."""
    text = str(value)
    return text.translate(_FA_DIGITS) if config.USE_PERSIAN_DIGITS else text


def fmt_int(value) -> str:
    """12345678 -> ۱۲٬۳۴۵٬۶۷۸ (thousands separators)."""
    if value is None or pd.isna(value):
        return "—"
    text = f"{int(round(float(value))):,}"
    if config.USE_PERSIAN_DIGITS:
        text = text.replace(",", "٬")
    return fa_digits(text)


def fmt_money(value) -> str:
    """Amount followed by the currency name (Toman)."""
    if value is None or pd.isna(value):
        return "—"
    return f"{fmt_int(value)} {config.CURRENCY}"


def parse_dt(value) -> datetime | None:
    """Accepts 'YYYY-MM-DD', 'YYYY-MM-DD HH:MM:SS', date or datetime objects."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    try:
        return datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None


def to_gregorian_text(value, with_time: bool = False) -> str:
    """Gregorian date as text, e.g. 2026-01-11 (always Latin digits)."""
    dt = parse_dt(value)
    if dt is None:
        return "—"
    return dt.strftime("%Y-%m-%d %H:%M") if with_time else dt.strftime("%Y-%m-%d")


def to_jalali_text(value, with_time: bool = False) -> str:
    """Shamsi (Jalali) date as text, e.g. ۱۴۰۴/۱۰/۲۱."""
    dt = parse_dt(value)
    if dt is None:
        return "—"
    jdt = jdatetime.datetime.fromgregorian(datetime=dt)
    text = jdt.strftime("%Y/%m/%d %H:%M") if with_time else jdt.strftime("%Y/%m/%d")
    return fa_digits(text)