"""Excel export: one .xlsx file with Summary, Monthly Schedule and Yearly Summary tabs.

Plain values (no formulas) with formatting that survives a Google Sheets import
(File -> Import -> Upload).
"""

from io import BytesIO

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

HEADER_FILL = PatternFill("solid", fgColor="2E86DE")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SECTION_FONT = Font(bold=True, size=12, color="2E86DE")
TITLE_FONT = Font(bold=True, size=16)
OVERPAY_FILL = PatternFill("solid", fgColor="D5F5E3")
RATE_FILL = PatternFill("solid", fgColor="FDEBD0")
TOTAL_FILL = PatternFill("solid", fgColor="EAECEE")

PERCENT_FMT = '0.00"%"'
DATE_FMT = "dd mmm yyyy"
MONTH_FMT = "mmm yyyy"
INT_FMT = "0"

# Summary rows are (label, value, kind); kind picks the number format.
SummaryRow = tuple[str, object, str]


def _number_format(kind: str, money_fmt: str) -> str | None:
    return {"money": money_fmt, "percent": PERCENT_FMT, "date": DATE_FMT, "int": INT_FMT}.get(kind)


def _column_format(name: str, money_fmt: str) -> str | None:
    if name.startswith("Rate") or name.startswith("New rate"):
        return PERCENT_FMT
    if name == "Date":
        return MONTH_FMT
    if name in ("Month", "Year", "From month"):
        return INT_FMT
    if name == "Status":
        return None
    return money_fmt


def _write_table(ws: Worksheet, df: pd.DataFrame, start_row: int, money_fmt: str,
                 row_fills: list[PatternFill | None] | None = None) -> int:
    """Write df with a styled header at start_row; returns the next free row."""
    for c, name in enumerate(df.columns, start=1):
        cell = ws.cell(row=start_row, column=c, value=name)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    formats = [_column_format(name, money_fmt) for name in df.columns]
    for r, values in enumerate(df.itertuples(index=False), start=start_row + 1):
        fill = row_fills[r - start_row - 1] if row_fills else None
        for c, value in enumerate(values, start=1):
            if isinstance(value, pd.Timestamp):
                value = value.to_pydatetime()
            cell = ws.cell(row=r, column=c, value=value)
            if formats[c - 1]:
                cell.number_format = formats[c - 1]
            if fill:
                cell.fill = fill
    return start_row + len(df) + 1


def _autosize(ws: Worksheet, min_width: int = 10, max_width: int = 40) -> None:
    for col in ws.columns:
        longest = max((len(str(cell.value)) for cell in col if cell.value is not None), default=0)
        ws.column_dimensions[get_column_letter(col[0].column)].width = (
            min(max(longest + 3, min_width), max_width)
        )


def build_excel(
    currency: str,
    summary: list[tuple[str, list[SummaryRow]]],
    schedule: pd.DataFrame,
    yearly: pd.DataFrame,
    overpayments: pd.DataFrame,
    rate_changes: pd.DataFrame,
    title: str = "Mortgage Calculator - Export",
) -> bytes:
    """Build the workbook and return it as bytes, ready for a download button."""
    money_fmt = f'"{currency}"#,##0.00'
    wb = Workbook()

    # ------------------------------------------------------------ Summary
    ws = wb.active
    ws.title = "Summary"
    ws.cell(row=1, column=1, value=title).font = TITLE_FONT
    row = 3
    for section, rows in summary:
        ws.cell(row=row, column=1, value=section).font = SECTION_FONT
        row += 1
        for label, value, kind in rows:
            ws.cell(row=row, column=1, value=label)
            cell = ws.cell(row=row, column=2, value=value)
            cell.alignment = Alignment(horizontal="right")
            if fmt := _number_format(kind, money_fmt):
                cell.number_format = fmt
            row += 1
        row += 1

    for section, table in (("One-time overpayments", overpayments),
                           ("Interest rate changes", rate_changes)):
        ws.cell(row=row, column=1, value=section).font = SECTION_FONT
        row += 1
        if table.empty:
            ws.cell(row=row, column=1, value="None")
            row += 2
        else:
            row = _write_table(ws, table, row, money_fmt) + 1

    ws.cell(row=row, column=1, value="Colour key (Monthly Schedule)").font = SECTION_FONT
    ws.cell(row=row + 1, column=1, value="Month with an overpayment").fill = OVERPAY_FILL
    ws.cell(row=row + 2, column=1, value="Month where the interest rate changes").fill = RATE_FILL
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 18

    # ------------------------------------------------------------ Monthly schedule
    ws = wb.create_sheet("Monthly Schedule")
    rate_changed = schedule["Rate (%)"].ne(schedule["Rate (%)"].shift()) & (schedule.index > 0)
    extra = schedule["Overpayment"] + schedule.get("Regular Extra", 0)
    fills = [RATE_FILL if rc else OVERPAY_FILL if ex > 0 else None
             for rc, ex in zip(rate_changed, extra, strict=True)]
    last = _write_table(ws, schedule, 1, money_fmt, fills)

    # Totals row (values, not formulas, so it matches the app exactly).
    ws.cell(row=last, column=1, value="Total")
    for c, name in enumerate(schedule.columns, start=1):
        if name in ("EMI", "Principal", "Interest", "Overpayment", "Regular Extra"):
            cell = ws.cell(row=last, column=c, value=float(schedule[name].sum()))
            cell.number_format = money_fmt
    for c in range(1, len(schedule.columns) + 1):
        ws.cell(row=last, column=c).font = Font(bold=True)
        ws.cell(row=last, column=c).fill = TOTAL_FILL

    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(schedule.columns))}{last - 1}"
    _autosize(ws, min_width=12)

    # ------------------------------------------------------------ Yearly summary
    ws = wb.create_sheet("Yearly Summary")
    _write_table(ws, yearly, 1, money_fmt)
    ws.freeze_panes = "A2"
    _autosize(ws, min_width=12)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
