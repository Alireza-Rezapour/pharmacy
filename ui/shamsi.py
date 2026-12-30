"""Shamsi (Jalali) date input.

Streamlit only has a Gregorian date picker, so this widget is built from three
drop-downs (year / month / day). It returns an ordinary Python `date`
(Gregorian), which is what the database stores, and shows the Gregorian
equivalent under the field.

In an RTL layout the first column is on the right, so the order on screen is
year - month - day from right to left, the way Persian dates are read.
"""
from __future__ import annotations

from datetime import date

import jdatetime
import streamlit as st

from core.formatting import fa_digits, to_gregorian_text

MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
          "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def _to_jalali(value: date) -> jdatetime.date:
    return jdatetime.date.fromgregorian(date=value)


def _days_in_month(year: int, month: int) -> int:
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    try:                                   # Esfand has 30 days in a leap year
        jdatetime.date(year, 12, 30)
        return 30
    except ValueError:
        return 29


def _index(options: list, value) -> int | None:
    """Position of `value` in `options` (None when there is no value)."""
    if value is None:
        return None
    return options.index(value) if value in options else 0


def shamsi_date_input(label: str, key: str, *, default: date | None = None,
                      max_date: date | None = None, years_back: int = 15,
                      optional: bool = False,
                      show_equivalent: bool = True) -> date | None:
    """Draw the three drop-downs and return a Gregorian `date`.

    label        text shown above the field
    key          unique widget name (must differ for every date field)
    default      initial date; for a required field it defaults to today
    max_date     latest allowed date (a later choice is replaced by it, with a warning)
    optional     True = the field may stay empty and then returns None
    """
    today = date.today()
    start = default if default is not None else (None if optional else today)
    start_j = _to_jalali(start) if start else None

    last_year = _to_jalali(max_date).year if max_date else _to_jalali(today).year
    years = list(range(last_year, last_year - years_back - 1, -1))   # newest first

    st.caption(label)
    col_year, col_month, col_day = st.columns(3)

    year = col_year.selectbox(
        "سال", years, index=_index(years, start_j.year if start_j else None),
        format_func=fa_digits, placeholder="سال", key=f"{key}_year")
    months = list(range(1, 13))
    month = col_month.selectbox(
        "ماه", months, index=_index(months, start_j.month if start_j else None),
        format_func=lambda m: MONTHS[m - 1], placeholder="ماه", key=f"{key}_month")

    # The day list depends on the month. The month length is part of the widget
    # key, so the list refreshes when it changes, and the previously chosen day
    # is kept (or reduced to the last day of a shorter month).
    days = _days_in_month(year or last_year, month or 1)
    previous = st.session_state.get(f"{key}_day_value",
                                    start_j.day if start_j else None)
    day = col_day.selectbox(
        "روز", list(range(1, days + 1)),
        index=None if previous is None else min(previous, days) - 1,
        format_func=fa_digits, placeholder="روز", key=f"{key}_day_{days}")
    st.session_state[f"{key}_day_value"] = day

    if year is None or month is None or day is None:
        if optional:
            if year or month or day:
                st.caption("برای اعمال تاریخ، سال و ماه و روز را کامل انتخاب کنید.")
            return None
        st.warning("تاریخ ناقص است؛ سال، ماه و روز را انتخاب کنید.")
        return start

    result = jdatetime.date(year, month, day).togregorian()
    if max_date and result > max_date:
        st.warning("تاریخ انتخاب‌شده از حداکثر تاریخ مجاز دیرتر است؛ حداکثر تاریخ مجاز اعمال شد.")
        result = max_date
    if show_equivalent:
        st.caption(f"معادل میلادی: {to_gregorian_text(result)}")
    return result