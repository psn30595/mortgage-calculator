from io import BytesIO

import pandas as pd
import pytest
from openpyxl import load_workbook

from export import build_excel
from mortgage import build_schedule


def make_workbook():
    df = build_schedule(1_000_000, 9, 10, overpayments={6: 50_000}, rate_changes={13: 10}).schedule
    yearly = df.groupby("Year")[["Principal", "Interest"]].sum().reset_index()
    summary = [("Loan details", [("Loan amount", 1_000_000.0, "money"),
                                 ("Starting interest rate", 9.0, "percent")])]
    data = build_excel(
        "₹", summary, schedule=df, yearly=yearly,
        overpayments=pd.DataFrame([(6, 50_000.0)], columns=["Month", "Amount"]),
        rate_changes=pd.DataFrame(columns=["From month", "New rate (%)"]),
    )
    return df, load_workbook(BytesIO(data))


def test_workbook_has_three_tabs():
    _, wb = make_workbook()
    assert wb.sheetnames == ["Summary", "Monthly Schedule", "Yearly Summary"]


def test_monthly_tab_has_all_rows_and_totals():
    df, wb = make_workbook()
    ws = wb["Monthly Schedule"]
    assert ws.max_row == len(df) + 2  # header + rows + totals
    assert ws.cell(ws.max_row, 1).value == "Total"
    interest_col = list(df.columns).index("Interest") + 1
    assert ws.cell(ws.max_row, interest_col).value == pytest.approx(df["Interest"].sum())


def test_summary_values_are_numbers_with_formats():
    _, wb = make_workbook()
    ws = wb["Summary"]
    assert ws["B4"].value == 1_000_000
    assert ws["B4"].number_format == '"₹"#,##0.00'
    assert ws["B5"].number_format == '0.00"%"'
