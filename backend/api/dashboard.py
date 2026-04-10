"""/dashboard — aggregate stats endpoint."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func

from db.postgres import get_db, Company, Filing, Event, MarketData

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/")
def get_dashboard(db: Session = Depends(get_db)):
    total_companies = db.query(func.count(Company.id)).scalar()
    total_filings = db.query(func.count(Filing.id)).scalar()
    total_events = db.query(func.count(Event.id)).scalar()
    total_market_rows = db.query(func.count(MarketData.id)).scalar()

    # Events by type
    events_by_type = (
        db.query(Event.event_type, func.count(Event.id).label("count"))
        .group_by(Event.event_type)
        .order_by(func.count(Event.id).desc())
        .all()
    )

    # Events by severity
    events_by_severity = (
        db.query(Event.severity, func.count(Event.id).label("count"))
        .group_by(Event.severity)
        .all()
    )

    # Recent signals (last 10 events with signal dates, joined to company for ticker)
    recent_events = (
        db.query(Event)
        .options(joinedload(Event.company))
        .filter(Event.signal_date != None)
        .order_by(Event.signal_date.desc())
        .limit(10)
        .all()
    )

    # Filings by form type
    filings_by_type = (
        db.query(Filing.form_type, func.count(Filing.id).label("count"))
        .group_by(Filing.form_type)
        .all()
    )

    return {
        "summary": {
            "total_companies": total_companies,
            "total_filings": total_filings,
            "total_events": total_events,
            "total_market_rows": total_market_rows,
        },
        "events_by_type": [{"type": r[0], "count": r[1]} for r in events_by_type],
        "events_by_severity": [{"severity": r[0], "count": r[1]} for r in events_by_severity],
        "filings_by_type": [{"form_type": r[0], "count": r[1]} for r in filings_by_type],
        "recent_signals": [
            {
                "id": ev.id,
                "company_id": ev.company_id,
                "ticker": ev.company.ticker if ev.company else None,
                "event_type": ev.event_type,
                "signal_date": str(ev.signal_date) if ev.signal_date else None,
                "description": ev.description,
                "severity": ev.severity,
            }
            for ev in recent_events
        ],
    }
