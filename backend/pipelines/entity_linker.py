"""
AI-assisted entity resolution: maps raw entity names from filings
to canonical company IDs using the Claude API.
"""
import os
import sys
import json
import logging
import re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.postgres import SessionLocal, Company, EntityLink
from services.claude_service import ClaudeService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def extract_entity_names_from_filings(db) -> list[str]:
    """
    Placeholder: in production, parse filing text for org names.
    Here we use the known company names as a demo.
    """
    companies = db.query(Company).all()
    names = []
    for c in companies:
        names.append(c.name)
        # Add some variant forms to demonstrate linking
        names.append(c.name.replace(", Inc.", "").replace(" Inc.", "").strip())
        names.append(c.ticker)
    return list(set(names))


def resolve_entities(db, claude: ClaudeService) -> int:
    companies = db.query(Company).all()
    canonical_map = {c.name.lower(): c for c in companies}
    ticker_map = {c.ticker.lower(): c for c in companies}

    entity_names = extract_entity_names_from_filings(db)
    log.info("Resolving %d entity names via Claude", len(entity_names))

    companies_json = json.dumps([
        {"id": c.id, "name": c.name, "ticker": c.ticker} for c in companies
    ])

    prompt = f"""You are an entity resolution system. Given a list of entity names found in SEC filings,
map each to the most likely canonical company from the provided list. Return a JSON array where each
element has: "source_name", "canonical_id" (integer company id or null), "confidence" (0.0-1.0).

Known companies:
{companies_json}

Entity names to resolve:
{json.dumps(entity_names)}

Return ONLY a JSON array, no explanation."""

    response_text = claude.complete(prompt, max_tokens=2000)

    try:
        # Extract JSON array from response
        match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if not match:
            raise ValueError("No JSON array found in response")
        resolved = json.loads(match.group())
    except Exception as e:
        log.error("Failed to parse Claude response: %s\n%s", e, response_text[:500])
        return 0

    inserted = 0
    for item in resolved:
        source_name = item.get("source_name", "")
        canonical_id = item.get("canonical_id")
        confidence = float(item.get("confidence", 0.0))

        if not source_name:
            continue

        existing = db.query(EntityLink).filter(EntityLink.source_name == source_name).first()
        if existing:
            existing.canonical_id = canonical_id
            existing.confidence = confidence
            existing.method = "claude-ai"
        else:
            link = EntityLink(
                source_name=source_name,
                canonical_id=canonical_id,
                confidence=confidence,
                method="claude-ai",
            )
            db.add(link)
            inserted += 1

    db.commit()
    log.info("Entity linking complete. Inserted/updated %d links.", inserted)
    return inserted


def run():
    db = SessionLocal()
    claude = ClaudeService()
    try:
        resolve_entities(db, claude)
    finally:
        db.close()


if __name__ == "__main__":
    run()
