"""CLI: serve() delegates to uvicorn with the right factory/host/port."""

from __future__ import annotations

import sys
import types

import pytest

from argus.cli import serve


@pytest.fixture
def uvicorn_stub(monkeypatch):
    calls: list[dict] = []

    def _run(*args, **kwargs):
        calls.append({"args": args, **kwargs})

    mod = types.ModuleType("uvicorn")
    mod.run = _run
    monkeypatch.setitem(sys.modules, "uvicorn", mod)
    return calls


def test_serve_explicit_host_and_port(uvicorn_stub):
    serve(host="127.0.0.1", port=9999)
    kwargs = uvicorn_stub[0]
    assert kwargs["factory"] is True
    assert kwargs["host"] == "127.0.0.1" and kwargs["port"] == 9999
    assert kwargs["log_level"] == "info"


def test_serve_defaults_from_settings(uvicorn_stub):
    serve()
    kwargs = uvicorn_stub[0]
    from argus.config import get_settings

    s = get_settings()
    assert kwargs["host"] == s.api.host and kwargs["port"] == s.api.port
    assert kwargs["args"] == ("argus.api.main:create_app",)  # passed positionally, factory mode
