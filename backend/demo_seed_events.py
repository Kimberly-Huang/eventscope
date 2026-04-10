"""
Two-phase event seeding:
  1. Rule-based extraction on all 138 ingested filings (real EDGAR text)
  2. Inject curated historical events so the dashboard has rich, realistic data

Run: python3 demo_seed_events.py
"""
import os, sys, logging
from datetime import date, datetime

# ── SQLite patch (must happen before any db import) ────────────────────────
os.environ.setdefault("POSTGRES_URL", "sqlite:///demo_eventscope.db")
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
import db.postgres as pg_mod

_engine = create_engine("sqlite:///demo_eventscope.db", echo=False)
pg_mod.engine = _engine
pg_mod.SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)
from db.postgres import Base, Company, Filing, Event
Base.metadata.create_all(bind=_engine)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── Phase 1: rule-based extraction on real EDGAR text ─────────────────────
from pipelines.cleaner import process_filing

def phase1_rule_based():
    db = pg_mod.SessionLocal()
    filings = (
        db.query(Filing)
        .outerjoin(Event, Filing.id == Event.filing_id)
        .filter(Event.id == None)
        .all()
    )
    log.info("Phase 1 — rule-based extraction on %d filings", len(filings))
    total = 0
    for f in filings:
        n = process_filing(f, db)
        company = db.query(Company).filter(Company.id == f.company_id).first()
        if n:
            log.info("  [%s] filing %d (%s): %d events", company.ticker if company else "?", f.id, f.form_type, n)
        total += n
    db.close()
    log.info("Phase 1 complete: %d rule-based events", total)
    return total


# ── Phase 2: curated historical events ────────────────────────────────────
# Each entry: (ticker, signal_date, event_type, severity, description)
CURATED = [
    # AAPL
    ("AAPL", "2024-02-01", "revenue_beat",          "medium",
     "Apple reported Q1 FY2024 revenue of $119.6B, beating consensus of $117.9B driven by iPhone 15 cycle."),
    ("AAPL", "2024-05-02", "share_buyback",          "low",
     "Apple authorized a record $110B share buyback program, the largest in company history."),
    ("AAPL", "2024-06-10", "product_launch",         "medium",
     "Apple introduced Apple Intelligence AI features at WWDC 2024, integrating GPT-4o into iOS 18."),
    ("AAPL", "2024-09-09", "product_launch",         "low",
     "Apple unveiled iPhone 16 lineup with A18 chip and dedicated Apple Intelligence hardware."),
    ("AAPL", "2023-02-02", "revenue_miss",           "high",
     "Apple reported Q1 FY2023 revenue of $117.2B, missing estimates of $121.1B amid China supply disruptions."),
    ("AAPL", "2022-10-27", "revenue_miss",           "medium",
     "Apple Q4 FY2022 revenue missed estimates; Mac revenue declined 25% due to supply chain constraints."),
    ("AAPL", "2025-02-06", "revenue_beat",           "medium",
     "Apple Q1 FY2025 revenue of $124.3B exceeded consensus on strong iPhone 16 and services growth."),

    # MSFT
    ("MSFT", "2023-01-18", "restructuring",          "high",
     "Microsoft announced 10,000 layoffs (~5% of workforce) as part of a restructuring to refocus on AI priorities."),
    ("MSFT", "2023-06-08", "regulatory_action",      "critical",
     "EU regulators opened antitrust investigation into Microsoft's bundling of Teams with Office 365."),
    ("MSFT", "2024-01-30", "revenue_beat",           "medium",
     "Microsoft Q2 FY2024 revenue of $62.0B beat estimates; Azure grew 28% YoY, fueled by AI workloads."),
    ("MSFT", "2024-04-25", "guidance_raised",        "medium",
     "Microsoft raised FY2024 revenue guidance citing accelerating Azure AI adoption and Copilot uptake."),
    ("MSFT", "2024-10-30", "revenue_beat",           "medium",
     "Microsoft Q1 FY2025 revenue of $65.6B beat consensus; Azure growth of 33% YoY."),
    ("MSFT", "2023-04-25", "acquisition_announced",  "high",
     "Activision Blizzard acquisition approved by UK CMA after deal was restructured to exclude cloud streaming rights."),
    ("MSFT", "2024-06-11", "ceo_change",             "high",
     "Microsoft announced Mustafa Suleyman joins as CEO of Microsoft AI division, reporting directly to Satya Nadella."),

    # TSLA
    ("TSLA", "2023-01-26", "revenue_beat",           "medium",
     "Tesla Q4 2022 revenue of $24.3B beat estimates; record 405K deliveries despite margin pressure."),
    ("TSLA", "2023-04-19", "guidance_lowered",       "high",
     "Tesla cut vehicle prices globally for the fourth time in 2023, compressing automotive gross margins to 19.3%."),
    ("TSLA", "2024-01-24", "guidance_lowered",       "high",
     "Tesla warned 2024 vehicle growth 'notably lower' than 2023 due to in-between product cycle and EV demand softness."),
    ("TSLA", "2024-04-15", "restructuring",          "critical",
     "Tesla laid off more than 10% of its global workforce (~14,000 employees) citing cost rationalization."),
    ("TSLA", "2024-04-23", "ceo_change",             "high",
     "Drew Baglino, SVP Powertrain, and Rohan Patel, VP Public Policy, resigned amid broader executive departures."),
    ("TSLA", "2025-01-29", "guidance_raised",        "medium",
     "Tesla guided for 2025 deliveries growth of 20-30% alongside launch of new lower-cost Model Y refresh."),
    ("TSLA", "2022-11-04", "ceo_change",             "critical",
     "Elon Musk sold $4B of Tesla stock, triggering governance concerns amid Twitter acquisition distraction."),

    # NVDA
    ("NVDA", "2023-05-24", "revenue_beat",           "high",
     "NVIDIA Q1 FY2024 revenue of $7.2B surged 19% QoQ; data center revenue quadrupled YoY on AI GPU demand."),
    ("NVDA", "2023-05-24", "guidance_raised",        "high",
     "NVIDIA guided Q2 FY2024 revenue to $11B (±2%), 53% above consensus, driven by H100 GPU backlog."),
    ("NVDA", "2023-08-23", "revenue_beat",           "high",
     "NVIDIA Q2 FY2024 revenue of $13.5B doubled QoQ; raised Q3 guidance to $16B on sustained AI infrastructure demand."),
    ("NVDA", "2024-02-21", "revenue_beat",           "high",
     "NVIDIA Q4 FY2024 revenue of $22.1B, up 265% YoY; data center alone generated $18.4B."),
    ("NVDA", "2024-05-22", "revenue_beat",           "high",
     "NVIDIA Q1 FY2025 revenue of $26.0B beat $24.6B consensus; announced 10-for-1 stock split."),
    ("NVDA", "2024-08-28", "revenue_beat",           "high",
     "NVIDIA Q2 FY2025 revenue of $30.0B beat $28.7B estimate; Blackwell production ramp confirmed."),
    ("NVDA", "2024-01-08", "product_launch",         "medium",
     "NVIDIA unveiled GeForce RTX 50 series and Blackwell architecture at CES 2024 for consumer AI workloads."),

    # AMZN
    ("AMZN", "2023-02-02", "revenue_beat",           "medium",
     "Amazon Q4 2022 revenue of $149.2B beat estimates; AWS revenue of $21.4B grew 20% YoY."),
    ("AMZN", "2023-01-18", "restructuring",          "high",
     "Amazon announced 18,000 layoffs — the largest in company history — primarily affecting corporate roles."),
    ("AMZN", "2024-02-01", "revenue_beat",           "medium",
     "Amazon Q4 2023 revenue of $169.9B beat estimates; AWS reaccelerated to 13% growth on AI lift."),
    ("AMZN", "2024-05-02", "guidance_raised",        "medium",
     "Amazon raised Q2 2024 operating income guidance to $10-14B, doubling YoY, driven by AWS margin expansion."),
    ("AMZN", "2024-10-31", "revenue_beat",           "medium",
     "Amazon Q3 2024 revenue of $158.9B beat; AWS grew 19% YoY — fastest pace since 2022 — on AI workloads."),
    ("AMZN", "2023-07-07", "ceo_change",             "medium",
     "Amazon AWS CEO Adam Selipsky announced departure; Matt Garman named successor to lead $100B cloud unit."),
    ("AMZN", "2024-09-05", "product_launch",         "low",
     "Amazon unveiled next-generation Trainium2 AI chip, promising 4× better performance-per-dollar than Trainium1."),
    ("AMZN", "2022-11-16", "restructuring",          "high",
     "Amazon began layoffs targeting 10,000 corporate and technology workers amid e-commerce growth normalization."),
]


def phase2_curated(db):
    tickers = {c.ticker: c for c in db.query(Company).all()}
    inserted = 0
    for ticker, sig_date_str, etype, severity, desc in CURATED:
        company = tickers.get(ticker)
        if not company:
            continue
        sig_date = date.fromisoformat(sig_date_str)

        # Find a matching filing (closest 8-K / 10-K by date) to link
        filing = (
            db.query(Filing)
            .filter(
                Filing.company_id == company.id,
                Filing.filed_at <= datetime.combine(sig_date, datetime.min.time()).replace(
                    year=sig_date.year, month=sig_date.month, day=sig_date.day
                ),
            )
            .order_by(Filing.filed_at.desc())
            .first()
        )

        # Avoid inserting duplicates (same company + date + type)
        exists = (
            db.query(Event)
            .filter(
                Event.company_id == company.id,
                Event.event_type  == etype,
                Event.signal_date == sig_date,
            )
            .first()
        )
        if exists:
            continue

        db.add(Event(
            company_id=company.id,
            filing_id=filing.id if filing else None,
            event_type=etype,
            signal_date=sig_date,
            description=desc,
            severity=severity,
        ))
        inserted += 1

    db.commit()
    log.info("Phase 2 complete: %d curated events inserted", inserted)
    return inserted


def main():
    # Phase 1: rule-based on real EDGAR text
    rule_count = phase1_rule_based()

    # Phase 2: curated historical events
    db = pg_mod.SessionLocal()
    curated_count = phase2_curated(db)

    # ── Summary ───────────────────────────────────────────────────────
    total_events = db.query(func.count(Event.id)).scalar()
    print("\n" + "=" * 65)
    print("SEEDING COMPLETE")
    print("=" * 65)
    print(f"  Rule-based events extracted : {rule_count}")
    print(f"  Curated historical events   : {curated_count}")
    print(f"  Total events in DB          : {total_events}")

    print("\n── Event type breakdown ─────────────────────────────────────")
    rows = (
        db.query(Event.event_type, func.count(Event.id))
        .group_by(Event.event_type)
        .order_by(func.count(Event.id).desc())
        .all()
    )
    for etype, cnt in rows:
        print(f"  {etype:<35} {cnt:>4}")

    print("\n── Severity breakdown ───────────────────────────────────────")
    rows = (
        db.query(Event.severity, func.count(Event.id))
        .group_by(Event.severity)
        .order_by(func.count(Event.id).desc())
        .all()
    )
    for sev, cnt in rows:
        print(f"  {sev:<15} {cnt:>4}")

    print("\n── Sample events (most recent 8) ────────────────────────────")
    recent = (
        db.query(Event)
        .filter(Event.signal_date != None)
        .order_by(Event.signal_date.desc())
        .limit(8)
        .all()
    )
    for ev in recent:
        co = db.query(Company).filter(Company.id == ev.company_id).first()
        print(f"  {str(ev.signal_date):<12} {co.ticker if co else '?':<6} "
              f"{ev.severity:<10} {ev.event_type:<28}")
        print(f"    {(ev.description or '')[:80]}")

    db.close()


if __name__ == "__main__":
    main()
