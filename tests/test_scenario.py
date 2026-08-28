"""Scripted scenario runner + CLI wiring: deterministic verdicts in isolated stores."""

from __future__ import annotations

import json

import pytest
from eval.scenario_runner import SCENARIOS, run_scenario
from typer.testing import CliRunner

from argus.cli import app

runner = CliRunner()


@pytest.mark.parametrize("name", sorted(SCENARIOS))
async def test_scenario_verdict_passes(name: str) -> None:
    """Every scripted scenario must pass its expectations offline and deterministically."""
    result = await run_scenario(name)
    assert result.verdict == "pass", result.reasons
    assert result.events_ingested > 0
    assert result.claims


def _extract_json_payload(output: str) -> dict:
    """The CLI's pretty-printed JSON is the only multi-line JSON in the stream.

    Structured log lines are single-line JSON objects, so the payload is the
    block that starts on a bare '{' line and ends on a bare '}' line.
    """
    lines = output.splitlines()
    start = lines.index("{")
    end = len(lines) - 1 - lines[::-1].index("}")
    return json.loads("\n".join(lines[start : end + 1]))


def test_scenario_cli_single_json() -> None:
    result = runner.invoke(app, ["scenario", "earthquake", "--json-out"])
    assert result.exit_code == 0, result.output
    payload = _extract_json_payload(result.output)
    assert payload["scenario"] == "earthquake"
    assert payload["verdict"] == "pass"
    assert payload["claims"]


def test_scenario_cli_all_writes_report(tmp_path) -> None:
    out = tmp_path / "output.md"
    result = runner.invoke(app, ["scenario-all", "--out", str(out)])
    assert result.exit_code == 0, result.output
    text = out.read_text(encoding="utf-8")
    assert "| scenario |" in text
    for name in SCENARIOS:
        assert f"`{name}`" in text
    assert text.count("✅") == len(SCENARIOS)


def test_scenario_cli_unknown_name() -> None:
    result = runner.invoke(app, ["scenario", "meteor_strike"])
    assert result.exit_code == 2
    assert "unknown scenario" in result.stderr
