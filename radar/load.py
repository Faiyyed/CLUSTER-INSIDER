import os

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
engine = create_engine(os.environ["DB_URL"])

# Columns we write into the transactions table (id and value are filled in by Postgres)
TX_COLUMNS = [
    "accession_no", "issuer_cik", "ticker", "company_name",
    "insider_cik", "insider_name", "is_officer", "is_director", "officer_title",
    "trans_date", "trans_code", "shares", "price", "shares_after", "is_10b5_1",
]


def clean_transactions(rows):
    """Parsed rows -> a clean DataFrame of open-market buys, ready for the database."""
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=TX_COLUMNS)

    # 1. Fix types: text -> numbers and dates (anything unreadable becomes empty)
    for col in ["shares", "price", "shares_after"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["trans_date"] = pd.to_datetime(df["trans_date"], errors="coerce").dt.date

    # 2. Keep only open-market purchases with real numbers
    df = df[df["trans_code"] == "P"]
    df = df.dropna(subset=["issuer_cik", "insider_cik", "trans_date", "shares", "price"])
    df = df[(df["shares"] > 0) & (df["price"] > 0)]

    # 3. Drop exact duplicates (same rule as the UNIQUE key in schema.sql)
    df = df.drop_duplicates(subset=["accession_no", "insider_cik", "trans_date", "shares", "price"])

    # 4. Empty values must be None (SQL NULL), not pandas NaN
    df = df[TX_COLUMNS].astype(object)
    return df.where(df.notna(), None)


def seen_accessions():
    """Accession numbers of every filing already in the database."""
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(text("SELECT accession_no FROM filings"))}


def count_buys():
    with engine.connect() as conn:
        return conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()


def save(filings, rows):
    """Save filings + their buys in one transaction. Duplicates are skipped by the database."""
    buys = clean_transactions(rows)
    with engine.begin() as conn:  # all-or-nothing: if anything fails, nothing is saved
        if filings:
            conn.execute(text("""
                INSERT INTO filings (accession_no, issuer_cik, filed_at, xml_url)
                VALUES (:accession_no, :issuer_cik, :filed_at, :xml_url)
                ON CONFLICT (accession_no) DO NOTHING
            """), filings)
        if not buys.empty:
            columns = ", ".join(TX_COLUMNS)
            values = ", ".join(f":{c}" for c in TX_COLUMNS)
            conn.execute(text(f"""
                INSERT INTO transactions ({columns}) VALUES ({values})
                ON CONFLICT DO NOTHING
            """), buys.to_dict("records"))
    return len(buys)

