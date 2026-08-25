"""Optional LLM enrichment: JSON parsing robustness + disabled/stubbed paths."""

from __future__ import annotations

import pytest

from argus.agents.llm import LLMClient, _loads_json
from argus.config import LLMSettings


def test_loads_json_plain():
    assert _loads_json('{"a": 1}') == {"a": 1}


def test_loads_json_fenced():
    assert _loads_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_loads_json_fenced_without_language_tag():
    assert _loads_json('```\n{"a": 1}\n```') == {"a": 1}


def test_loads_json_embedded_in_prose():
    text = 'Here you go:\n{"type": "flood", "depth": null}\nHope that helps.'
    assert _loads_json(text) == {"type": "flood", "depth": None}


def test_loads_json_no_braces_returns_none():
    assert _loads_json("no json here at all") is None


def test_loads_json_invalid_json_returns_none():
    assert _loads_json('{"a": not valid}') is None


def test_client_disabled_returns_none():
    client = LLMClient(LLMSettings(api_key=""))
    assert client.enabled is False
    import asyncio

    assert asyncio.run(client.extract("prompt", "schema")) is None


class _FakeMessage:
    def __init__(self, text: str):
        self.content = [type("Part", (), {"text": text})()]


class _FakeAnthropic:
    """Just enough surface for LLMClient.extract: .messages.create(**kw)."""

    def __init__(self, reply: str | Exception):
        self.calls = 0
        outer = self

        class Messages:
            async def create(self, **kwargs):
                outer.calls += 1
                if isinstance(reply, Exception):
                    raise reply
                return _FakeMessage(reply)

        self.messages = Messages()


async def test_extract_success_parses_model_json():
    settings = LLMSettings(api_key="test-key", model="claude-sonnet-5")
    client = LLMClient(settings)
    fake = _FakeAnthropic('{"event": "quake"}')
    client._get_client = lambda: fake
    result = await client.extract("text", "schema")
    assert result == {"event": "quake"}
    assert fake.calls == 1


async def test_extract_failure_returns_none():
    settings = LLMSettings(api_key="test-key")
    client = LLMClient(settings)
    fake = _FakeAnthropic(RuntimeError("api down"))
    client._get_client = lambda: fake
    assert await client.extract("text", "schema") is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"x": [1, 2]}', {"x": [1, 2]}),
        ("  {}  ", {}),
    ],
)
def test_loads_json_parametrized(text, expected):
    assert _loads_json(text) == expected
