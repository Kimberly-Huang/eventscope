"""
Rule-based event extraction from SEC filing text.
Keyword patterns classify signals; no external AI API required.
Stores results in the events table.
"""
import os
import sys
import re
import time
import logging
import requests
from datetime import datetime, date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.postgres import SessionLocal, Filing, Event, Company, create_tables

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

EDGAR_HEADERS = {"User-Agent": "EventScope research@eventscope.io"}

# ── Rule definitions ────────────────────────────────────────────────────────
# Each rule: (event_type, severity, [trigger phrases], optional_exclude_phrases)
RULES = [
    ("restatement",          "critical",
     ["restat", "restate", "restated", "restatement", "material weakness",
      "internal control deficiency", "accounting error", "prior period adjustment"],
     []),
    ("regulatory_action",    "critical",
     ["sec investigation", "sec inquiry", "doj investigation", "subpoena",
      "grand jury", "securities fraud", "class action", "formal order of investigation"],
     []),
    ("ceo_change",           "high",
     ["chief executive officer", "ceo"],
     # only fire when combined with transition words
     ["resign", "step", "appoint", "named", "depart", "succeed", "transition", "retire"]),
    ("cfo_change",           "high",
     ["chief financial officer", "cfo"],
     ["resign", "step", "appoint", "named", "depart", "succeed", "transition", "retire"]),
    ("executive_change",     "medium",
     ["chief operating officer", "coo", "chief technology officer", "cto",
      "chief revenue officer", "cro", "chief legal officer", "general counsel",
      "president", "executive vice president", "evp", "svp"],
     ["resign", "step", "appoint", "named", "depart", "succeed", "transition", "retire"]),
    ("acquisition_announced","high",
     ["acquisition", "acquire", "acquired", "merger", "definitive agreement",
      "agreement to acquire", "agreement to purchase", "tender offer",
      "to be acquired", "business combination"],
     []),
    ("restructuring",        "high",
     ["restructur", "workforce reduction", "reduction in force", "rif", "layoff",
      "lay off", "headcount reduction", "impairment charge", "goodwill impairment",
      "write-down", "write-off", "plant closure", "facility closure"],
     []),
    ("guidance_raised",      "medium",
     ["raises guidance", "raised guidance", "raising guidance",
      "increased its outlook", "raised its outlook", "above prior guidance",
      "above our previous guidance", "raised full-year"],
     []),
    ("guidance_lowered",     "high",
     ["lowers guidance", "lowered guidance", "lowering guidance",
      "reduced its outlook", "lowered its outlook", "below prior guidance",
      "below our previous guidance", "lowered full-year", "withdrew guidance",
      "withdraws guidance", "suspending guidance"],
     []),
    ("revenue_beat",         "medium",
     ["exceeded", "surpassed", "record revenue", "record quarter",
      "above expectations", "beat estimates", "beat consensus",
      "revenue increased", "revenue grew", "revenue growth"],
     []),
    ("revenue_miss",         "high",
     ["missed", "fell short", "below expectations", "below consensus",
      "revenue declined", "revenue decreased", "revenue fell", "shortfall"],
     []),
    ("dividend_change",      "low",
     ["dividend", "quarterly dividend", "special dividend", "cash dividend",
      "dividend increase", "dividend reduction", "dividend suspension"],
     []),
    ("share_buyback",        "low",
     ["repurchase program", "share repurchase", "stock repurchase", "buyback",
      "buy back", "authorized to repurchase"],
     []),
    ("debt_issuance",        "medium",
     ["senior notes", "convertible notes", "credit facility", "term loan",
      "revolving credit", "bond offering", "debt offering", "issued notes",
      "aggregate principal"],
     []),
    ("product_launch",       "low",
     ["new product", "product launch", "launched", "introducing",
      "commercially available", "general availability", "new model", "new chip",
      "new platform", "unveiled"],
     []),
    ("lawsuit_filed",        "medium",
     ["filed suit", "lawsuit", "litigation", "complaint filed", "class action suit",
      "alleged", "alleges", "plaintiff"],
     []),
    ("partnership_announced","low",
     ["partnership", "strategic alliance", "collaboration agreement",
      "joint venture", "memorandum of understanding", "mou"],
     []),
    ("earnings_release",     "low",
     ["results of operations", "fourth quarter", "third quarter",
      "second quarter", "first quarter", "full year results",
      "net income", "earnings per share", "eps"],
     []),
]


def _window_match(text_lower: str, trigger: str, window: int = 150) -> tuple[bool, int]:
    """Return (found, position) of trigger phrase in text."""
    idx = text_lower.find(trigger)
    if idx == -1:
        return False, -1
    return True, idx


def classify_text(text: str) -> list[dict]:
    """
    Apply all rules to the text. Returns a list of event dicts with
    event_type, severity, description, signal_date.
    Each rule fires at most once per filing.
    """
    text_lower = text.lower()
    fired: set[str] = set()
    events = []

    for rule in RULES:
        event_type, severity, triggers, context_words = rule

        if event_type in fired:
            continue

        for trigger in triggers:
            found, idx = _window_match(text_lower, trigger)
            if not found:
                continue

            # If context_words are required, at least one must appear near the trigger
            if context_words:
                snippet = text_lower[max(0, idx - 200): idx + 200]
                if not any(cw in snippet for cw in context_words):
                    continue

            # Extract a readable snippet for the description
            start = max(0, idx - 80)
            end   = min(len(text), idx + 120)
            raw_snip = text[start:end].replace("\n", " ").strip()
            # Clean up extra whitespace
            raw_snip = re.sub(r'\s+', ' ', raw_snip)
            # Truncate at sentence boundary if possible
            snip = raw_snip[:200]
            if '.' in snip:
                snip = snip[:snip.rfind('.') + 1]

            events.append({
                "event_type":  event_type,
                "severity":    severity,
                "description": snip or trigger,
                "signal_date": None,  # populated from filing metadata
            })
            fired.add(event_type)
            break  # first trigger match wins

    return events


def _fetch_edgar_text(accession: str, cik: str) -> str:
    """Download the EDGAR filing index page (best available proxy for full text)."""
    if not accession or not cik:
        return ""
    cik_plain = str(int(cik))
    index_url = (
        f"https://www.sec.gov/Archives/edgar/full-index/data/"
        f"{cik_plain}/{accession}/{accession.replace('-','')}-index.htm"
    )
    try:
        r = requests.get(index_url, headers=EDGAR_HEADERS, timeout=15)
        if r.status_code == 200:
            return r.text[:12_000]
    except Exception as e:
        log.debug("EDGAR fetch failed for %s: %s", accession, e)
    return ""


def process_filing(filing: Filing, db) -> int:
    """Extract and persist events for one filing. Returns event count."""
    company = db.query(Company).filter(Company.id == filing.company_id).first()

    # Get text: try MongoDB → EDGAR → metadata stub
    raw_text = ""
    if filing.raw_mongo_id:
        try:
            from db.mongo import get_raw_filing
            doc = get_raw_filing(filing.raw_mongo_id)
            if doc:
                raw_text = doc.get("text", "")[:12_000]
        except Exception:
            pass

    if not raw_text or raw_text.startswith("[stub:"):
        raw_text = _fetch_edgar_text(filing.accession_number, company.cik if company else "")
        time.sleep(0.25)

    if not raw_text:
        ticker = company.ticker if company else "?"
        raw_text = f"{ticker} {filing.form_type} filed {filing.filed_at} period {filing.period}"

    events = classify_text(raw_text)

    # Use filing date as signal_date fallback
    filing_date = filing.filed_at.date() if filing.filed_at else None

    for ev in events:
        ev["signal_date"] = ev.get("signal_date") or filing_date
        db.add(Event(
            company_id=filing.company_id,
            filing_id=filing.id,
            event_type=ev["event_type"],
            signal_date=ev["signal_date"],
            description=ev["description"],
            severity=ev["severity"],
        ))

    db.commit()
    return len(events)


def run(form_types: list[str] | None = None, limit: int = 200):
    """Process up to `limit` unprocessed filings. Defaults to all form types."""
    create_tables()
    db = SessionLocal()
    total = 0
    try:
        q = (
            db.query(Filing)
            .outerjoin(Event, Filing.id == Event.filing_id)
            .filter(Event.id == None)
        )
        if form_types:
            q = q.filter(Filing.form_type.in_(form_types))
        filings = q.limit(limit).all()
        log.info("Rule-based extraction: processing %d filings", len(filings))
        for f in filings:
            n = process_filing(f, db)
            company = db.query(Company).filter(Company.id == f.company_id).first()
            ticker = company.ticker if company else "?"
            log.info("  [%s] filing %d (%s): %d events", ticker, f.id, f.form_type, n)
            total += n
    finally:
        db.close()
    log.info("Done. Total events extracted: %d", total)
    return total


if __name__ == "__main__":
    run()
