"""
Build a local PostgreSQL database for GempaBot from the CSV files in Data/.

Steps:
  1. Create the database (if it does not exist yet)
  2. Create the tables from setup_db.sql and auth_setup.sql
  3. Load earthquakes from:
       - Data/data_gempa_processed.csv      (ID 1 .. 157332)
       - Data/add_2025-2026_transformed.csv (IDs continue after the last processed ID)
     Same rules as Data/_full_upload.py.

Usage (from the backend folder, with the venv active):
  1. Add to backend/.env:
       LOCAL_DATABASE_URL=postgresql://postgres:<password>@localhost:5432/pa_gempa
  2. python setup_local_db.py

Re-running is safe: the earthquakes table is emptied and reloaded each time.
Users, sessions and messages are left untouched.
"""
import io
import os
import sys
import time
import urllib.parse

import pandas as pd
import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "Data")

load_dotenv(os.path.join(HERE, ".env"))
DB_URL = os.getenv("LOCAL_DATABASE_URL")
if not DB_URL:
    sys.exit("[ERROR] LOCAL_DATABASE_URL is not set in backend/.env")

url = urllib.parse.urlparse(DB_URL)
DB_NAME = url.path.lstrip("/") or "pa_gempa"
CONN_ARGS = dict(
    user=url.username,
    password=urllib.parse.unquote(url.password or ""),
    host=url.hostname or "localhost",
    port=url.port or 5432,
)

COLUMNS = ["id", "place", "date", "month", "month_name", "year",
           "latitude", "longitude", "magnitude", "depth", "depth_category", "time"]


def create_database():
    conn = psycopg2.connect(dbname="postgres", **CONN_ARGS)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
        if cur.fetchone():
            print(f"[1] Database '{DB_NAME}' already exists")
        else:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DB_NAME)))
            print(f"[1] Database '{DB_NAME}' created")
    conn.close()


def create_tables(cur):
    for f in ("setup_db.sql", "auth_setup.sql"):
        with open(os.path.join(HERE, f), encoding="utf-8") as fh:
            cur.execute(fh.read())
    print("[2] Tables ready: earthquakes, sessions, messages, users")


def ensure_date_time_types(cur):
    """Older databases created date/time as TEXT. The table is empty at this point
    (just truncated), so converting the column types loses nothing."""
    cur.execute("ALTER TABLE earthquakes ALTER COLUMN date TYPE DATE USING NULL::date")
    cur.execute("ALTER TABLE earthquakes ALTER COLUMN time TYPE TIME USING NULL::time")


def load_csv(name):
    df = pd.read_csv(os.path.join(DATA_DIR, name), dtype={"date": str, "time": str})
    if "province" in df.columns and "place" not in df.columns:
        df = df.rename(columns={"province": "place"})
    return df


def normalize_processed(df):
    """data_gempa_processed.csv: `time` is a full timestamp ("2024-01-01 13:46:45.922").
    For 1900-2018 the source has no time of day and uses "YYYY-MM-DD 00:00:00.000" as a
    placeholder -> store the time as NULL (unknown) instead of a fake midnight.
    The `date` column (M/D/YYYY) always equals the timestamp's date, so take the date from it."""
    ts = pd.to_datetime(df["time"], format="mixed")
    placeholder = df["time"].str.match(r"^\d{4}-\d{2}-\d{2} 00:00:00(\.0+)?$")
    df["date"] = ts.dt.strftime("%Y-%m-%d")
    df["time"] = ts.dt.strftime("%H:%M:%S").where(~placeholder, None)
    return df


def normalize_add(df):
    """add_2025-2026_transformed.csv: date is D/M/YYYY, time is HH:MM:SS (UTC, from USGS)."""
    df["date"] = pd.to_datetime(df["date"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d")
    return df


def copy_rows(cur, df):
    df = df[COLUMNS].copy()
    df["id"] = df["id"].astype(int).astype(str)
    for c in ("month", "year"):
        df[c] = df[c].astype("Int64")
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False)
    buf.seek(0)
    cur.copy_expert(
        f"COPY earthquakes ({', '.join(COLUMNS)}) FROM STDIN WITH (FORMAT csv)", buf
    )
    return len(df)


def main():
    t0 = time.time()
    create_database()

    conn = psycopg2.connect(dbname=DB_NAME, **CONN_ARGS)
    try:
        with conn.cursor() as cur:
            create_tables(cur)

            cur.execute("TRUNCATE TABLE earthquakes")
            ensure_date_time_types(cur)
            df1 = normalize_processed(load_csv("data_gempa_processed.csv"))
            n1 = copy_rows(cur, df1)
            print(f"[3] data_gempa_processed.csv      : {n1:,} rows")

            df2 = normalize_add(load_csv("add_2025-2026_transformed.csv")).reset_index(drop=True)
            last_id = int(df1["id"].astype(int).max())
            df2["id"] = range(last_id + 1, last_id + 1 + len(df2))
            n2 = copy_rows(cur, df2)
            print(f"    add_2025-2026_transformed.csv : {n2:,} rows (ID {last_id + 1}-{last_id + n2})")

            cur.execute("ANALYZE earthquakes")
        conn.commit()

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*), MIN(id::int), MAX(id::int), MIN(year), MAX(year) FROM earthquakes")
            total, mn, mx, y0, y1 = cur.fetchone()
            print(f"\n[OK] earthquakes: {total:,} rows | ID {mn}-{mx} | years {y0}-{y1}")
            for t in ("users", "sessions", "messages"):
                cur.execute(f"SELECT COUNT(*) FROM {t}")
                print(f"     {t}: {cur.fetchone()[0]:,} rows")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    print(f"\nDone in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
