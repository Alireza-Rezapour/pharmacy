"""Export a Report to Excel (.xlsx) or PDF.

Excel: real numbers, right-to-left sheet, Gregorian + Shamsi date columns.
PDF:   landscape A4. Persian text is shaped with arabic-reshaper + python-bidi
       and drawn with a Windows font (see PDF_* settings in config.py).
"""
from __future__ import annotations

import os
from datetime import date
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import config
from core import reports as reports_core
from core.formatting import fa_digits, to_gregorian_text, to_jalali_text


class ExportError(Exception):
    """A problem while building a file, with a Persian message."""


_MISSING = ("بسته‌های لازم برای خروجی نصب نیستند. با فعال بودن .venv در ترمینال "
            "دستور `pip install -r requirements.txt` را اجرا کنید.")
_NUMBER_FORMATS = {"int": "#,##0", "money": "#,##0", "percent": '0.0"%"', "id": "0"}


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
def to_excel_bytes(report) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise ExportError(_MISSING) from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Report"
    sheet.sheet_view.rightToLeft = True

    bold = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="E6F4F1")
    widths = [10] * max(len(report.columns), 2)

    sheet.cell(1, 1, report.title).font = Font(bold=True, size=14)
    sheet.cell(2, 1, report.subtitle)

    row = 4
    for label, value, kind in report.summary:
        sheet.cell(row, 1, label).font = bold
        cell = sheet.cell(row, 2, reports_core.excel_value(value, kind))
        cell.number_format = _NUMBER_FORMATS.get(kind, "General")
        widths[0] = max(widths[0], len(label) + 3)
        row += 1
    if report.summary:
        row += 1

    header_row = row
    for index, (header, _key, _kind) in enumerate(report.columns, start=1):
        cell = sheet.cell(row, index, header)
        cell.font = bold
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        widths[index - 1] = max(widths[index - 1], len(header) + 4)
    row += 1

    for position, record in enumerate(report.data.to_dict("records")):
        for index, (_header, key, kind) in enumerate(report.columns, start=1):
            value = reports_core.excel_value(record[key], kind)
            cell = sheet.cell(row, index, value)
            number_format = _NUMBER_FORMATS.get(kind)
            if number_format:
                cell.number_format = number_format
            if position < 300 and value is not None:
                widths[index - 1] = max(widths[index - 1], len(str(value)) + 3)
        row += 1

    last_row = row - 1
    if last_row > header_row:
        sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(report.columns))}{last_row}"
        sheet.freeze_panes = sheet.cell(header_row + 1, 1)

    row += 1
    for note in report.notes:
        sheet.cell(row, 1, note)
        row += 1

    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = min(width, 50)

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
_FONT_NAME = "ReportFont"
_font_ready = False


def _find_font() -> Path:
    if config.PDF_FONT_PATH:
        path = Path(config.PDF_FONT_PATH)
        if path.is_file():
            return path
        raise ExportError(f"فایل فونت پیدا نشد: {path}")
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for name in config.PDF_FONT_CANDIDATES:
        path = fonts_dir / name
        if path.is_file():
            return path
    raise ExportError(
        "هیچ فونت مناسبی در پوشهٔ فونت‌های ویندوز پیدا نشد. در config.py مقدار "
        "PDF_FONT_PATH را برابر مسیر یک فایل .ttf که حروف فارسی دارد قرار دهید.")


def _register_font() -> None:
    global _font_ready
    if _font_ready:
        return
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        pdfmetrics.registerFont(TTFont(_FONT_NAME, str(_find_font())))
    except ExportError:
        raise
    except Exception as exc:                      # unreadable / unsupported font file
        raise ExportError(f"فونت PDF بارگذاری نشد: {exc}") from exc
    _font_ready = True


def _load_shaper():
    """Returns a function that turns logical Persian text into the visual order
    that a PDF library can draw."""
    try:
        import arabic_reshaper
        try:
            from bidi import get_display
        except ImportError:                        # older python-bidi versions
            from bidi.algorithm import get_display
    except ImportError as exc:
        raise ExportError(_MISSING) from exc
    return lambda text: get_display(arabic_reshaper.reshape(str(text)))


def to_pdf_bytes(report) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_RIGHT
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.platypus import (
            Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
        )
    except ImportError as exc:
        raise ExportError(_MISSING) from exc

    shape = _load_shaper()
    _register_font()

    memo: dict[str, str] = {}

    def shaped(value: str) -> str:
        if value not in memo:
            memo[value] = shape(value)
        return memo[value]

    def text(value) -> str:
        value = str(value)
        return value if config.PDF_PERSIAN_DIGITS else reports_core.to_latin(value)

    def width_of(value: str, size: float) -> float:
        return pdfmetrics.stringWidth(shaped(value), _FONT_NAME, size)

    def wrap(value: str, size: float, max_width: float) -> list[str]:
        """Split a sentence into lines that fit (done before shaping so the
        lines come out in the right order)."""
        lines, current = [], ""
        for word in value.split():
            trial = f"{current} {word}".strip()
            if current and width_of(trial, size) > max_width:
                lines.append(current)
                current = word
            else:
                current = trial
        if current:
            lines.append(current)
        return lines or [""]

    page = landscape(A4)
    margin = 14 * mm
    usable = page[0] - 2 * margin

    style = ParagraphStyle("body", fontName=_FONT_NAME, fontSize=9, leading=13,
                           alignment=TA_RIGHT)
    title_style = ParagraphStyle("title", parent=style, fontSize=15, leading=21)

    story = []

    def add_lines(value, paragraph_style, size):
        for line in wrap(text(value), size, usable):
            story.append(Paragraph(escape(shaped(line)), paragraph_style))

    today = date.today()
    add_lines(report.title, title_style, 15)
    add_lines(report.subtitle, style, 9)
    add_lines(f"تاریخ تهیهٔ گزارش: {to_jalali_text(today)} (شمسی) — "
              f"{to_gregorian_text(today)} (میلادی)", style, 9)
    story.append(Spacer(1, 6))
    for label, value, kind in report.summary:
        add_lines(f"{label}: {reports_core.format_summary(value, kind)}", style, 9)
    story.append(Spacer(1, 8))

    # ---- table (first column on the right) ----
    columns = list(reversed(report.columns))
    data = report.data.head(config.PDF_MAX_ROWS)
    size = 8 if len(columns) <= 9 else 7
    pad = 4

    headers = [text(header) for header, _key, _kind in columns]
    rows = [[text(reports_core.format_value(record[key], kind))
             for _header, key, kind in columns]
            for record in data.to_dict("records")]

    natural = []
    for index in range(len(columns)):
        cells = [headers[index]] + [row[index] for row in rows]
        natural.append(max(width_of(cell, size) for cell in cells) + 2 * pad)
    natural = [min(width, usable * 0.34) for width in natural]
    scale = usable / sum(natural)
    col_widths = [width * scale for width in natural]

    def fit(value: str, width: float) -> str:
        limit = width - 2 * pad
        if width_of(value, size) <= limit:
            return shaped(value)
        for end in range(len(value) - 1, 0, -1):
            candidate = value[:end].rstrip() + "..."
            if width_of(candidate, size) <= limit:
                return shaped(candidate)
        return shaped("...")

    table_data = [[fit(headers[i], col_widths[i]) for i in range(len(columns))]]
    for row in rows:
        table_data.append([fit(row[i], col_widths[i]) for i in range(len(columns))])

    table = Table(table_data, colWidths=col_widths, repeatRows=1, hAlign="RIGHT")
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), _FONT_NAME),
        ("FONTSIZE", (0, 0), (-1, -1), size),
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6F4F1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), pad),
        ("RIGHTPADDING", (0, 0), (-1, -1), pad),
    ]))
    story.append(table)

    story.append(Spacer(1, 8))
    for note in report.notes:
        add_lines(note, style, 9)
    if len(report.data) > len(data):
        add_lines(f"در این فایل فقط {len(data)} ردیف اول از {len(report.data)} ردیف آمده است؛ "
                  "فایل Excel همهٔ ردیف‌ها را دارد.", style, 9)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(_FONT_NAME, 8)
        label = text(f"{config.PHARMACY_NAME} — صفحه {fa_digits(canvas.getPageNumber())}")
        canvas.drawCentredString(page[0] / 2, 8 * mm, shaped(label))
        canvas.restoreState()

    buffer = BytesIO()
    try:
        SimpleDocTemplate(buffer, pagesize=page, leftMargin=margin, rightMargin=margin,
                          topMargin=margin, bottomMargin=16 * mm).build(
            story, onFirstPage=footer, onLaterPages=footer)
    except Exception as exc:
        raise ExportError(f"ساخت فایل PDF ناموفق بود: {exc}") from exc
    return buffer.getvalue()