"""End-to-end checks of the Streamlit app using Streamlit's AppTest."""

import json

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture
def data_file(tmp_path, monkeypatch):
    path = tmp_path / "loans.json"
    monkeypatch.setenv("MORTGAGE_DATA_FILE", str(path))
    return path


def run_app() -> AppTest:
    return AppTest.from_file("../app.py", default_timeout=30).run()


def metric(at: AppTest, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


def test_app_renders_without_errors(data_file):
    at = run_app()
    assert not at.exception
    assert metric(at, "Starting EMI") == "₹43,391.16"


def test_changes_are_saved_and_restored(data_file):
    at = run_app()
    at.number_input(key="f_amount").set_value(3_000_000.0).run()
    at.session_state["overpayments"] = {6: 100_000.0}
    at.run()
    saved = json.loads(data_file.read_text(encoding="utf-8"))
    loan = next(iter(saved["loans"].values()))
    assert loan["amount"] == 3_000_000.0
    assert loan["overpayments"] == {"6": 100_000.0}

    # A fresh session (like restarting the app) opens the saved loan.
    at2 = run_app()
    assert at2.number_input(key="f_amount").value == 3_000_000.0
    assert metric(at2, "Total overpayment") == "₹100,000.00"


def test_add_switch_and_delete_loans(data_file):
    at = run_app()
    first_id = at.session_state["loan_select"]

    at.text_input(key="new_loan_name").input("Flat")
    next(b for b in at.button if "Add loan" in b.label).click().run()
    assert not at.exception
    assert "Flat" in at.title[0].value
    flat_id = at.session_state["loan_select"]
    assert flat_id != first_id

    at.number_input(key="f_rate").set_value(7.0).run()
    loans = {d["name"]: d for d in json.loads(data_file.read_text())["loans"].values()}
    assert set(loans) == {"My loan", "Flat"}
    assert loans["Flat"]["annual_rate"] == 7.0
    assert loans["My loan"]["annual_rate"] == 8.5

    # Switching back loads the first loan's values.
    at.selectbox(key="loan_select").set_value(first_id).run()
    assert at.number_input(key="f_rate").value == 8.5

    # Delete "Flat".
    at.selectbox(key="loan_select").set_value(flat_id).run()
    at.checkbox(key="confirm_delete").check().run()
    next(b for b in at.button if "Delete" in b.label).click().run()
    assert not at.exception
    saved = json.loads(data_file.read_text())
    assert list(saved["loans"]) == [first_id]
    assert saved["active_id"] == first_id
