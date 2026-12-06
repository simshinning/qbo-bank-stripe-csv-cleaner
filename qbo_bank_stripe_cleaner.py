import pandas as pd
import re
from datetime import datetime
from pathlib import Path


def standardize_date(date_str: str) -> str:
    """Converts common US/international date formats into QBO's MM/DD/YYYY format."""
    if pd.isna(date_str):
        return ""
    clean_str = str(date_str).strip().split(" ")[0]
    formats = [
        "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y",
        "%m-%d-%Y", "%d-%m-%Y", "%Y/%m/%d", "%b %d, %Y"
    ]
    for fmt in formats:
        try:
            return datetime.strptime(clean_str, fmt).strftime("%m/%d/%Y")
        except ValueError:
            continue
    return clean_str


def clean_vendor_description(desc: str) -> str:
    """Strips bank noise, card numbers, and extra whitespace for clean QBO bank rules."""
    if pd.isna(desc):
        return "UNKNOWN TRANSACTION"
    text = str(desc).upper().strip()
    # Remove common bank prefixes and trailing card/reference numbers
    text = re.sub(r"^(ACH DEBIT|ACH CREDIT|POS PURCHASE|DEBIT CARD|CHECKCARD \d+)\s*-?\s*", "", text)
    text = re.sub(r"\b(XXXX\d{4}|CARD \d{4}|REF\s*#?\w+|ID:\s*\w+)\b", "", text)
    text = re.sub(r"\s+", " ", text).strip(" -*")
    return text


def clean_amount(val) -> float:
    """Converts currency strings like '$1,250.00' or '(45.00)' into signed floats."""
    if pd.isna(val) or str(val).strip() == "":
        return 0.0
    s = str(val).strip().replace("$", "").replace(",", "")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        return round(float(s), 2)
    except ValueError:
        return 0.0


def process_bank_csv(input_path: str, output_dir: str = "cleaned_output"):
    """
    Cleans a raw bank CSV export into QBO's 3-column import format (Date, Description, Amount)
    and isolates potential duplicate postings into a separate audit file.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(input_path)

    # Normalize column names
    df.columns = [c.strip().lower() for c in df.columns]

    # Map date and description columns flexibly
    date_col = next((c for c in df.columns if "date" in c), None)
    desc_col = next((c for c in df.columns if any(k in c for k in ["desc", "memo", "payee", "name"])), None)

    if not date_col or not desc_col:
        raise ValueError("Input CSV must contain Date and Description/Memo columns.")

    # Handle single Amount column vs. separate Debit/Credit columns
    if "amount" in df.columns:
        df["Amount"] = df["amount"].apply(clean_amount)
    elif "debit" in df.columns and "credit" in df.columns:
        df["Amount"] = df["credit"].apply(clean_amount) - df["debit"].apply(clean_amount)
    else:
        raise ValueError("Input CSV must have either 'Amount' or 'Debit'/'Credit' columns.")

    df["Date"] = df[date_col].apply(standardize_date)
    df["Description"] = df[desc_col].apply(clean_vendor_description)

    qbo_df = df[["Date", "Description", "Amount"]].copy()
    qbo_df = qbo_df[qbo_df["Amount"] != 0.0]

    # Flag exact duplicates (same Date, Description, and Amount) for controller review
    duplicates = qbo_df[qbo_df.duplicated(subset=["Date", "Description", "Amount"], keep="first")]
    clean_qbo = qbo_df.drop_duplicates(subset=["Date", "Description", "Amount"], keep="first")

    clean_path = Path(output_dir) / "qbo_bank_import_ready.csv"
    audit_path = Path(output_dir) / "duplicate_audit_flags.csv"

    clean_qbo.to_csv(clean_path, index=False)
    duplicates.to_csv(audit_path, index=False)

    print(f"[Bank Cleaner] Exported {len(clean_qbo)} clean rows -> {clean_path}")
    print(f"[Bank Cleaner] Flagged {len(duplicates)} duplicate rows -> {audit_path}")


def process_stripe_csv(input_path: str, output_dir: str = "cleaned_output"):
    """
    Reconciles Stripe gross charges, merchant processing fees, and net payouts
    into a QBO Clearing Account import file to prevent net-deposit understatement.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(input_path)
    df.columns = [c.strip().lower() for c in df.columns]

    date_col = next((c for c in df.columns if "created" in c or "date" in c), None)
    gross_col = next((c for c in df.columns if "amount" in c or "gross" in c), None)
    fee_col = next((c for c in df.columns if "fee" in c), None)
    id_col = next((c for c in df.columns if "id" in c), None)

    if not all([date_col, gross_col, fee_col]):
        raise ValueError("Stripe CSV must contain Created/Date, Amount/Gross, and Fee columns.")

    ledger_rows = []
    for idx, row in df.iterrows():
        tx_date = standardize_date(row[date_col])
        tx_id = str(row[id_col]).strip() if id_col else f"TX-{idx+1}"
        gross = clean_amount(row[gross_col])
        fee = abs(clean_amount(row[fee_col]))

        if gross != 0.0:
            ledger_rows.append({
                "Date": tx_date,
                "Description": f"STRIPE GROSS REVENUE - {tx_id}",
                "Amount": gross,
                "Suggested_QBO_Account": "Subscription / Program Revenue (ASC 606)"
            })
        if fee != 0.0:
            ledger_rows.append({
                "Date": tx_date,
                "Description": f"STRIPE MERCHANT PROCESSING FEE - {tx_id}",
                "Amount": -fee,
                "Suggested_QBO_Account": "Merchant Processing Fees (COGS/OpEx)"
            })

    stripe_qbo = pd.DataFrame(ledger_rows)
    out_path = Path(output_dir) / "qbo_stripe_clearing_import.csv"
    stripe_qbo.to_csv(out_path, index=False)

    net_total = round(stripe_qbo["Amount"].sum(), 2)
    print(f"[Stripe Cleaner] Exported {len(stripe_qbo)} gross/fee lines -> {out_path}")
    print(f"[Stripe Cleaner] Net Clearing Tie-Out Total: ${net_total:,.2f}")


if __name__ == "__main__":
    # Example sample generation so anyone cloning the repo can run it immediately
    sample_dir = Path("sample_data")
    sample_dir.mkdir(exist_ok=True)

    sample_bank = sample_dir / "raw_bank_export.csv"
    sample_bank.write_text(
        "Transaction Date,Memo,Debit,Credit\n"
        "2026-11-01,ACH DEBIT - RIPPLING PAYROLL 992104 XXXX4412,14500.00,\n"
        "2026-11-01,ACH DEBIT - RIPPLING PAYROLL 992104 XXXX4412,14500.00,\n"
        "11/03/2026,POS PURCHASE - AMAZON WEB SERVICES REF#88219,412.80,\n"
        "11/05/2026,STRIPE TRANSFER PAYOUT ID: po_1Q9x82,,28950.50\n"
    )

    sample_stripe = sample_dir / "raw_stripe_export.csv"
    sample_stripe.write_text(
        "id,Created (UTC),Amount,Fee\n"
        "ch_3Q9a01,2026-11-04 14:22:00,15000.00,435.30\n"
        "ch_3Q9a02,2026-11-04 18:10:00,14500.00,414.20\n"
    )

    process_bank_csv(str(sample_bank))
    process_stripe_csv(str(sample_stripe))
