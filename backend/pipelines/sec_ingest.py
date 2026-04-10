"""
SEC EDGAR ingestion pipeline.
Downloads 10-K, 10-Q, 8-K filings for given tickers via the EDGAR full-text search
and company submissions APIs. Stores raw text in MongoDB and metadata in PostgreSQL.
"""
import os
import sys
import time
import logging
import requests
from datetime import datetime
from typing import Optional

# Allow running standalone: add backend/ to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.postgres import SessionLocal, create_tables, Company, Filing
from db.mongo import store_raw_filing

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

EDGAR_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
EDGAR_FILING_URL = "https://www.sec.gov/Archives/edgar/{path}"
EDGAR_HEADERS = {
    "User-Agent": "EventScope research@eventscope.io",
    "Accept-Encoding": "gzip, deflate",
}

# Target companies
SEED_COMPANIES = [
    {"ticker": "AAPL", "name": "Apple Inc.", "sector": "Technology"},
    {"ticker": "MSFT", "name": "Microsoft Corporation", "sector": "Technology"},
    {"ticker": "TSLA", "name": "Tesla, Inc.", "sector": "Consumer Cyclical"},
    {"ticker": "NVDA", "name": "NVIDIA Corporation", "sector": "Technology"},
    {"ticker": "AMZN", "name": "Amazon.com, Inc.", "sector": "Consumer Cyclical"},
]

FORM_TYPES = {"10-K", "10-Q", "8-K"}
MAX_FILINGS_PER_TYPE = 10  # cap per form type for seeding


def _get(url: str, retries: int = 3) -> Optional[requests.Response]:
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=EDGAR_HEADERS, timeout=30)
            if r.status_code == 200:
                return r
            log.warning("HTTP %s for %s", r.status_code, url)
        except requests.RequestException as e:
            log.warning("Request error (attempt %d): %s", attempt + 1, e)
        time.sleep(1.5 * (attempt + 1))
    return None


def lookup_cik(ticker: str) -> Optional[str]:
    """Resolve ticker → CIK via EDGAR company search."""
    url = f"https://efts.sec.gov/LATEST/search-index?q=%22{ticker}%22&dateRange=custom&startdt=2020-01-01&forms=10-K"
    # Use the tickers.json mapping instead — faster and more reliable
    r = _get("https://www.sec.gov/files/company_tickers.json")
    if r is None:
        return None
    data = r.json()
    ticker_upper = ticker.upper()
    for entry in data.values():
        if entry.get("ticker", "").upper() == ticker_upper:
            cik = str(entry["cik_str"]).zfill(10)
            log.info("Resolved %s → CIK %s", ticker, cik)
            return cik
    log.warning("Could not resolve CIK for %s", ticker)
    return None


def fetch_submissions(cik: str) -> Optional[dict]:
    """Fetch submission history JSON for a CIK."""
    url = EDGAR_SUBMISSIONS_URL.format(cik=cik)
    r = _get(url)
    return r.json() if r else None


def fetch_filing_text(accession_raw: str, cik: str) -> Optional[str]:
    """
    Attempt to download the primary document text for a filing.
    Falls back to the filing index page text if the document is too large.
    """
    accession = accession_raw.replace("-", "")
    acc_dashed = f"{accession_raw}"
    cik_plain = cik.lstrip("0")
    index_url = (
        f"https://www.sec.gov/Archives/edgar/full-index/"
        f"data/{cik_plain}/{acc_dashed}-index.htm"
    )
    # Use the filing index JSON to find the primary document
    index_json_url = (
        f"https://data.sec.gov/submissions/"
        f"CIK{cik}.json"  # already have this, use accession directly
    )
    doc_url = (
        f"https://www.sec.gov/Archives/edgar/full-index/data/"
        f"{cik_plain}/{accession}/{accession}-index.htm"
    )
    r = _get(doc_url)
    if r and r.text:
        text = r.text[:50_000]  # cap at 50 KB per filing for seeding
        return text

    # Fallback: return the accession number as a stub so we still record the filing
    return f"[stub: {accession_raw}]"


def upsert_company(db, ticker: str, name: str, cik: str, sector: str) -> Company:
    company = db.query(Company).filter(Company.ticker == ticker).first()
    if company:
        if cik and not company.cik:
            company.cik = cik
        db.commit()
        return company
    company = Company(ticker=ticker, name=name, cik=cik, sector=sector)
    db.add(company)
    db.commit()
    db.refresh(company)
    log.info("Inserted company: %s (id=%d)", ticker, company.id)
    return company


def ingest_ticker(ticker: str, name: str, sector: str, db) -> int:
    """Ingest filings for a single ticker. Returns count of filings inserted."""
    log.info("=== Ingesting %s ===", ticker)

    cik = lookup_cik(ticker)
    if not cik:
        log.error("Skipping %s — CIK not found", ticker)
        return 0

    company = upsert_company(db, ticker, name, cik, sector)

    submissions = fetch_submissions(cik)
    if not submissions:
        log.error("No submissions for %s", ticker)
        return 0

    filings_data = submissions.get("filings", {}).get("recent", {})
    forms = filings_data.get("form", [])
    accessions = filings_data.get("accessionNumber", [])
    dates = filings_data.get("filingDate", [])
    periods = filings_data.get("reportDate", [])

    counts_by_type: dict[str, int] = {}
    inserted = 0

    for form, accession, filed, period in zip(forms, accessions, dates, periods):
        if form not in FORM_TYPES:
            continue
        counts_by_type[form] = counts_by_type.get(form, 0) + 1
        if counts_by_type[form] > MAX_FILINGS_PER_TYPE:
            continue

        # Skip if already ingested
        existing = db.query(Filing).filter(Filing.accession_number == accession).first()
        if existing:
            log.debug("Already have %s", accession)
            continue

        log.info("  Fetching %s %s (%s)", form, accession, filed)
        text = fetch_filing_text(accession, cik)
        time.sleep(0.3)  # EDGAR rate limit courtesy

        mongo_id = None
        if text:
            try:
                mongo_id = store_raw_filing(
                    ticker=ticker,
                    form_type=form,
                    accession=accession,
                    text=text,
                    metadata={"filed": filed, "period": period, "cik": cik},
                )
            except Exception as e:
                log.warning("MongoDB store failed: %s", e)

        filed_dt = datetime.strptime(filed, "%Y-%m-%d") if filed else None
        filing = Filing(
            company_id=company.id,
            form_type=form,
            filed_at=filed_dt,
            period=period or None,
            accession_number=accession,
            raw_mongo_id=mongo_id,
        )
        db.add(filing)
        inserted += 1

    db.commit()
    log.info("  Inserted %d filings for %s", inserted, ticker)
    return inserted


def run(tickers: Optional[list[dict]] = None):
    create_tables()
    db = SessionLocal()
    targets = tickers or SEED_COMPANIES
    total = 0
    try:
        for company in targets:
            count = ingest_ticker(
                ticker=company["ticker"],
                name=company["name"],
                sector=company.get("sector", ""),
                db=db,
            )
            total += count
            time.sleep(0.5)
    finally:
        db.close()
    log.info("Ingestion complete. Total filings inserted: %d", total)
    return total


if __name__ == "__main__":
    run()
