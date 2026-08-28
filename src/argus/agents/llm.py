"""Optional LLM enrichment via Claude.

Design rule (ADR-004): every agent MUST work deterministically without an
LLM. When ``ANTHROPIC_API_KEY`` is set, agents additionally call the model
for extraction/summarisation with schema-constrained JSON output, and the
deterministic result acts as fallback if the model errors or times out.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
from typing import Any

from argus.config import LLMSettings
from argus.observability.metrics import LLM_FAILURES, LLM_TOKENS

logger = logging.getLogger(__name__)

_EXTRACTION_SYSTEM = (
    "You extract structured crisis observations from raw signals. "
    "Return ONLY a JSON object matching the requested schema. Never invent "
    "locations, magnitudes, or casualty figures that are not in the input. "
    "If a field is unknown, use null. Be conservative: when uncertain about "
    "specificity, choose the least direct option."
)

_RETRY_BACKOFF_S = 1.5


@functools.lru_cache(maxsize=1)
def _transient_errors() -> tuple[type[BaseException], ...]:
    """Anthropic exception classes worth retrying (empty when extra absent)."""
    try:
        import anthropic  # noqa: PLC0415 - optional extra, lazy by design

        return (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.APITimeoutError)
    except Exception:  # noqa: BLE001 - any import failure means "no retries"
        return ()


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
            import anthropic  # noqa: PLC0415 - optional extra, lazy by design

            self._client = anthropic.AsyncAnthropic(
                api_key=self._settings.api_key, timeout=self._settings.timeout_s
            )
        return self._client

    async def extract(self, user_prompt: str, schema_hint: str) -> dict[str, Any] | None:
        """Ask Claude for a JSON object; returns None on any failure.

        Transient API errors (rate limit / connection / timeout) are retried
        once after a short backoff — enrichment demand spikes during crises,
        exactly when losing the model's fidelity hurts most. Every response
        is metered (argus_llm_tokens_total) so cost is observable.
        """
        if not self.enabled:
            return None
        try:
            client = self._get_client()
        except Exception as exc:  # noqa: BLE001 - anthropic missing/misconfigured
            logger.warning("LLM client unavailable (%s); using deterministic path", exc)
            return None
        resp = await self._create_with_retry(
            client,
            f"{user_prompt}\n\nReturn JSON with exactly these keys:\n{schema_hint}",
        )
        if resp is None:
            return None
        usage = getattr(resp, "usage", None)
        if usage is not None:
            LLM_TOKENS.labels(direction="input").inc(getattr(usage, "input_tokens", 0) or 0)
            LLM_TOKENS.labels(direction="output").inc(getattr(usage, "output_tokens", 0) or 0)
        return _loads_json(resp.content[0].text)

    async def _create_with_retry(self, client: Any, content: str) -> Any | None:
        for attempt in (1, 2):
            try:
                return await client.messages.create(
                    model=self._settings.model,
                    max_tokens=self._settings.max_tokens,
                    system=_EXTRACTION_SYSTEM,
                    messages=[{"role": "user", "content": content}],
                )
            except _transient_errors() as exc:
                LLM_FAILURES.inc()
                if attempt == 1:
                    logger.warning("LLM transient failure (%s); retrying once", exc)
                    await asyncio.sleep(_RETRY_BACKOFF_S)
                    continue
                logger.warning(
                    "LLM extraction failed after retry (%s); deterministic fallback", exc
                )
                return None
            except Exception as exc:  # noqa: BLE001 - never let enrichment kill ingestion
                LLM_FAILURES.inc()
                logger.warning("LLM extraction failed (%s); using deterministic path", exc)
                return None
        return None  # pragma: no cover - loop always returns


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
