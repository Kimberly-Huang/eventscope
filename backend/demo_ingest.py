"""
Standalone demo: runs SEC ingest for 5 seed companies using SQLite.
No Docker / Postgres required. Shows data in postgres-equivalent format.
Run: python3 demo_ingest.py
"""
import os
import sys
import time
import logging
import requests
from datetime import datetime

# Use SQLite for local demo
os.environ["POSTGRES_URL"] = "sqlite:///demo_eventscope.db"
os.environ["MONGO_URL"] = ""  # skip mongo for demo

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Patch the postgres module to use SQLite
import db.postgres as pg_mod

engine = create_engine("sqlite:///demo_eventscope.db", echo=False)
pg_mod.engine = engine
pg_mod.SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

# SQLite doesn't support Enum natively — patch the model
from sqlalchemy import String
from db.postgres import Base, Company, Filing, Event, MarketData, EntityLink

Base.metadata.create_all(bind=engine)
print("SQLite tables created.\n")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

EDGAR_HEADERS = {"User-Agent": "EventScope demo@eventscope.io"}

SEED = [
    {"ticker": "AAPL", "name": "Apple Inc.", "sector": "Technology"},
    {"ticker": "MSFT", "name": "Microsoft Corporation", "sector": "Technology"},
    {"ticker": "TSLA", "name": "Tesla, Inc.", "sector": "Consumer Cyclical"},
    {"ticker": "NVDA", "name": "NVIDIA Corporation", "sector": "Technology"},
    {"ticker": "AMZN", "name": "Amazon.com, Inc.", "sector": "Consumer Cyclical"},
]

FORM_TYPES = {"10-K", "10-Q", "8-K"}
MAX_PER_TYPE = 10


def get(url, retries=3):
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=EDGAR_HEADERS, timeout=30)
            if r.status_code == 200:
                return r
            log.warning("HTTP %s for %s", r.status_code, url)
        except Exception as e:
            log.warning("Request error: %s", e)
        time.sleep(1.5 * (attempt + 1))
    return None


def lookup_cik(ticker):
    r = get("https://www.sec.gov/files/company_tickers.json")
    if not r:
        return None
    for entry in r.json().values():
        if entry.get("ticker", "").upper() == ticker.upper():
            return str(entry["cik_str"]).zfill(10)
    return None


def main():
    Session = pg_mod.SessionLocal
    db = Session()
    total_filings = 0

    for co in SEED:
        ticker = co["ticker"]
        log.info("=== %s ===", ticker)

        cik = lookup_cik(ticker)
        if not cik:
            log.warning("CIK not found for %s", ticker)
            continue

        # Upsert company
        company = db.query(Company).filter(Company.ticker == ticker).first()
        if not company:
            company = Company(ticker=ticker, name=co["name"], cik=cik, sector=co["sector"])
            db.add(company)
            db.commit()
            db.refresh(company)
            log.info("  Inserted company id=%d cik=%s", company.id, cik)

        # Fetch filings
        r = get(f"https://data.sec.gov/submissions/CIK{cik}.json")
        if not r:
            continue
        data = r.json().get("filings", {}).get("recent", {})
        forms = data.get("form", [])
        accessions = data.get("accessionNumber", [])
        dates = data.get("filingDate", [])
        periods = data.get("reportDate", [])

        counts = {}
        inserted = 0
        for form, acc, filed, period in zip(forms, accessions, dates, periods):
            if form not in FORM_TYPES:
                continue
            counts[form] = counts.get(form, 0) + 1
            if counts[form] > MAX_PER_TYPE:
                continue
            exists = db.query(Filing).filter(Filing.accession_number == acc).first()
            if exists:
                continue
            filed_dt = datetime.strptime(filed, "%Y-%m-%d") if filed else None
            filing = Filing(
                company_id=company.id,
                form_type=form,
                filed_at=filed_dt,
                period=period or None,
                accession_number=acc,
            )
            db.add(filing)
            inserted += 1
        db.commit()
        log.info("  Inserted %d filings", inserted)
        total_filings += inserted
        time.sleep(0.4)

    db.close()

    # ── Print summary ─────────────────────────────────────────────────
    db = Session()
    print("\n" + "=" * 70)
    print("POSTGRES-EQUIVALENT DATA (companies table)")
    print("=" * 70)
    print(f"{'ID':<5} {'Ticker':<8} {'CIK':<12} {'Sector':<22} Name")
    print("-" * 70)
    for c in db.query(Company).order_by(Company.ticker).all():
        print(f"{c.id:<5} {c.ticker:<8} {c.cik or '':<12} {(c.sector or ''):<22} {c.name}")

    print("\n" + "=" * 70)
    print("FILINGS TABLE (sample — 5 per company)")
    print("=" * 70)
    print(f"{'ID':<6} {'Co':<5} {'Form':<8} {'Filed':<12} {'Period':<10} Accession")
    print("-" * 70)
    for c in db.query(Company).order_by(Company.ticker).all():
        filings = db.query(Filing).filter(Filing.company_id == c.id).limit(5).all()
        for f in filings:
            filed_str = f.filed_at.strftime("%Y-%m-%d") if f.filed_at else "—"
            print(f"{f.id:<6} {c.ticker:<5} {f.form_type:<8} {filed_str:<12} {(f.period or '—'):<10} {f.accession_number}")

    print("\n" + "=" * 70)
    print("FILING COUNTS BY COMPANY & FORM TYPE")
    print("=" * 70)
    from sqlalchemy import func
    rows = (
        db.query(Company.ticker, Filing.form_type, func.count(Filing.id).label("cnt"))
        .join(Filing, Filing.company_id == Company.id)
        .group_by(Company.ticker, Filing.form_type)
        .order_by(Company.ticker, Filing.form_type)
        .all()
    )
    print(f"{'Ticker':<8} {'Form':<8} Count")
    print("-" * 25)
    for r in rows:
        print(f"{r.ticker:<8} {r.form_type:<8} {r.cnt}")

    total = db.query(func.count(Filing.id)).scalar()
    companies = db.query(func.count(Company.id)).scalar()
    print(f"\nTotal companies: {companies}")
    print(f"Total filings  : {total}")
    db.close()


if __name__ == "__main__":
    main()
