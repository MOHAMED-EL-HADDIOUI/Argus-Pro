"""Optional LLM enrichment via Claude.

Design rule (ADR-004): every agent MUST work deterministically without an
LLM. When ``ANTHROPIC_API_KEY`` is set, agents additionally call the model
for extraction/summarisation with schema-constrained JSON output, and the
deterministic result acts as fallback if the model errors or times out.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from argus.config import LLMSettings

logger = logging.getLogger(__name__)

_EXTRACTION_SYSTEM = (
    "You extract structured crisis observations from raw signals. "
    "Return ONLY a JSON object matching the requested schema. Never invent "
    "locations, magnitudes, or casualty figures that are not in the input. "
    "If a field is unknown, use null. Be conservative: when uncertain about "
    "specificity, choose the least direct option."
)


class LLMClient:
    """Thin async wrapper; import of anthropic is lazy (optional extra)."""

    def __init__(self, settings: LLMSettings) -> None:
        self._settings = settings
        self._client: Any | None = None

    @property
    def enabled(self) -> bool:
        return self._settings.enabled

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic

            self._client = anthropic.AsyncAnthropic(api_key=self._settings.api_key, timeout=self._settings.timeout_s)
        return self._client

    async def extract(self, user_prompt: str, schema_hint: str) -> dict[str, Any] | None:
        """Ask Claude for a JSON object; returns None on any failure."""
        if not self.enabled:
            return None
        try:
            client = self._get_client()
            resp = await client.messages.create(
                model=self._settings.model,
                max_tokens=self._settings.max_tokens,
                system=_EXTRACTION_SYSTEM,
                messages=[
                    {
                        "role": "user",
                        "content": f"{user_prompt}\n\nReturn JSON with exactly these keys:\n{schema_hint}",
                    }
                ],
            )
            text = resp.content[0].text
            return _loads_json(text)
        except Exception as exc:
            logger.warning("LLM extraction failed (%s); using deterministic path", exc)
            return None


def _loads_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
