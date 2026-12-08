"""Mortgage calculation logic. Pure functions, no UI code."""

import math
from dataclasses import dataclass
from datetime import date

import pandas as pd

REDUCE_EMI = "reduce_emi"
REDUCE_TENURE = "reduce_tenure"


def calculate_emi(principal: float, annual_rate: float, months: int) -> float:
    """Standard EMI formula: P * r * (1+r)^n / ((1+r)^n - 1)."""
    if months <= 0 or principal <= 0:
        return 0.0
    r = annual_rate / 12 / 100
    if r == 0:
        return principal / months
    factor = (1 + r) ** months
    return principal * r * factor / (factor - 1)


def months_to_repay(principal: float, annual_rate: float, emi: float) -> int:
    """How many months a given EMI needs to clear the principal."""
    if principal <= 0:
        return 0
    r = annual_rate / 12 / 100
    if r == 0:
        return math.ceil(principal / emi - 1e-9)
    if emi <= principal * r:  # EMI doesn't even cover the interest
        return 10**6
    return math.ceil(-math.log(1 - r * principal / emi) / math.log(1 + r) - 1e-9)


@dataclass
class ScheduleResult:
    schedule: pd.DataFrame
    initial_emi: float
    total_interest: float
    total_principal: float
    total_overpayment: float
    total_paid: float
    months_taken: int


def build_schedule(
    loan_amount: float,
    annual_rate: float,
    years: int,
    overpayments: dict[int, float] | None = None,
    monthly_overpayment: float = 0.0,
    mode: str = REDUCE_EMI,
    rate_changes: dict[int, float] | None = None,
    recalc_threshold: float = 0.0,
) -> ScheduleResult:
    """Build a month-by-month amortization schedule.

    overpayments:        {month_number: amount} one-off extra payments.
    monthly_overpayment: extra amount paid every month.
    rate_changes:        {month_number: new_annual_rate}; the new rate applies
                         from that month's interest onwards.
    recalc_threshold:    in REDUCE_EMI mode the EMI is only recalculated when
                         the month's total overpayment is above this amount;
                         smaller overpayments still cut the principal.
    mode:
      REDUCE_EMI    - after an overpayment the EMI is recalculated from the
                      remaining principal over the remaining (original) months,
                      so the term stays the same but the monthly payment drops.
      REDUCE_TENURE - the EMI stays the same, so the loan finishes earlier.

    On a rate change the EMI is recalculated from the outstanding principal:
    over the remaining original months (REDUCE_EMI), or over the months the
    loan was on track to take (REDUCE_TENURE), so the end date is kept.
    """
    overpayments = overpayments or {}
    rate_changes = rate_changes or {}
    total_months = years * 12
    balance = float(loan_amount)
    rate = annual_rate
    emi = calculate_emi(balance, rate, total_months)
    initial_emi = emi

    rows = []
    for month in range(1, total_months + 1):
        if month in rate_changes and rate_changes[month] != rate:
            if mode == REDUCE_EMI:
                remaining = total_months - month + 1
            else:
                remaining = months_to_repay(balance, rate, emi)
            rate = rate_changes[month]
            emi = calculate_emi(balance, rate, remaining)

        opening = balance
        interest = balance * rate / 12 / 100
        principal = min(emi - interest, balance)
        balance -= principal

        extra = min(overpayments.get(month, 0.0) + monthly_overpayment, balance)
        balance -= extra

        rows.append(
            {
                "Month": month,
                "Year": (month - 1) // 12 + 1,
                "Rate (%)": rate,
                "Opening Balance": opening,
                "EMI": principal + interest,
                "Principal": principal,
                "Interest": interest,
                "Overpayment": extra,
                "Closing Balance": max(balance, 0.0),
            }
        )

        if balance <= 0.005:
            break
        if mode == REDUCE_EMI and extra > recalc_threshold:
            emi = calculate_emi(balance, rate, total_months - month)

    df = pd.DataFrame(rows)
    total_interest = df["Interest"].sum()
    total_overpayment = df["Overpayment"].sum()
    total_principal = df["Principal"].sum() + total_overpayment
    return ScheduleResult(
        schedule=df,
        initial_emi=initial_emi,
        total_interest=total_interest,
        total_principal=total_principal,
        total_overpayment=total_overpayment,
        total_paid=total_principal + total_interest,
        months_taken=len(df),
    )


@dataclass
class Progress:
    """Where the loan stands on a given day."""

    paid: int
    remaining: int
    interest_paid: float
    interest_left: float
    principal_paid: float
    outstanding: float
    next_payment: pd.Series | None  # schedule row of the next EMI, None once the loan is closed


def track_progress(
    result: ScheduleResult, loan_amount: float, first_emi: date, today: date
) -> tuple[pd.DataFrame, Progress]:
    """Add Date/Paid columns to the schedule and summarise payments made up to today."""
    df = result.schedule.copy()
    df["Date"] = pd.date_range(first_emi, periods=len(df), freq=pd.DateOffset(months=1))
    df["Paid"] = df["Date"].dt.date <= today

    paid_df = df[df["Paid"]]
    paid = len(paid_df)
    interest_paid = paid_df["Interest"].sum()
    progress = Progress(
        paid=paid,
        remaining=len(df) - paid,
        interest_paid=interest_paid,
        interest_left=result.total_interest - interest_paid,
        principal_paid=paid_df["Principal"].sum() + paid_df["Overpayment"].sum(),
        outstanding=paid_df["Closing Balance"].iloc[-1] if paid else loan_amount,
        next_payment=df.iloc[paid] if paid < len(df) else None,
    )
    return df, progress
