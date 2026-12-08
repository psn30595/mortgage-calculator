from datetime import date

import pytest

from mortgage import (
    REDUCE_TENURE,
    build_schedule,
    calculate_emi,
    months_to_repay,
    track_progress,
)

LOAN, RATE, YEARS = 5_000_000, 8.5, 20


def test_emi_matches_standard_formula():
    assert calculate_emi(LOAN, RATE, 240) == pytest.approx(43391.16, abs=0.01)


def test_emi_with_zero_interest():
    assert calculate_emi(120_000, 0, 12) == 10_000


def test_months_to_repay_is_inverse_of_emi():
    emi = calculate_emi(LOAN, RATE, 240)
    assert months_to_repay(LOAN, RATE, emi) == 240


def test_schedule_repays_full_loan():
    result = build_schedule(LOAN, RATE, YEARS)
    df = result.schedule
    assert len(df) == 240
    assert df["Closing Balance"].iloc[-1] == pytest.approx(0, abs=0.01)
    assert result.total_principal == pytest.approx(LOAN)
    assert result.total_interest == pytest.approx(5_413_878.80, abs=0.01)


def test_overpayment_at_threshold_keeps_emi():
    df = build_schedule(LOAN, RATE, YEARS, {12: 1000}, recalc_threshold=1000).schedule
    assert df["EMI"][12] == pytest.approx(df["EMI"][0])


def test_overpayment_above_threshold_recalculates_emi():
    df = build_schedule(LOAN, RATE, YEARS, {12: 500_000}, recalc_threshold=1000).schedule
    expected = calculate_emi(df["Closing Balance"][11], RATE, 240 - 12)
    assert df["EMI"][12] == pytest.approx(expected)
    assert len(df) == 240  # same tenure


def test_reduce_tenure_keeps_emi_and_finishes_early():
    result = build_schedule(LOAN, RATE, YEARS, {12: 500_000}, mode=REDUCE_TENURE)
    df = result.schedule
    assert df["EMI"][12] == pytest.approx(df["EMI"][0])
    assert result.months_taken < 240
    assert df["Closing Balance"].iloc[-1] == pytest.approx(0, abs=0.01)


def test_rate_change_recalculates_emi_over_remaining_months():
    df = build_schedule(LOAN, RATE, YEARS, rate_changes={25: 9.5}).schedule
    assert df["Rate (%)"][23] == RATE
    assert df["Rate (%)"][24] == 9.5
    expected = calculate_emi(df["Opening Balance"][24], 9.5, 240 - 24)
    assert df["EMI"][24] == pytest.approx(expected)
    assert len(df) == 240


def test_rate_change_in_reduce_tenure_mode_keeps_end_date():
    kwargs = dict(overpayments={12: 500_000}, mode=REDUCE_TENURE)
    before = build_schedule(LOAN, RATE, YEARS, **kwargs)
    after = build_schedule(LOAN, RATE, YEARS, rate_changes={30: 7.5}, **kwargs)
    assert after.months_taken == before.months_taken


def test_track_progress_counts_paid_emis():
    result = build_schedule(LOAN, RATE, YEARS)
    df, progress = track_progress(result, LOAN, first_emi=date(2025, 1, 1), today=date(2025, 6, 15))
    assert progress.paid == 6
    assert progress.remaining == 234
    assert progress.interest_paid + progress.interest_left == pytest.approx(result.total_interest)
    assert progress.outstanding == pytest.approx(df["Closing Balance"][5])
    assert progress.next_payment["Date"].date() == date(2025, 7, 1)


def test_track_progress_before_first_emi():
    result = build_schedule(LOAN, RATE, YEARS)
    _, progress = track_progress(result, LOAN, first_emi=date(2030, 1, 1), today=date(2025, 1, 1))
    assert progress.paid == 0
    assert progress.outstanding == LOAN
