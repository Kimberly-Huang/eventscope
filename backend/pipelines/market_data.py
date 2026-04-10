"""Fetch 5-year daily OHLCV data for all companies using yfinance."""
import os
import sys
import logging
from datetime import date, timedelta

import yfinance as yf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.postgres import SessionLocal, create_tables, Company, MarketData

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

YEARS_BACK = 5


def ingest_market_data(ticker: str, company_id: int, db) -> int:
    end = date.today()
    start = end - timedelta(days=YEARS_BACK * 365)
    log.info("Fetching market data for %s (%s → %s)", ticker, start, end)

    yf_ticker = yf.Ticker(ticker)
    hist = yf_ticker.history(start=str(start), end=str(end), auto_adjust=True)

    if hist.empty:
        log.warning("No data returned for %s", ticker)
        return 0

    inserted = 0
    for row_date, row in hist.iterrows():
        d = row_date.date()
        exists = db.query(MarketData).filter(
            MarketData.company_id == company_id,
            MarketData.date == d,
        ).first()
        if exists:
            continue
        md = MarketData(
            company_id=company_id,
            date=d,
            open=float(row.get("Open", 0) or 0),
            close=float(row.get("Close", 0) or 0),
            high=float(row.get("High", 0) or 0),
            low=float(row.get("Low", 0) or 0),
            volume=float(row.get("Volume", 0) or 0),
        )
        db.add(md)
        inserted += 1

    db.commit()
    log.info("  Inserted %d rows for %s", inserted, ticker)
    return inserted


def run():
    create_tables()
    db = SessionLocal()
    total = 0
    try:
        companies = db.query(Company).all()
        if not companies:
            log.warning("No companies in DB. Run sec_ingest.py first.")
            return
        for company in companies:
            count = ingest_market_data(company.ticker, company.id, db)
            total += count
    finally:
        db.close()
    log.info("Market data ingestion complete. Total rows: %d", total)


if __name__ == "__main__":
    run()
