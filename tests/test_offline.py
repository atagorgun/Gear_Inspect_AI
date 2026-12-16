"""T30 (S1 part): startup, migration, demo analysis and UI make no network attempts."""

import os
import socket
import sys

import pytest

if not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture
def no_network(monkeypatch):
    attempts = []

    def guard(*args, **kwargs):
        attempts.append(args)
        raise AssertionError(f"network access attempted: {args!r}")

    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket.socket, "connect_ex", guard)
    monkeypatch.setattr(socket, "create_connection", guard)
    monkeypatch.setattr(socket, "getaddrinfo", guard)
    return attempts


def test_full_s1_flow_makes_no_network_calls(no_network, tmp_path, capsys):
    pytest.importorskip("PySide6")
    from gearinspect.app.bootstrap import main

    assert main(["--data-dir", str(tmp_path / "d"), "--smoke-test", "--lang", "en"]) == 0
    assert "smoke test OK" in capsys.readouterr().out

    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context

    ctx = create_context(DataPaths(tmp_path / "d"))
    AnalysisService(ctx.repository).run_synthetic_demo()
    ctx.engine.dispose()
    assert no_network == []


def test_no_network_libraries_in_sources():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "gearinspect"
    forbidden = ("import requests", "import urllib", "import http", "from urllib", "from http",
                 "import socket", "httpx", "aiohttp")
    for path in src.rglob("*.py"):
        content = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in content, (path, token)


def test_main_requires_no_ai_modules():
    assert not any(m.startswith(("torch", "transformers", "ollama", "paddle")) for m in sys.modules)
