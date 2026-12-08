# 🏠 Mortgage Calculator

A Python and Streamlit web app for tracking one or more mortgages. It calculates the EMI, total
interest and a month-by-month principal/interest breakdown, and handles overpayments and
interest-rate changes. Everything is saved automatically, so the app reopens where you left off.

## Features
- **EMI and amortization schedule:** loan amount, interest rate and tenure give the EMI, total
  interest, total payable, and a monthly and yearly breakdown.
- **Overpayments:** enter one-time overpayments directly in the schedule table, and optionally
  a regular monthly extra payment.
  - **Reduce EMI:** the EMI is recalculated from the remaining principal over the remaining
    months, but only when the overpayment is above a threshold you set.
  - **Reduce tenure:** the EMI stays the same and the loan closes earlier.
- **Interest-rate changes:** change the rate from any month; the schedule carries on from there.
- **Where you are today:** interest and principal paid so far, what is still to pay, and the
  next EMI.
- **Multiple loans:** add, rename, copy (for "what if" scenarios) and delete loans. Every change
  is saved automatically.
- **Charts:** paid vs remaining, yearly principal vs interest, balance over time, and EMI per
  month. Rate changes and today's date are marked.
- **Excel export:** one `.xlsx` file (Summary, Monthly Schedule and Yearly Summary tabs) that
  can be imported into Google Sheets or opened in Excel.

## Project structure
| Path | Purpose |
|---|---|
| `app.py` | Streamlit UI (sidebar, metrics, charts, editable schedule, export) |
| `mortgage.py` | Calculation logic (EMI formula, amortization schedule, progress as of today) |
| `storage.py` | Saving and loading loans to a local JSON file |
| `export.py` | Excel export |
| `tests/` | Automated tests (pytest) |
| `requirements.txt` | Runtime dependencies |
| `requirements-dev.txt` | Runtime dependencies plus test tools |

## Requirements
- **Python 3.10 or newer.** Installation steps for each OS are below.
- Python packages (listed in `requirements.txt`, installed during setup):

| Package | Used for |
|---|---|
| `streamlit` (1.35+) | Web UI |
| `pandas` (2.0+) | Schedule tables and calculations |
| `plotly` (5.20+) | Interactive charts |
| `openpyxl` (3.1+) | Excel (.xlsx) export |

Get the code with `git clone <repo-url>`, or download it as a ZIP and extract it.

---

## 🍎 macOS

**1. Install Python (skip if `python3 --version` shows 3.10 or newer)**
- Download it from https://www.python.org/downloads/macos/, or
- with Homebrew: `brew install python`

**2. Set up (one time)**
```bash
cd /path/to/mortgage-calculator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**3. Run (every time)**
```bash
cd /path/to/mortgage-calculator
source .venv/bin/activate
streamlit run app.py
```

---

## 🐧 Linux

**1. Install Python (skip if `python3 --version` shows 3.10 or newer and `python3 -m venv` works)**
```bash
# Ubuntu / Debian
sudo apt update && sudo apt install -y python3 python3-venv python3-pip

# Fedora / RHEL
sudo dnf install -y python3 python3-pip

# Arch
sudo pacman -S python python-pip
```

**2. Set up (one time)**
```bash
cd /path/to/mortgage-calculator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**3. Run (every time)**
```bash
cd /path/to/mortgage-calculator
source .venv/bin/activate
streamlit run app.py
```

---

## 🪟 Windows

**1. Install Python (skip if `python --version` shows 3.10 or newer)**
- Download it from https://www.python.org/downloads/windows/ and tick
  **"Add python.exe to PATH"** in the installer, or
- with winget: `winget install Python.Python.3.12`

Open a new terminal after installing. If `python` isn't found, try `py` instead.

**2. Set up (one time)**

Command Prompt:
```bat
cd C:\path\to\mortgage-calculator
python -m venv .venv
.venv\Scripts\activate.bat
pip install -r requirements.txt
```

PowerShell:
```powershell
cd C:\path\to\mortgage-calculator
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
If PowerShell says running scripts is disabled, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

**3. Run (every time)**
```bat
cd C:\path\to\mortgage-calculator
.venv\Scripts\activate
streamlit run app.py
```

---

## After starting (all OSes)
- Your browser opens at **http://localhost:8501**. If it doesn't, open that address yourself.
- To stop the app, press `Ctrl+C` in the terminal.
- The first time you run it, Streamlit asks for an email address. Press Enter to skip it.
  To avoid the question, run `streamlit run app.py --server.headless true`.
- If port 8501 is already in use, run `streamlit run app.py --server.port 8502`.
- If `streamlit` isn't found, activate the virtual environment first, or run
  `python -m streamlit run app.py` (`python3` on macOS/Linux).

## Using the app

### Multiple loans
Use **🏦 Loan → Open loan** in the sidebar to switch between loans. Under **Add, rename or delete
loans** you can:
- **Add** a new loan. Tick "Copy the current loan" to start from a copy, which is useful for
  trying out a "what if" scenario without changing the original.
- **Rename** the current loan.
- **Delete** the current loan. You have to tick the confirmation box first, and you can't delete
  your only loan.

### Overpayments and rate changes
Both are entered directly in the **Monthly schedule** table. Type a value in the
**Overpayment** or **Rate (%)** column of any month and press Enter.

- **Reduce EMI (same tenure):** an overpayment above the threshold (default 1,000, set in
  the sidebar) recalculates the EMI from the remaining principal over the remaining months.
  Smaller overpayments still reduce the principal, but the EMI stays the same.
- **Reduce tenure (same EMI):** the EMI stays the same and the loan closes earlier.
- **Rate change:** the new rate applies from that month onwards, and the EMI is recalculated
  from the outstanding principal. In Reduce tenure mode, the current end date is kept.

### Where you are today
Set the **First EMI date** in the sidebar. The app counts EMIs dated today or earlier as
paid, and shows interest and principal paid so far against what is still to pay.

### Export to Excel / Google Sheets
Click **📊 Download Excel** (in the sidebar or at the bottom of the page). You get one `.xlsx`
file with every table and figure from the app, without the charts:

| Tab | Contents |
|---|---|
| **Summary** | Loan details, results, "Where you are today", overpayments and rate changes |
| **Monthly Schedule** | Full month-by-month table with a totals row. Overpayment months are green and rate-change months are orange |
| **Yearly Summary** | Year-by-year totals |

**Import into Google Sheets:** open a sheet, go to **File → Import → Upload**, choose the
file, then pick **Insert new sheet(s)** (adds the 3 tabs) or **Replace spreadsheet**.

## Your data and privacy
- Loans are saved to **`data/loans.json`** inside the project folder. Nothing is sent anywhere.
- `data/` is listed in `.gitignore`, so your loan details are never committed to git.
- **Backup:** copy `data/loans.json`. **Start fresh:** delete it.
- To keep the file somewhere else, set the `MORTGAGE_DATA_FILE` environment variable, e.g.
  `MORTGAGE_DATA_FILE=~/Documents/loans.json streamlit run app.py`.
- The app is meant for **local, single-user** use. If you deploy it to a server, every
  visitor shares the same saved loans.

## Running the tests
```bash
pip install -r requirements-dev.txt
python -m pytest
```
The tests cover the calculations, saving and loading, the Excel export, and the app itself
(using Streamlit's `AppTest`). They write to a temporary file, never to your `data/loans.json`.
