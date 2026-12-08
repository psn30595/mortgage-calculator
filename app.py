"""Mortgage Calculator - Streamlit UI.

Run with:  streamlit run app.py
"""

from dataclasses import dataclass, replace
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from export import build_excel
from mortgage import (
    REDUCE_EMI,
    REDUCE_TENURE,
    Progress,
    ScheduleResult,
    build_schedule,
    track_progress,
)
from storage import Loan, LoanStore

CURRENCIES = ["₹", "$", "£", "€"]
MODE_LABELS = {REDUCE_EMI: "Reduce EMI (same tenure)", REDUCE_TENURE: "Reduce tenure (same EMI)"}
COLORS = {
    "principal": "#2E86DE",
    "principal_light": "#A9CCF5",
    "interest": "#EE5253",
    "interest_light": "#F7B0B0",
    "overpayment": "#10AC84",
    "baseline": "#8395A7",
    "today": "#576574",
    "rate_change": "#FF9F43",
}
CHART_MARGIN = dict(t=10, b=10, l=10, r=10)
EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
IMPORT_HELP = (
    "To open in Google Sheets: **File → Import → Upload**, choose the file, then pick "
    "**Insert new sheet(s)** or **Replace spreadsheet**."
)
CSS = """
<style>
div[data-testid="stMetric"] {
    background: rgba(120, 120, 120, 0.08);
    border: 1px solid rgba(120, 120, 120, 0.25);
    border-radius: 12px;
    padding: 14px 18px;
}
/* Wrap long values/labels instead of cutting them off with "..." */
div[data-testid="stMetricValue"] { font-size: 1.6rem; }
div[data-testid="stMetricValue"] *, div[data-testid="stMetricLabel"] * {
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
}
</style>
"""

# Sidebar widget key for each Loan field that has an input widget.
FIELD_KEYS = {
    "currency": "f_currency",
    "amount": "f_amount",
    "annual_rate": "f_rate",
    "years": "f_years",
    "first_emi": "f_first_emi",
    "mode": "f_mode",
    "recalc_threshold": "f_threshold",
    "monthly_overpayment": "f_monthly_extra",
}

ss = st.session_state


# ============================================================ Loan state & saving
def get_store() -> LoanStore:
    """Load saved loans once per browser session."""
    if "store" not in ss:
        ss.store = LoanStore.load()
        open_loan(ss.store)
    return ss.store


def open_loan(store: LoanStore) -> None:
    """Copy the active loan into the widgets' session state."""
    loan = store.active
    for field_name, key in FIELD_KEYS.items():
        ss[key] = getattr(loan, field_name)
    if ss.f_currency not in CURRENCIES:
        ss.f_currency = CURRENCIES[0]
    ss.overpayments = dict(loan.overpayments)
    ss.rate_changes = dict(loan.rate_changes)
    ss.loan_select = store.active_id
    ss.rename_to = loan.name
    # New key -> the schedule editor is rebuilt for this loan.
    ss.editor_ver = ss.get("editor_ver", 0) + 1


def loan_from_state(name: str) -> Loan:
    values = {field_name: ss[key] for field_name, key in FIELD_KEYS.items()}
    return Loan(name=name, overpayments=dict(ss.overpayments),
                rate_changes=dict(ss.rate_changes), **values)


def autosave(store: LoanStore, loan: Loan) -> None:
    if loan != store.active:
        store.loans[store.active_id] = loan
        store.save()


# ============================================================ Callbacks
def switch_loan() -> None:
    ss.store.active_id = ss.loan_select
    ss.store.save()
    open_loan(ss.store)


def add_loan() -> None:
    store = ss.store
    name = ss.new_loan_name.strip() or "New loan"
    if ss.copy_current:
        current = store.active
        loan = replace(current, name=name, overpayments=dict(current.overpayments),
                       rate_changes=dict(current.rate_changes))
    else:
        loan = Loan(name=name, currency=store.active.currency)
    store.add(loan)
    store.save()
    open_loan(store)
    ss.new_loan_name = ""


def rename_loan() -> None:
    store = ss.store
    new_name = ss.rename_to.strip()
    if new_name:
        store.active.name = store.unique_name(new_name, ignore_id=store.active_id)
        store.save()
    ss.rename_to = store.active.name


def delete_loan() -> None:
    store = ss.store
    store.delete(store.active_id)
    store.save()
    open_loan(store)
    ss.confirm_delete = False


def clear_adjustments(name: str) -> None:
    ss[name] = {}
    ss.editor_ver += 1


def apply_table_edits(key: str, view: pd.DataFrame, start_rate: float) -> None:
    """Copy edits made in the schedule table into session state."""
    ops, rates = ss.overpayments, ss.rate_changes
    for idx, changes in ss[key]["edited_rows"].items():
        month = int(view.iloc[idx]["Month"])
        if "Overpayment" in changes:
            amount = changes["Overpayment"] or 0
            if amount > 0:
                ops[month] = float(amount)
            else:
                ops.pop(month, None)
        if "Rate (%)" in changes:
            new_rate = changes["Rate (%)"]
            prev_rate = view.iloc[idx - 1]["Rate (%)"] if idx > 0 else start_rate
            if new_rate is None or new_rate == prev_rate:
                rates.pop(month, None)
            else:
                rates[month] = float(new_rate)
    ss.editor_ver += 1


# ============================================================ Calculation
@dataclass
class Calc:
    loan: Loan
    base: ScheduleResult    # same loan without overpayments (rate changes included)
    result: ScheduleResult  # with overpayments
    df: pd.DataFrame        # schedule with Date and Paid columns
    progress: Progress

    @property
    def has_overpay(self) -> bool:
        return self.result.total_overpayment > 0

    @property
    def months_saved(self) -> int:
        return self.base.months_taken - self.result.months_taken

    def money(self, value: float) -> str:
        return f"{self.loan.currency}{value:,.2f}"


def calculate(loan: Loan, today: date) -> Calc:
    base = build_schedule(loan.amount, loan.annual_rate, loan.years, rate_changes=loan.rate_changes)
    result = build_schedule(
        loan.amount, loan.annual_rate, loan.years, loan.overpayments, loan.monthly_overpayment,
        loan.mode, loan.rate_changes, loan.recalc_threshold,
    )
    df, progress = track_progress(result, loan.amount, loan.first_emi, today)
    return Calc(loan, base, result, df, progress)


def years_months(months: int) -> str:
    return f"{months // 12}y {months % 12}m"


# ============================================================ Sidebar
def render_loan_manager(store: LoanStore) -> None:
    st.header("🏦 Loan")
    st.selectbox("Open loan", options=list(store.loans), key="loan_select",
                 format_func=lambda loan_id: store.loans[loan_id].name, on_change=switch_loan)
    st.caption("💾 All changes are saved automatically.")
    with st.expander("Add, rename or delete loans"):
        st.text_input("New loan name", key="new_loan_name", placeholder="e.g. Home loan")
        st.checkbox("Copy the current loan (incl. overpayments)", key="copy_current",
                    help="Handy for trying out 'what if' scenarios without touching the original.")
        st.button("➕ Add loan", on_click=add_loan, width="stretch")
        st.divider()
        st.text_input("Rename current loan", key="rename_to")
        st.button("✏️ Rename", on_click=rename_loan, width="stretch")
        st.divider()
        only_one = len(store.loans) == 1
        st.checkbox(f"Yes, delete “{store.active.name}”", key="confirm_delete", disabled=only_one,
                    help="You can't delete your only loan." if only_one else None)
        st.button("🗑️ Delete loan", on_click=delete_loan, width="stretch",
                  disabled=only_one or not ss.get("confirm_delete"))


def render_loan_inputs() -> None:
    st.header("Loan details")
    st.selectbox("Currency", CURRENCIES, key="f_currency")
    st.number_input("Loan amount", min_value=1000.0, step=50_000.0, format="%.2f", key="f_amount")
    st.number_input("Starting interest rate (% per year)", min_value=0.0, max_value=50.0,
                    step=0.1, key="f_rate")
    st.number_input("Loan tenure (years)", min_value=1, max_value=40, step=1, key="f_years")
    st.date_input("First EMI date", key="f_first_emi",
                  min_value=date(1980, 1, 1), max_value=date(2100, 12, 31),
                  help="Used to work out which EMIs are already paid as of today.")
    st.info(f"Total months: **{ss.f_years * 12}**")

    st.header("Overpayments")
    st.radio("After an overpayment", list(MODE_LABELS), format_func=MODE_LABELS.get, key="f_mode",
             help="Reduce EMI: the EMI is recalculated from the remaining principal over the "
                  "remaining months. Reduce tenure: the EMI stays the same and the loan closes earlier.")
    st.number_input("Recalculate EMI only if overpayment is more than", min_value=0.0, step=500.0,
                    key="f_threshold", disabled=ss.f_mode != REDUCE_EMI,
                    help="Smaller overpayments still reduce the principal, but the EMI stays the same. "
                         "Only used in 'Reduce EMI' mode.")
    st.number_input("Extra payment every month (optional)", min_value=0.0, step=1000.0,
                    key="f_monthly_extra")


def render_adjustments(loan: Loan) -> None:
    """List one-time overpayments and rate changes (they're edited in the schedule table)."""
    if loan.overpayments:
        st.caption("One-time overpayments (edit them in the schedule table):")
        st.dataframe(
            pd.DataFrame(sorted(loan.overpayments.items()),
                         columns=["Month", f"Amount ({loan.currency})"]),
            hide_index=True, width="stretch",
        )
        st.button("Clear overpayments", on_click=clear_adjustments, args=("overpayments",))
    else:
        st.caption("💡 Add one-time overpayments in the **Overpayment** column of the schedule.")

    st.header("Interest rate changes")
    if loan.rate_changes:
        st.dataframe(
            pd.DataFrame(sorted(loan.rate_changes.items()), columns=["From month", "New rate (%)"]),
            hide_index=True, width="stretch",
        )
        st.button("Clear rate changes", on_click=clear_adjustments, args=("rate_changes",))
    else:
        st.caption("💡 Change the **Rate (%)** in any month of the schedule; it applies from then on.")


# ============================================================ Main page
def render_summary(c: Calc, today: date) -> None:
    result, p = c.result, c.progress

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Starting EMI", c.money(result.initial_emi))
    c2.metric("Principal amount", c.money(c.loan.amount))
    c3.metric(
        "Total interest",
        c.money(result.total_interest),
        delta=f"-{c.money(c.base.total_interest - result.total_interest)} saved" if c.has_overpay else None,
        delta_color="inverse" if c.has_overpay else "normal",
    )
    c4.metric("Total amount payable", c.money(result.total_paid))

    st.subheader(f"📍 Where you are today ({today:%d %b %Y})")
    st.progress(p.paid / len(c.df), text=f"{p.paid} of {len(c.df)} EMIs paid")
    p1, p2, p3 = st.columns(3)
    p1.metric("Interest paid so far", c.money(p.interest_paid))
    p2.metric("Interest still to pay", c.money(p.interest_left))
    if p.next_payment is not None:
        nxt = p.next_payment
        p3.metric(f"Next EMI ({nxt['Date']:%b %Y})", c.money(nxt["EMI"]),
                  f"at {nxt['Rate (%)']:.2f}%", delta_color="off")
    else:
        p3.metric("Next EMI", "Loan closed 🎉")
    p4, p5, p6 = st.columns(3)
    p4.metric("Principal paid so far", c.money(p.principal_paid))
    p5.metric("Outstanding principal", c.money(p.outstanding))
    p6.metric("EMIs remaining", f"{p.remaining}", years_months(p.remaining), delta_color="off")

    if c.has_overpay:
        c5, c6, c7, c8 = st.columns(4)
        c5.metric("Total overpayment", c.money(result.total_overpayment))
        if c.loan.mode == REDUCE_EMI:
            c6.metric("Final EMI", c.money(c.df["EMI"].iloc[-1]))
        else:
            c6.metric("EMI (unchanged by overpayments)", c.money(result.initial_emi))
        c7.metric("Interest without overpayment", c.money(c.base.total_interest))
        c8.metric(
            "Loan closes in",
            years_months(result.months_taken),
            delta=f"-{years_months(c.months_saved)} earlier" if c.months_saved else None,
            delta_color="inverse",
        )


def add_markers(fig: go.Figure, c: Calc) -> None:
    """Mark today and every rate change on a month-based chart."""
    paid = c.progress.paid
    if 0 < paid < len(c.df):
        fig.add_vline(x=paid + 0.5, line_dash="dot", line_color=COLORS["today"],
                      annotation_text="Today", annotation_position="top left")
    for month, new_rate in sorted(c.loan.rate_changes.items()):
        if month <= len(c.df):
            fig.add_vline(x=month, line_dash="dash", line_color=COLORS["rate_change"],
                          annotation_text=f"{new_rate:g}%", annotation_position="top right")


def render_charts(c: Calc) -> None:
    df, p = c.df, c.progress

    left, right = st.columns([1, 2])
    with left:
        st.subheader("Paid vs remaining")
        pie = go.Figure(go.Pie(
            labels=["Principal paid", "Principal remaining", "Interest paid", "Interest remaining"],
            values=[p.principal_paid, c.loan.amount - p.principal_paid,
                    p.interest_paid, p.interest_left],
            hole=0.55,
            sort=False,
            marker_colors=[COLORS["principal"], COLORS["principal_light"],
                           COLORS["interest"], COLORS["interest_light"]],
        ))
        pie.update_layout(margin=CHART_MARGIN, height=320)
        st.plotly_chart(pie, width="stretch")

    with right:
        st.subheader("Yearly principal vs interest")
        yearly = df.groupby("Year")[["Principal", "Interest", "Overpayment"]].sum().reset_index()
        bar = go.Figure()
        bar.add_bar(x=yearly["Year"], y=yearly["Principal"], name="Principal",
                    marker_color=COLORS["principal"])
        bar.add_bar(x=yearly["Year"], y=yearly["Interest"], name="Interest",
                    marker_color=COLORS["interest"])
        if c.has_overpay:
            bar.add_bar(x=yearly["Year"], y=yearly["Overpayment"], name="Overpayment",
                        marker_color=COLORS["overpayment"])
        bar.update_layout(barmode="stack", xaxis_title="Year", height=320, margin=CHART_MARGIN,
                          legend=dict(orientation="h", y=1.1))
        st.plotly_chart(bar, width="stretch")

    st.subheader("Outstanding balance over time")
    line = go.Figure()
    line.add_scatter(x=c.base.schedule["Month"], y=c.base.schedule["Closing Balance"],
                     name="Without overpayment", line=dict(color=COLORS["baseline"], dash="dash"))
    if c.has_overpay:
        line.add_scatter(x=df["Month"], y=df["Closing Balance"], name="With overpayment",
                         line=dict(color=COLORS["overpayment"]))
    line.update_layout(xaxis_title="Month", height=350, margin=CHART_MARGIN)
    add_markers(line, c)
    st.plotly_chart(line, width="stretch")

    st.subheader("EMI per month (principal + interest)")
    emi_chart = go.Figure()
    emi_chart.add_bar(x=df["Month"], y=df["Principal"], name="Principal",
                      marker_color=COLORS["principal"])
    emi_chart.add_bar(x=df["Month"], y=df["Interest"], name="Interest",
                      marker_color=COLORS["interest"])
    emi_chart.update_layout(barmode="stack", bargap=0, xaxis_title="Month", height=300,
                            margin=CHART_MARGIN, legend=dict(orientation="h", y=1.1))
    add_markers(emi_chart, c)
    st.plotly_chart(emi_chart, width="stretch")


def schedule_view(c: Calc) -> pd.DataFrame:
    """The monthly schedule as shown in the editable table."""
    df, loan = c.df, c.loan
    view = pd.DataFrame({
        "Month": df["Month"],
        "Date": df["Date"].dt.strftime("%b %Y"),
        "Status": df["Paid"].map({True: "✅ Paid", False: "Upcoming"}),
        "Rate (%)": df["Rate (%)"],
        "Opening Balance": df["Opening Balance"],
        "EMI": df["EMI"],
        "Principal": df["Principal"],
        "Interest": df["Interest"],
        "Overpayment": df["Month"].map(loan.overpayments).fillna(0.0),
    })
    if loan.monthly_overpayment > 0:
        view["Regular Extra"] = df["Overpayment"] - view["Overpayment"]
    view["Closing Balance"] = df["Closing Balance"]
    return view


def yearly_summary(c: Calc) -> pd.DataFrame:
    return (
        c.df.groupby("Year")
        .agg({"Rate (%)": "last", "EMI": "sum", "Principal": "sum", "Interest": "sum",
              "Overpayment": "sum", "Closing Balance": "last"})
        .reset_index()
        .rename(columns={"EMI": "Total Paid (EMI)", "Rate (%)": "Rate (%) at year end"})
    )


def render_schedule_editor(c: Calc, view: pd.DataFrame) -> None:
    currency = c.loan.currency
    threshold_note = (f" An overpayment above {c.money(c.loan.recalc_threshold)} recalculates "
                      "the upcoming EMI." if c.loan.mode == REDUCE_EMI else "")
    st.caption("✏️ Type an amount in **Overpayment** or a new **Rate (%)** in any row and press "
               "Enter. A new rate applies from that month onwards." + threshold_note)

    def money_col(label: str) -> st.column_config.NumberColumn:
        return st.column_config.NumberColumn(f"{label} ({currency})", format="localized")

    editor_key = f"schedule_{ss.editor_ver}"
    st.data_editor(
        view,
        key=editor_key,
        on_change=apply_table_edits,
        args=(editor_key, view, c.loan.annual_rate),
        disabled=[col for col in view.columns if col not in ("Overpayment", "Rate (%)")],
        column_config={
            "Rate (%)": st.column_config.NumberColumn(
                "Rate (%) ✏️", min_value=0.0, max_value=50.0, step=0.05, format="%.2f%%"),
            "Overpayment": st.column_config.NumberColumn(
                f"Overpayment ({currency}) ✏️", min_value=0.0, step=1000.0, format="localized"),
            **{col: money_col(col) for col in ["Opening Balance", "EMI", "Principal", "Interest",
                                               "Regular Extra", "Closing Balance"]},
        },
        hide_index=True,
        width="stretch",
        height=450,
    )


def render_yearly_table(c: Calc, yearly: pd.DataFrame) -> None:
    formats = {col: (lambda v: f"{v:.2f}%") if col.startswith("Rate") else c.money
               for col in yearly.columns if col != "Year"}
    st.dataframe(yearly.style.format(formats), width="stretch", hide_index=True)


# ============================================================ Export
def export_summary(c: Calc, today: date) -> list:
    loan, result, p = c.loan, c.result, c.progress
    next_payment = []
    if p.next_payment is not None:
        next_payment = [
            ("Next EMI date", p.next_payment["Date"].date(), "date"),
            ("Next EMI amount", p.next_payment["EMI"], "money"),
            ("Next EMI rate", p.next_payment["Rate (%)"], "percent"),
        ]
    threshold = ([("Recalculate EMI if overpayment is more than", loan.recalc_threshold, "money")]
                 if loan.mode == REDUCE_EMI else [])
    return [
        ("Loan details", [
            ("Loan name", loan.name, "text"),
            ("Loan amount", loan.amount, "money"),
            ("Starting interest rate", loan.annual_rate, "percent"),
            ("Tenure (years)", loan.years, "int"),
            ("Tenure (months)", loan.years * 12, "int"),
            ("First EMI date", loan.first_emi, "date"),
            ("After an overpayment", MODE_LABELS[loan.mode], "text"),
            *threshold,
            ("Extra payment every month", loan.monthly_overpayment, "money"),
        ]),
        ("Results", [
            ("Starting EMI", result.initial_emi, "money"),
            ("Final EMI", c.df["EMI"].iloc[-1], "money"),
            ("Total interest", result.total_interest, "money"),
            ("Total amount payable", result.total_paid, "money"),
            ("Total overpayment", result.total_overpayment, "money"),
            ("Interest without overpayment", c.base.total_interest, "money"),
            ("Interest saved by overpayments", c.base.total_interest - result.total_interest, "money"),
            ("Loan closes in (months)", result.months_taken, "int"),
            ("Loan closes on", c.df["Date"].iloc[-1].date(), "date"),
            ("Months saved", c.months_saved, "int"),
        ]),
        (f"Where you are today ({today:%d %b %Y})", [
            ("EMIs paid", p.paid, "int"),
            ("EMIs remaining", p.remaining, "int"),
            ("Interest paid so far", p.interest_paid, "money"),
            ("Interest still to pay", p.interest_left, "money"),
            ("Principal paid so far", p.principal_paid, "money"),
            ("Outstanding principal", p.outstanding, "money"),
            *next_payment,
        ]),
    ]


def render_export(c: Calc, view: pd.DataFrame, yearly: pd.DataFrame, today: date) -> None:
    loan, df = c.loan, c.df

    def month_date(month: int) -> pd.Timestamp:
        return pd.Timestamp(loan.first_emi) + pd.DateOffset(months=month - 1)

    excel_bytes = build_excel(
        loan.currency,
        export_summary(c, today),
        schedule=view.assign(Date=df["Date"],
                             Status=df["Paid"].map({True: "Paid", False: "Upcoming"})),
        yearly=yearly,
        overpayments=pd.DataFrame(
            [(m, month_date(m), a) for m, a in sorted(loan.overpayments.items())],
            columns=["Month", "Date", "Amount"]),
        rate_changes=pd.DataFrame(
            [(m, month_date(m), r) for m, r in sorted(loan.rate_changes.items())],
            columns=["From month", "Date", "New rate (%)"]),
        title=f"Mortgage Calculator - {loan.name}",
    )
    safe_name = "".join(ch if ch.isalnum() else "_" for ch in loan.name).strip("_") or "loan"
    excel_name = f"mortgage_{safe_name}_{today:%Y-%m-%d}.xlsx"

    with st.sidebar:
        st.header("Export")
        st.download_button("📊 Download Excel (all tables)", excel_bytes, file_name=excel_name,
                           mime=EXCEL_MIME, type="primary", key="excel_sidebar")
        st.caption(IMPORT_HELP)

    st.divider()
    st.subheader("📊 Export")
    e1, e2 = st.columns(2)
    e1.download_button("📊 Download Excel (Summary + Monthly + Yearly)", excel_bytes,
                       file_name=excel_name, mime=EXCEL_MIME, type="primary", key="excel_main",
                       width="stretch")
    e2.download_button(
        "⬇️ Download monthly schedule only (CSV)",
        df.assign(Date=df["Date"].dt.strftime("%Y-%m-%d")).drop(columns="Paid").round(2)
        .to_csv(index=False).encode(),
        file_name=excel_name.replace(".xlsx", ".csv"),
        mime="text/csv",
        width="stretch",
    )
    st.caption(IMPORT_HELP)


# ============================================================ App
def main() -> None:
    st.set_page_config(page_title="Mortgage Calculator", page_icon="🏠", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)

    store = get_store()
    if store.warning:
        st.warning(store.warning)
        store.warning = None
    today = date.today()

    with st.sidebar:
        render_loan_manager(store)
        render_loan_inputs()
    loan = loan_from_state(store.active.name)
    autosave(store, loan)
    with st.sidebar:
        render_adjustments(loan)

    st.title(f"🏠 Mortgage Calculator · {loan.name}")
    st.caption("Enter your loan details, then add overpayments or interest-rate changes directly "
               "in the monthly schedule. Everything updates instantly and is saved automatically.")

    c = calculate(loan, today)
    render_summary(c, today)
    st.divider()
    render_charts(c)

    st.divider()
    view, yearly = schedule_view(c), yearly_summary(c)
    tab_monthly, tab_yearly = st.tabs(["📅 Monthly schedule (editable)", "📆 Yearly summary"])
    with tab_monthly:
        render_schedule_editor(c, view)
    with tab_yearly:
        render_yearly_table(c, yearly)

    render_export(c, view, yearly, today)


main()
