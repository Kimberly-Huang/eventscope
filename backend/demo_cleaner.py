"""
Demo: run AI event extraction on the first 20 8-K filings using Claude API.
Targets the local SQLite demo DB. Fetches real filing text from EDGAR.

Usage:
    export ANTHROPIC_API_KEY=sk-ant-...
    python3 demo_cleaner.py
"""
import os
import sys
import json
import re
import time
import logging
import requests
from datetime import datetime

# Load .env before anything else
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# Patch to SQLite
os.environ.setdefault("POSTGRES_URL", "sqlite:///demo_eventscope.db")
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
import db.postgres as pg_mod

_engine = create_engine("sqlite:///demo_eventscope.db", echo=False)
pg_mod.engine = _engine
pg_mod.SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)
from db.postgres import Base, Company, Filing, Event
Base.metadata.create_all(bind=_engine)

from services.claude_service import ClaudeService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

EDGAR_HEADERS = {"User-Agent": "EventScope demo@eventscope.io"}
SEVERITY_VALUES = {"low", "medium", "high", "critical"}


def fetch_edgar_text(accession: str, cik: str) -> str:
    """Fetch the EDGAR filing index page text for this accession number."""
    if not accession or not cik:
        return ""
    cik_plain = str(int(cik))
    index_url = (
        f"https://www.sec.gov/Archives/edgar/full-index/data/"
        f"{cik_plain}/{accession}/{accession.replace('-','')}-index.htm"
    )
    try:
        r = requests.get(index_url, headers=EDGAR_HEADERS, timeout=15)
        if r.status_code == 200 and r.text:
            return r.text[:8000]
    except Exception as e:
        log.debug("EDGAR fetch failed: %s", e)
    return ""


def build_context(filing: Filing, company: Company) -> str:
    """Build the best available text context for a filing."""
    text = fetch_edgar_text(filing.accession_number, company.cik)
    if text:
        return text
    return (
        f"{company.ticker} ({company.name}) SEC {filing.form_type} filing. "
        f"Filed: {filing.filed_at}. Reporting period: {filing.period}."
    )


def extract_events(filing: Filing, company: Company, claude: ClaudeService, db) -> list[dict]:
    context = build_context(filing, company)
    time.sleep(0.3)  # EDGAR rate-limit

    prompt = f"""You are a financial analyst reading an SEC {filing.form_type} filing.
Identify every significant financial event disclosed in the text below.

Return a JSON array. Each element must have exactly these fields:
  "event_type"  – concise snake_case label, e.g. "earnings_beat", "cfo_resignation",
                  "acquisition_announced", "restatement", "guidance_raised",
                  "dividend_initiated", "share_buyback", "regulatory_action",
                  "debt_issuance", "product_launch", "lawsuit_filed", "revenue_miss"
  "description" – one clear sentence describing the event
  "severity"    – one of: "low", "medium", "high", "critical"
  "signal_date" – ISO date YYYY-MM-DD if stated in the text, else null

Return [] if there are no significant events. Return ONLY the JSON array, no commentary.

Company: {company.ticker} — {company.name}
Form: {filing.form_type}  |  Filed: {filing.filed_at}  |  Period: {filing.period}

Filing excerpt:
{context}"""

    response = claude.complete(prompt, max_tokens=1000)
    log.debug("Claude response for filing %d: %s", filing.id, response[:200])

    match = re.search(r'\[.*\]', response, re.DOTALL)
    if not match:
        return []
    try:
        return json.loads(match.group())
    except json.JSONDecodeError as e:
        log.warning("JSON parse error filing %d: %s", filing.id, e)
        return []


def run(limit: int = 20):
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key or api_key.startswith("sk-ant-..."):
        print("\nERROR: ANTHROPIC_API_KEY not set.")
        print("Add your real key to eventscope/.env:")
        print("  ANTHROPIC_API_KEY=sk-ant-api03-...")
        sys.exit(1)

    db = pg_mod.SessionLocal()
    claude = ClaudeService()
    total_events = 0
    sample_events = []

    # Target: 8-K filings not yet processed
    filings = (
        db.query(Filing)
        .outerjoin(Event, Filing.id == Event.filing_id)
        .filter(Filing.form_type == "8-K", Event.id == None)
        .limit(limit)
        .all()
    )
    log.info("Processing %d 8-K filings", len(filings))

    for filing in filings:
        company = db.query(Company).filter(Company.id == filing.company_id).first()
        events_data = extract_events(filing, company, claude, db)

        # Write summary too
        if events_data or True:  # always summarize
            context = build_context(filing, company)
            summary_prompt = (
                f"Summarize this SEC {filing.form_type} filing for {company.ticker} "
                f"in 3 bullet points starting with •. Be factual and concise.\n\n{context[:4000]}"
            )
            summary = claude.complete(summary_prompt, max_tokens=250)
            if summary:
                filing.summary = summary
                db.add(filing)

        for ev in events_data:
            severity = ev.get("severity", "medium")
            if severity not in SEVERITY_VALUES:
                severity = "medium"
            signal_date = None
            ds = ev.get("signal_date")
            if ds:
                try:
                    signal_date = datetime.strptime(ds, "%Y-%m-%d").date()
                except ValueError:
                    pass

            event = Event(
                company_id=filing.company_id,
                filing_id=filing.id,
                event_type=ev.get("event_type", "unknown"),
                signal_date=signal_date,
                description=ev.get("description", ""),
                severity=severity,
            )
            db.add(event)
            total_events += 1

            if len(sample_events) < 5:
                sample_events.append({
                    "ticker": company.ticker,
                    "form": filing.form_type,
                    "filed": str(filing.filed_at.date()) if filing.filed_at else "—",
                    **ev,
                    "severity": severity,
                })

        db.commit()
        log.info("  Filing %d (%s/%s): %d events", filing.id, company.ticker, filing.form_type, len(events_data))

    # ── Output ─────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print(f"EVENT EXTRACTION COMPLETE — {total_events} events from {len(filings)} 8-K filings")
    print("=" * 70)

    print("\n── SAMPLE EVENTS (up to 5) ───────────────────────────────────────────")
    for i, ev in enumerate(sample_events, 1):
        print(f"\n[{i}] {ev['ticker']} | {ev['form']} filed {ev['filed']}")
        print(f"    type     : {ev.get('event_type')}")
        print(f"    signal   : {ev.get('signal_date') or 'n/a'}")
        print(f"    severity : {ev.get('severity')}")
        print(f"    desc     : {ev.get('description')}")

    print("\n── EVENT TYPE BREAKDOWN ──────────────────────────────────────────────")
    from sqlalchemy import distinct
    breakdown = (
        db.query(Event.event_type, func.count(Event.id))
        .group_by(Event.event_type)
        .order_by(func.count(Event.id).desc())
        .all()
    )
    for etype, cnt in breakdown:
        print(f"  {etype:<35} {cnt:>4}")

    db.close()
    return total_events


if __name__ == "__main__":
    run(limit=20)
