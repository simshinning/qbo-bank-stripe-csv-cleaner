# QBO Bank & Stripe CSV Pre-Import Cleaner

A lightweight Python utility built for **multi-entity QuickBooks Online (QBO)** accounting workflows. It converts raw bank CSV exports and Stripe merchant payout logs into standardized, audit-ready QBO import files—eliminating manual spreadsheet cleanup and preventing gross-to-net revenue understatement.

## Key Accounting Controls Automated
1. **Standardized QBO 3-Column Formatting:** Converts mixed date formats (`YYYY-MM-DD`, `DD/MM/YYYY`) to `MM/DD/YYYY`, normalizes separate `Debit`/`Credit` columns into signed `Amount` values, and strips noisy bank reference strings so QBO Bank Rules match reliably.
2. **Duplicate Transaction Quarantine:** Isolates identical date/vendor/amount entries into `duplicate_audit_flags.csv` before import so bank feed glitches do not inflate expenses.
3. **Stripe Gross-to-Net Clearing Split:** Separates gross customer charges from Stripe processing fees (`qbo_stripe_clearing_import.csv`) so clearing accounts reconcile to `$0.00` against bank payouts without understating top-line revenue.

## Quick Start
```bash
pip install pandas
python qbo_bank_stripe_cleaner.py
```
Running the script out of the box generates sample raw exports in `sample_data/` and outputs cleaned QBO-ready CSVs in `cleaned_output/`.
