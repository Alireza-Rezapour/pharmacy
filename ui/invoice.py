"""Printable invoice: a self-contained Persian RTL HTML page.

It is shown inside the app (in a frame with its own print button) and can also
be downloaded and opened in any browser.
"""
from __future__ import annotations

import html

import pandas as pd

import config
from core.formatting import (
    fa_digits, fmt_int, to_gregorian_text, to_jalali_text,
)


def _e(value) -> str:
    return html.escape(str(value))


def invoice_html(sale: dict, items: pd.DataFrame, customer_name: str,
                 with_print_button: bool = True, auto_print: bool = False) -> str:
    """auto_print=True opens the browser's print dialog as soon as the page loads."""
    rows = []
    for number, item in enumerate(items.to_dict("records"), start=1):
        brand = f" ({item['brand_name']})" if pd.notna(item["brand_name"]) and item["brand_name"] else ""
        title = f"{item['drug_name']}{brand} — {item['dosage']} {item['dosage_form']}"
        line_total = int(item["quantity"]) * int(item["unit_sale_price"])
        rows.append(
            "<tr>"
            f"<td>{fa_digits(number)}</td>"
            f"<td>{_e(title)}</td>"
            f"<td>{_e(item['batch_number'])}</td>"
            f"<td>{fmt_int(item['quantity'])}</td>"
            f"<td>{fmt_int(item['unit_sale_price'])}</td>"
            f"<td>{fmt_int(line_total)}</td>"
            f"<td>{fmt_int(item['insurance_share'])}</td>"
            f"<td>{fmt_int(item['patient_share'])}</td>"
            "</tr>"
        )

    print_button = (
        '<button class="no-print" onclick="window.print()">چاپ فاکتور</button>'
        if with_print_button else "")
    # Wait a moment so fonts and layout are ready, then open the print dialog.
    auto_script = (
        "<script>window.addEventListener('load', function () "
        "{ setTimeout(function () { window.print(); }, 700); });</script>"
        if auto_print else "")
    prescription = "دارد" if int(sale["has_prescription"]) else "ندارد"
    currency = _e(config.CURRENCY)

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<title>فاکتور {fa_digits(sale['sale_id'])}</title>
<link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;600;700&display=swap" rel="stylesheet">
<style>
  body {{ font-family: "Vazirmatn", Tahoma, "Segoe UI", sans-serif; color: #0F172A;
         margin: 0; padding: 16px; background: #fff; direction: rtl; }}
  .invoice {{ max-width: 820px; margin: 0 auto; border: 1px solid #CBD5E1;
              border-radius: 10px; padding: 20px; }}
  h1 {{ margin: 0; font-size: 20px; }}
  .head {{ display: flex; justify-content: space-between; align-items: flex-start;
           border-bottom: 2px solid #0F766E; padding-bottom: 12px; margin-bottom: 12px; }}
  .meta {{ font-size: 13px; line-height: 1.9; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 10px; }}
  th, td {{ border: 1px solid #CBD5E1; padding: 6px 8px; text-align: right; }}
  th {{ background: #E6F4F1; }}
  .totals {{ margin-top: 14px; margin-inline-start: auto; width: 320px; font-size: 14px; }}
  .totals div {{ display: flex; justify-content: space-between; padding: 4px 0;
                 border-bottom: 1px dashed #CBD5E1; }}
  .totals .grand {{ font-weight: 700; font-size: 16px; border-bottom: 2px solid #0F766E; }}
  .foot {{ margin-top: 18px; text-align: center; font-size: 12px; color: #64748B; }}
  button {{ font-family: inherit; padding: 8px 18px; border: 0; border-radius: 8px;
            background: #0F766E; color: #fff; cursor: pointer; margin-bottom: 12px; }}
  @media print {{ .no-print {{ display: none; }} .invoice {{ border: 0; }} }}
</style>
</head>
<body>
{print_button}
<div class="invoice">
  <div class="head">
    <div><h1>{_e(config.PHARMACY_NAME)}</h1><div>فاکتور فروش</div></div>
    <div class="meta">
      شمارهٔ فاکتور: {fa_digits(sale['sale_id'])}<br>
      تاریخ شمسی: {to_jalali_text(sale['sale_date'], True)}<br>
      تاریخ میلادی: {to_gregorian_text(sale['sale_date'], True)}
    </div>
  </div>
  <div class="meta">مشتری: {_e(customer_name)} &nbsp;|&nbsp; نسخه: {prescription}</div>
  <table>
    <thead><tr>
      <th>ردیف</th><th>شرح کالا</th><th>سری</th><th>تعداد</th>
      <th>قیمت واحد</th><th>جمع</th><th>سهم بیمه</th><th>سهم بیمار</th>
    </tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <div class="totals">
    <div><span>جمع کل</span><span>{fmt_int(sale['total_amount'])} {currency}</span></div>
    <div><span>سهم بیمه</span><span>{fmt_int(sale['insurance_total'])} {currency}</span></div>
    <div class="grand"><span>مبلغ قابل پرداخت بیمار</span><span>{fmt_int(sale['patient_total'])} {currency}</span></div>
  </div>
  <div class="foot">با آرزوی سلامتی برای شما</div>
</div>
{auto_script}
</body>
</html>"""