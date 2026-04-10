"""/events endpoints — cross-company event feed."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload
from pydantic import BaseModel
from typing import Optional
from datetime import date, datetime

from db.postgres import get_db, Event, Company

router = APIRouter(prefix="/events", tags=["events"])


class EventDetail(BaseModel):
    id: int
    company_id: int
    ticker: Optional[str]
    company_name: Optional[str]
    filing_id: Optional[int]
    event_type: str
    signal_date: Optional[date]
    description: Optional[str]
    severity: Optional[str]

    class Config:
        from_attributes = True


@router.get("/", response_model=list[EventDetail])
def list_events(
    event_type: Optional[str] = None,
    severity: Optional[str] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
    limit: int = Query(default=100, le=500),
    db: Session = Depends(get_db),
):
    q = db.query(Event).options(joinedload(Event.company))
    if event_type:
        q = q.filter(Event.event_type == event_type)
    if severity:
        q = q.filter(Event.severity == severity)
    if start:
        q = q.filter(Event.signal_date >= start)
    if end:
        q = q.filter(Event.signal_date <= end)
    events = q.order_by(Event.signal_date.desc()).limit(limit).all()

    result = []
    for ev in events:
        result.append(EventDetail(
            id=ev.id,
            company_id=ev.company_id,
            ticker=ev.company.ticker if ev.company else None,
            company_name=ev.company.name if ev.company else None,
            filing_id=ev.filing_id,
            event_type=ev.event_type,
            signal_date=ev.signal_date,
            description=ev.description,
            severity=ev.severity,
        ))
    return result


@router.get("/types")
def list_event_types(db: Session = Depends(get_db)):
    """Return distinct event types present in the database."""
    from sqlalchemy import distinct
    types = db.query(distinct(Event.event_type)).order_by(Event.event_type).all()
    return [t[0] for t in types]
