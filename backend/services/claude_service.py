"""
Central Claude API service. All AI calls go through this class.
Swap the model or provider here without touching pipeline code.
"""
import os
import logging
import anthropic

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-sonnet-4-20250514"
DEFAULT_MAX_TOKENS = 1024


class ClaudeService:
    def __init__(self, model: str = DEFAULT_MODEL):
        self.model = model
        self.client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    def complete(self, prompt: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        """Send a single-turn prompt and return the text response."""
        try:
            message = self.client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            return message.content[0].text
        except Exception as e:
            log.error("Claude API error: %s", e)
            return ""

    def summarize_filing(self, text: str) -> str:
        """Summarize a filing in 3 bullet points."""
        prompt = (
            f"Summarize this SEC filing in exactly 3 bullet points. "
            f"Be concise and factual.\n\n{text[:6000]}"
        )
        return self.complete(prompt, max_tokens=300)

    def extract_events(self, text: str, form_type: str, filed_date: str) -> str:
        """Extract structured financial events as JSON from filing text."""
        prompt = f"""Extract significant financial events from this SEC {form_type} filing.
Return a JSON array where each element has: event_type, description, severity (low/medium/high/critical), signal_date (YYYY-MM-DD or null).
If none found, return [].

Filing ({form_type}, filed {filed_date}):
{text[:6000]}

Return ONLY valid JSON."""
        return self.complete(prompt, max_tokens=800)

    def resolve_entity(self, source_name: str, candidates: list[dict]) -> dict:
        """Resolve a single entity name to a canonical company."""
        candidates_json = str(candidates)
        prompt = f"""Map this entity name to the best matching company from the list.
Return JSON: {{"canonical_id": <int or null>, "confidence": <0.0-1.0>}}

Entity: {source_name}
Candidates: {candidates_json}

Return ONLY valid JSON."""
        import json, re
        response = self.complete(prompt, max_tokens=100)
        try:
            match = re.search(r'\{.*\}', response, re.DOTALL)
            return json.loads(match.group()) if match else {"canonical_id": None, "confidence": 0.0}
        except Exception:
            return {"canonical_id": None, "confidence": 0.0}
