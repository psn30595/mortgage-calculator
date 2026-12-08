import json
from datetime import date

import pytest

from mortgage import REDUCE_TENURE
from storage import Loan, LoanStore


def test_missing_file_starts_with_one_default_loan(tmp_path):
    store = LoanStore.load(tmp_path / "loans.json")
    assert len(store.loans) == 1
    assert store.active.name == "My loan"


def test_round_trip_keeps_everything(tmp_path):
    path = tmp_path / "loans.json"
    store = LoanStore.load(path)
    loan = Loan(name="Flat", currency="£", amount=250_000, annual_rate=4.2, years=25,
                first_emi=date(2024, 3, 1), mode=REDUCE_TENURE, recalc_threshold=500,
                monthly_overpayment=100, overpayments={6: 5000.0}, rate_changes={13: 4.8})
    loan_id = store.add(loan)
    store.save()

    reloaded = LoanStore.load(path)
    assert reloaded.active_id == loan_id
    assert reloaded.active == loan
    assert set(reloaded.active.overpayments) == {6}  # month keys come back as ints


def test_numbers_are_normalised():
    loan = Loan.from_dict({"amount": 5000000, "years": "20"})
    assert isinstance(loan.amount, float)
    assert loan.years == 20


def test_unknown_keys_are_ignored():
    assert Loan.from_dict({"name": "X", "something_new": 1}).name == "X"


def test_corrupt_file_is_backed_up(tmp_path):
    path = tmp_path / "loans.json"
    path.write_text("{not json")
    store = LoanStore.load(path)
    assert store.warning
    assert len(store.loans) == 1
    assert (tmp_path / "loans.corrupt.json").exists()


def test_names_are_made_unique(tmp_path):
    store = LoanStore.load(tmp_path / "loans.json")
    store.add(Loan(name="My loan"))
    assert sorted(loan.name for loan in store.loans.values()) == ["My loan", "My loan (2)"]


def test_cannot_delete_last_loan(tmp_path):
    store = LoanStore.load(tmp_path / "loans.json")
    with pytest.raises(ValueError):
        store.delete(store.active_id)


def test_delete_switches_to_remaining_loan(tmp_path):
    store = LoanStore.load(tmp_path / "loans.json")
    first_id = store.active_id
    second_id = store.add(Loan(name="Second"))
    store.delete(second_id)
    assert store.active_id == first_id


def test_saved_file_is_readable_json(tmp_path):
    path = tmp_path / "loans.json"
    store = LoanStore.load(path)
    store.save()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["active_id"] == store.active_id
    assert not (tmp_path / "loans.tmp").exists()
