"""گزارش‌ها: sales, inventory, purchase, financial and insurance reports."""
from __future__ import annotations

import hashlib
from datetime import date, timedelta

import jdatetime
import streamlit as st

import config
from core import export
from core import reports as reports_core
from core.db import DatabaseError
from core.formatting import fmt_int
from ui.components import empty_state, kpi_card, page_header, section_title, show_table
from ui.report_chart import report_chart
from ui.shamsi import shamsi_date_input

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ICONS = ["📊", "💰", "🧾", "📦", "🛡️"]

PRESET_TODAY = "امروز"
PRESET_7 = "۷ روز اخیر"
PRESET_30 = "۳۰ روز اخیر"
PRESET_MONTH = "ماه جاری (شمسی)"
PRESET_YEAR = "سال جاری (شمسی)"
PRESET_ALL = "کل بازه"
PRESET_CUSTOM = "بازهٔ دلخواه (شمسی)"
PRESETS = [PRESET_TODAY, PRESET_7, PRESET_30, PRESET_MONTH, PRESET_YEAR,
           PRESET_ALL, PRESET_CUSTOM]
EXPIRY_WINDOWS = [30, 60, 90, 180, 365]


def render() -> None:
    page_header("گزارش‌ها",
                "گزارش‌های فروش، موجودی، خرید، مالی و بیمه — با خروجی Excel و PDF")
    tabs = st.tabs([group["label"] for group in reports_core.REPORT_GROUPS])
    for tab, group in zip(tabs, reports_core.REPORT_GROUPS):
        with tab:
            _render_group(group)


def _range_picker(prefix: str) -> tuple[date, date]:
    choice = st.radio("بازهٔ زمانی", PRESETS, index=PRESETS.index(PRESET_ALL),
                      horizontal=True, key=f"{prefix}_preset")
    today = date.today()
    shamsi_today = jdatetime.date.fromgregorian(date=today)

    if choice == PRESET_TODAY:
        return today, today
    if choice == PRESET_7:
        return today - timedelta(days=6), today
    if choice == PRESET_30:
        return today - timedelta(days=29), today
    if choice == PRESET_MONTH:
        return jdatetime.date(shamsi_today.year, shamsi_today.month, 1).togregorian(), today
    if choice == PRESET_YEAR:
        return jdatetime.date(shamsi_today.year, 1, 1).togregorian(), today
    if choice == PRESET_ALL:
        return date.fromisoformat(reports_core.NO_START), date.fromisoformat(reports_core.NO_END)

    start = shamsi_date_input("از تاریخ (شمسی)", key=f"{prefix}_from",
                              default=today - timedelta(days=29), max_date=today)
    end = shamsi_date_input("تا تاریخ (شمسی)", key=f"{prefix}_to",
                            default=today, max_date=today)
    if start > end:
        st.warning("«از تاریخ» دیرتر از «تا تاریخ» است؛ نتیجه‌ای نمایش داده نمی‌شود.")
    return start, end


def _render_group(group: dict) -> None:
    metas = {report["key"]: report for report in group["reports"]}
    prefix = f"rep_{group['key']}"
    report_key = st.selectbox("گزارش", list(metas), key=f"{prefix}_select",
                              format_func=lambda key: metas[key]["title"])
    meta = metas[report_key]
    st.caption(meta["description"])

    today = date.today()
    start, end, days = today, today, config.NEAR_EXPIRY_DAYS
    if meta["needs"] == "range":
        start, end = _range_picker(prefix)
    elif meta["needs"] == "expiry":
        days = st.selectbox("نزدیک به انقضا یعنی تا چند روز آینده", EXPIRY_WINDOWS,
                            index=EXPIRY_WINDOWS.index(90), key=f"{prefix}_days")

    try:
        report = reports_core.run_report(report_key, start.isoformat(), end.isoformat(),
                                         today.isoformat(), int(days))
    except DatabaseError as exc:
        st.error(str(exc), icon=":material/error:")
        return
    _render_report(report, f"{group['key']}_{report_key}")


def _render_report(report, key: str) -> None:
    section_title(report.title, report.subtitle)

    for first in range(0, len(report.summary), 4):
        chunk = report.summary[first:first + 4]
        for col, (offset, (label, value, kind)) in zip(st.columns(4), enumerate(chunk)):
            with col:
                kpi_card(label,
                         fmt_int(value) if kind == "money" else reports_core.format_value(value, kind),
                         unit=config.CURRENCY if kind == "money" else "",
                         icon=ICONS[(first + offset) % len(ICONS)])

    figure = report_chart(report)
    if figure is not None:
        st.plotly_chart(figure, config={"displayModeBar": False})

    if report.data.empty:
        empty_state("برای این گزارش و این بازه داده‌ای وجود ندارد.")
    else:
        st.caption(f"{fmt_int(len(report.data))} ردیف")
        show_table(reports_core.format_table(report), height=420)

    for note in report.notes:
        st.info(note, icon=":material/info:")

    if not report.data.empty:
        _render_exports(report, key)


def _render_exports(report, key: str) -> None:
    stamp = date.today().isoformat()
    col_excel, col_pdf = st.columns(2)

    try:
        col_excel.download_button(
            "دانلود Excel", data=export.to_excel_bytes(report),
            file_name=f"{report.key}_{stamp}.xlsx", mime=XLSX_MIME,
            icon=":material/table_view:", key=f"dl_xlsx_{key}")
    except export.ExportError as exc:
        col_excel.error(str(exc), icon=":material/error:")

    # The PDF is built only when asked (it takes longer than Excel), then kept
    # until the report's content changes.
    fingerprint = hashlib.md5(
        (report.title + report.subtitle + report.data.to_csv(index=False)).encode("utf-8")
    ).hexdigest()[:12]
    pdf_key = f"pdf_{key}_{fingerprint}"

    if col_pdf.button("ساخت فایل PDF", icon=":material/picture_as_pdf:", key=f"mk_pdf_{key}"):
        try:
            st.session_state[pdf_key] = export.to_pdf_bytes(report)
        except export.ExportError as exc:
            col_pdf.error(str(exc), icon=":material/error:")
    if pdf_key in st.session_state:
        col_pdf.download_button(
            "دانلود PDF", data=st.session_state[pdf_key],
            file_name=f"{report.key}_{stamp}.pdf", mime="application/pdf",
            icon=":material/download:", key=f"dl_pdf_{key}")