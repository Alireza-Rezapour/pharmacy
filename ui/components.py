"""Reusable UI pieces: headings, cards, tables, flash messages, delete section."""
from __future__ import annotations

import html
import re

import pandas as pd
import streamlit as st

import config
from core.db import DatabaseError
from core.formatting import fmt_int


# ---------------------------------------------------------------------------
# Headings and cards
# ---------------------------------------------------------------------------
def page_header(title: str, subtitle: str = "") -> None:
    sub = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f'<div class="page-header"><h1>{html.escape(title)}</h1>{sub}</div>',
        unsafe_allow_html=True,
    )


def section_title(title: str, caption: str = "") -> None:
    st.markdown(
        f'<div class="section-title">{html.escape(title)}</div>',
        unsafe_allow_html=True,
    )
    if caption:
        st.markdown(
            f'<div class="section-caption">{html.escape(caption)}</div>',
            unsafe_allow_html=True,
        )


def kpi_card(label: str, value: str, unit: str = "", hint: str = "",
             icon: str = "📊", tone: str = "normal") -> None:
    """tone: 'normal', 'warn' or 'danger' (changes the icon background)."""
    unit_html = f'<span class="kpi-unit">{html.escape(unit)}</span>' if unit else ""
    hint_html = f'<div class="kpi-hint">{html.escape(hint)}</div>' if hint else ""
    st.markdown(
        f'<div class="kpi-card {tone}">'
        f'<div class="kpi-head"><span class="kpi-icon">{icon}</span>'
        f"<span>{html.escape(label)}</span></div>"
        f'<div class="kpi-value">{html.escape(value)}{unit_html}</div>'
        f"{hint_html}</div>",
        unsafe_allow_html=True,
    )


def empty_state(message: str) -> None:
    st.info(message, icon=":material/info:")


# ---------------------------------------------------------------------------
# Tables
#
# The views format numbers as text ("10,000") for display. A table sorts text
# letter by letter, so "9,000" would come after "10,000". Before a table is
# drawn, every column that contains only numbers is therefore turned back into
# REAL numbers (always shown with English digits). Real numbers sort correctly,
# ascending and descending, when you click the column header.
# ---------------------------------------------------------------------------
# A text value that is really a number: optional minus, digits (Persian, Arabic
# or Latin), optional thousands separators, optional decimals, optional percent.
_NUMERIC = re.compile(
    r"^[-−]?[0-9۰-۹٠-٩]+(?:[٬,][0-9۰-۹٠-٩]+)*(?:[.٫][0-9۰-۹٠-٩]+)?[٪%]?$")
_BLANK = {"", "—", "-"}
# Persian and Arabic-Indic digits -> Latin; ٫ (decimal) -> .  and  ٬ (thousands) -> ,
_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٬", "01234567890123456789.,")

# Columns that look numeric but must stay text (leading zeros, phone numbers ...)
_KEEP_AS_TEXT = ("کد ملی", "تلفن", "شماره سری")
# Columns that are identifiers: shown without thousands separators
_ID_WORDS = ("شناسه", "شماره", "ردیف")


def _to_number(text: str) -> float:
    value = text.strip().translate(_TO_LATIN).replace("−", "-")
    return float(value.rstrip("%٪").replace(",", ""))


def _prepare(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Turn all-number text columns into real numbers.

    Returns the new table and a column_config describing how to display them.
    Works with every pandas version (text columns can be "object" or "str").
    """
    data = df.copy()
    column_config: dict = {}
    for column in data.columns:
        name = str(column)
        if any(word in name for word in _KEEP_AS_TEXT):
            continue
        series = data[column]
        if (pd.api.types.is_numeric_dtype(series)
                or pd.api.types.is_datetime64_any_dtype(series)):
            continue                                   # already numbers or dates
        stripped = series.map(lambda value: "" if pd.isna(value) else str(value).strip())
        numeric = stripped.map(lambda value: bool(_NUMERIC.match(value)))
        blank = stripped.isin(_BLANK)
        if not numeric.any() or not (numeric | blank).all():
            continue                                   # text, dates, mixed columns

        data[column] = stripped.map(
            lambda value: _to_number(value) if _NUMERIC.match(value) else float("nan"))
        is_percent = bool(stripped[numeric].str.endswith(("%", "٪")).all())
        if is_percent:
            column_config[column] = st.column_config.NumberColumn(
                label=f"{name} (%)", format="%.1f")
        elif any(word in name for word in _ID_WORDS):
            column_config[column] = st.column_config.NumberColumn(format="%d")
        else:
            column_config[column] = st.column_config.NumberColumn(format="localized")
    return data, column_config


def show_table(df: pd.DataFrame, height: int | None = None) -> None:
    """Show a table. Columns are reversed so the first one sits on the right."""
    data, column_config = _prepare(df)
    if config.REVERSE_TABLE_COLUMNS:
        data = data.iloc[:, ::-1]
    options = {"hide_index": True, "column_config": column_config}
    if height:
        options["height"] = height
    st.dataframe(data, **options)


def select_table(df: pd.DataFrame, key: str, ids: list,
                 height: int | None = None) -> int | None:
    """A table where the user can click ONE row.

    `ids` is the list of record ids in the same order as the rows. It is part
    of the widget key, so the selection resets whenever the rows change.
    Returns the position (0, 1, 2 ...) of the selected row, or None.
    """
    data, column_config = _prepare(df)
    if config.REVERSE_TABLE_COLUMNS:
        data = data.iloc[:, ::-1]
    version = st.session_state.get(f"{key}_tbl_ver", 0)
    options = {
        "hide_index": True,
        "column_config": column_config,
        "key": f"{key}_tbl_{version}_{hash(tuple(ids))}",
        "on_select": "rerun",
        "selection_mode": "single-row",
    }
    if height:
        options["height"] = height
    event = st.dataframe(data, **options)
    rows = event.selection.rows
    return rows[0] if rows else None


def reset_selection(key: str) -> None:
    """Forget the selected row of select_table(key=...)."""
    st.session_state[f"{key}_tbl_ver"] = st.session_state.get(f"{key}_tbl_ver", 0) + 1


def add_version(key: str) -> int:
    """Counter used in 'add' form widget keys; bumping it empties the form."""
    return st.session_state.get(f"{key}_add_ver", 0)


def filter_text(df: pd.DataFrame, query: str, columns: list[str]) -> pd.DataFrame:
    """Keep rows where any of `columns` contains the search text."""
    query = (query or "").strip()
    if not query or df.empty:
        return df
    mask = pd.Series(False, index=df.index)
    for column in columns:
        mask |= df[column].fillna("").astype(str).str.contains(
            query, case=False, regex=False
        )
    return df[mask]


# ---------------------------------------------------------------------------
# Messages and actions
# ---------------------------------------------------------------------------
def flash(message: str) -> None:
    """Remember a success message to show after the next rerun."""
    st.session_state["_flash"] = message


def show_flash() -> None:
    message = st.session_state.pop("_flash", None)
    if message:
        st.success(message, icon=":material/check_circle:")


def run_action(action, success_message: str, key: str) -> None:
    """Run a database action.

    On error: show the message and stay on the page (typed values are kept).
    On success: show a success message, clear the selection and empty the
    add-form, then rerun the page.
    """
    try:
        action()
    except DatabaseError as exc:
        st.error(str(exc), icon=":material/error:")
        return
    flash(success_message)
    reset_selection(key)
    st.session_state[f"{key}_add_ver"] = add_version(key) + 1
    st.rerun()


def delete_section(singular: str, blockers: list[tuple[str, int]],
                   prefix: str, action, key: str) -> None:
    """Delete area: locked when the record is used elsewhere, otherwise it
    needs a confirmation checkbox before the button is enabled."""
    st.divider()
    used = [(label, count) for label, count in blockers if count > 0]
    if used:
        details = "، ".join(f"{fmt_int(count)} {label}" for label, count in used)
        st.warning(
            f"این {singular} قابل حذف نیست چون در حال استفاده است ({details}). "
            "ابتدا موارد وابسته را حذف یا جابه‌جا کنید.",
            icon=":material/lock:",
        )
        return
    confirm = st.checkbox(f"حذف این {singular} را تأیید می‌کنم", key=f"{prefix}_confirm")
    if st.button(f"حذف {singular}", key=f"{prefix}_delete",
                 icon=":material/delete:", disabled=not confirm):
        run_action(action, f"{singular} حذف شد.", key)