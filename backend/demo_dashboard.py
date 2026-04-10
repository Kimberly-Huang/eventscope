"""
Demo: print the /dashboard payload from the local SQLite DB.
Mirrors exactly what the FastAPI GET /dashboard endpoint returns.
Run: python3 demo_dashboard.py
"""
import os, json

os.environ.setdefault("POSTGRES_URL", "sqlite:///demo_eventscope.db")
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker, joinedload
import db.postgres as pg_mod

_engine = create_engine("sqlite:///demo_eventscope.db", echo=False)
pg_mod.engine = _engine
pg_mod.SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)
from db.postgres import Base, Company, Filing, Event, MarketData
Base.metadata.create_all(bind=_engine)

db = pg_mod.SessionLocal()

# ── Aggregates ────────────────────────────────────────────────────────────
total_companies  = db.query(func.count(Company.id)).scalar()
total_filings    = db.query(func.count(Filing.id)).scalar()
total_events     = db.query(func.count(Event.id)).scalar()
total_market     = db.query(func.count(MarketData.id)).scalar()

events_by_type = (
    db.query(Event.event_type, func.count(Event.id).label("c"))
    .group_by(Event.event_type)
    .order_by(func.count(Event.id).desc())
    .all()
)

events_by_severity = (
    db.query(Event.severity, func.count(Event.id).label("c"))
    .group_by(Event.severity)
    .order_by(func.count(Event.id).desc())
    .all()
)

filings_by_type = (
    db.query(Filing.form_type, func.count(Filing.id).label("c"))
    .group_by(Filing.form_type)
    .order_by(Filing.form_type)
    .all()
)

recent_signals = (
    db.query(Event)
    .options(joinedload(Event.company))
    .filter(Event.signal_date != None)
    .order_by(Event.signal_date.desc())
    .limit(10)
    .all()
)

# ── Build payload (identical to FastAPI response) ─────────────────────────
payload = {
    "summary": {
        "total_companies":  total_companies,
        "total_filings":    total_filings,
        "total_events":     total_events,
        "total_market_rows": total_market,
    },
    "events_by_type":     [{"type": r[0], "count": r[1]} for r in events_by_type],
    "events_by_severity": [{"severity": r[0], "count": r[1]} for r in events_by_severity],
    "filings_by_type":    [{"form_type": r[0], "count": r[1]} for r in filings_by_type],
    "recent_signals": [
        {
            "id":          ev.id,
            "ticker":      ev.company.ticker if ev.company else None,
            "event_type":  ev.event_type,
            "signal_date": str(ev.signal_date),
            "description": ev.description,
            "severity":    ev.severity,
        }
        for ev in recent_signals
    ],
}

db.close()

# ── Pretty-print ─────────────────────────────────────────────────────────
W = 70
print("=" * W)
print("GET /dashboard  — response payload")
print("=" * W)

s = payload["summary"]
print(f"\n  total_companies  : {s['total_companies']}")
print(f"  total_filings    : {s['total_filings']}")
print(f"  total_events     : {s['total_events']}")
print(f"  total_market_rows: {s['total_market_rows']}")

print(f"\n  filings_by_type:")
for r in payload["filings_by_type"]:
    print(f"    {r['form_type']:<8} {r['count']:>4}")

if payload["events_by_type"]:
    print(f"\n  events_by_type (top 10):")
    for r in payload["events_by_type"][:10]:
        print(f"    {r['type']:<35} {r['count']:>4}")

if payload["events_by_severity"]:
    print(f"\n  events_by_severity:")
    for r in payload["events_by_severity"]:
        print(f"    {r['severity']:<12} {r['count']:>4}")

if payload["recent_signals"]:
    print(f"\n  recent_signals (last 10 by signal_date):")
    hdr = f"  {'#':<4} {'Date':<12} {'Ticker':<6} {'Severity':<10} {'Type':<28} Description"
    print(hdr)
    print("  " + "-" * (W - 2))
    for i, sig in enumerate(payload["recent_signals"], 1):
        desc = (sig["description"] or "")[:40]
        print(f"  {i:<4} {sig['signal_date']:<12} {sig['ticker'] or '?':<6} "
              f"{sig['severity']:<10} {sig['event_type']:<28} {desc}")
else:
    print("\n  recent_signals: [] (run demo_cleaner.py first)")

print("\n" + "=" * W)
print("Full JSON payload:")
print(json.dumps(payload, indent=2))
