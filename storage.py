"""Saving and loading loans to a local JSON file.

The file holds every loan plus which one was open last, so the app reopens
exactly where you left off. It contains personal data and is git-ignored.
"""

import json
import os
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path

from mortgage import REDUCE_EMI

DEFAULT_PATH = Path(__file__).parent / "data" / "loans.json"
FILE_VERSION = 1


def _first_of_this_month() -> date:
    return date.today().replace(day=1)


@dataclass
class Loan:
    name: str = "My loan"
    currency: str = "₹"
    amount: float = 5_000_000.0
    annual_rate: float = 8.5
    years: int = 20
    first_emi: date = field(default_factory=_first_of_this_month)
    mode: str = REDUCE_EMI
    recalc_threshold: float = 1000.0
    monthly_overpayment: float = 0.0
    overpayments: dict[int, float] = field(default_factory=dict)
    rate_changes: dict[int, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Streamlit number inputs need consistent types (e.g. 5000000 -> 5000000.0).
        self.amount = float(self.amount)
        self.annual_rate = float(self.annual_rate)
        self.years = int(self.years)
        self.recalc_threshold = float(self.recalc_threshold)
        self.monthly_overpayment = float(self.monthly_overpayment)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["first_emi"] = self.first_emi.isoformat()
        # JSON object keys must be strings.
        data["overpayments"] = {str(m): v for m, v in self.overpayments.items()}
        data["rate_changes"] = {str(m): v for m, v in self.rate_changes.items()}
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Loan":
        known = {f.name for f in fields(cls)}
        data = {k: v for k, v in data.items() if k in known}  # ignore unknown keys
        if "first_emi" in data:
            data["first_emi"] = date.fromisoformat(data["first_emi"])
        for key in ("overpayments", "rate_changes"):
            if key in data:
                data[key] = {int(m): float(v) for m, v in data[key].items()}
        return cls(**data)


class LoanStore:
    """All saved loans (keyed by a stable id) and the currently open one."""

    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = Path(path)
        self.loans: dict[str, Loan] = {}
        self.active_id = ""
        self.warning: str | None = None  # set if the file couldn't be read

    @classmethod
    def load(cls, path: Path | None = None) -> "LoanStore":
        path = path or Path(os.environ.get("MORTGAGE_DATA_FILE", DEFAULT_PATH))
        store = cls(path)
        if store.path.exists():
            try:
                raw = json.loads(store.path.read_text(encoding="utf-8"))
                store.loans = {lid: Loan.from_dict(d) for lid, d in raw["loans"].items()}
                store.active_id = raw.get("active_id", "")
            except (ValueError, KeyError, TypeError) as exc:
                backup = store.path.with_suffix(".corrupt.json")
                store.path.replace(backup)
                store.loans = {}
                store.warning = f"Couldn't read saved loans ({exc}). The old file was moved to {backup}."
        if not store.loans:
            store.add(Loan())
        if store.active_id not in store.loans:
            store.active_id = next(iter(store.loans))
        return store

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": FILE_VERSION,
            "active_id": self.active_id,
            "loans": {lid: loan.to_dict() for lid, loan in self.loans.items()},
        }
        # Write to a temp file first so a crash can't leave a half-written file.
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def active(self) -> Loan:
        return self.loans[self.active_id]

    def add(self, loan: Loan) -> str:
        loan.name = self.unique_name(loan.name)
        loan_id = uuid.uuid4().hex[:8]
        self.loans[loan_id] = loan
        self.active_id = loan_id
        return loan_id

    def delete(self, loan_id: str) -> None:
        if len(self.loans) <= 1:
            raise ValueError("Can't delete the only loan.")
        del self.loans[loan_id]
        if self.active_id == loan_id:
            self.active_id = next(iter(self.loans))

    def unique_name(self, name: str, ignore_id: str | None = None) -> str:
        """Return name, or name (2), name (3)... if it's already taken."""
        taken = {loan.name for lid, loan in self.loans.items() if lid != ignore_id}
        candidate, n = name, 2
        while candidate in taken:
            candidate, n = f"{name} ({n})", n + 1
        return candidate
