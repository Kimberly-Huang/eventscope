"""
Demo: run market_data pipeline against the local SQLite DB.
Run: python3 demo_market.py
"""
import os
import sys

# Patch to SQLite before any db import
os.environ["POSTGRES_URL"] = "sqlite:///demo_eventscope.db"

from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
import db.postgres as pg_mod

_engine = create_engine("sqlite:///demo_eventscope.db", echo=False)
pg_mod.engine = _engine
pg_mod.SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)

from db.postgres import Base, Company, MarketData
Base.metadata.create_all(bind=_engine)

# Now import the pipeline (it reads pg_mod.SessionLocal at call time)
from pipelines.market_data import ingest_market_data

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

def main():
    Session = pg_mod.SessionLocal
    db = Session()

    companies = db.query(Company).order_by(Company.ticker).all()
    if not companies:
        print("No companies found. Run demo_ingest.py first.")
        return

    results = {}
    for c in companies:
        count = ingest_market_data(c.ticker, c.id, db)
        results[c.ticker] = count

    # ── Row counts per ticker ─────────────────────────────────────────
    print("\n" + "=" * 60)
    print("MARKET DATA — ROW COUNTS PER TICKER (market_data table)")
    print("=" * 60)
    print(f"{'Ticker':<8} {'Rows':>8}  {'Date Range'}")
    print("-" * 60)

    total = 0
    for c in companies:
        cnt = db.query(func.count(MarketData.id)).filter(MarketData.company_id == c.id).scalar()
        first = db.query(func.min(MarketData.date)).filter(MarketData.company_id == c.id).scalar()
        last  = db.query(func.max(MarketData.date)).filter(MarketData.company_id == c.id).scalar()
        print(f"{c.ticker:<8} {cnt:>8}  {first} → {last}")
        total += cnt

    print("-" * 60)
    print(f"{'TOTAL':<8} {total:>8}")

    # ── Sample rows for AAPL ─────────────────────────────────────────
    aapl = db.query(Company).filter(Company.ticker == "AAPL").first()
    if aapl:
        print("\n" + "=" * 60)
        print("SAMPLE — AAPL last 5 trading days")
        print("=" * 60)
        print(f"{'Date':<12} {'Open':>9} {'High':>9} {'Low':>9} {'Close':>9} {'Volume':>14}")
        print("-" * 60)
        rows = (
            db.query(MarketData)
            .filter(MarketData.company_id == aapl.id)
            .order_by(MarketData.date.desc())
            .limit(5)
            .all()
        )
        for r in rows:
            print(f"{str(r.date):<12} {r.open:>9.2f} {r.high:>9.2f} {r.low:>9.2f} {r.close:>9.2f} {int(r.volume):>14,}")

    db.close()


if __name__ == "__main__":
    main()
