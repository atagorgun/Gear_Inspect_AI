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
    guard = src / "app" / "offline_guard.py"  # the only socket user: it BLOCKS connections
    local_ai = src / "ai" / "ollama.py"  # loopback-only client (S3)
    # user decision 2026-12-26: one client for servers the user configured; it needs a permit of the guard
    server_ai = src / "ai" / "http_client.py"
    addresses = src / "ai" / "profiles.py"  # parses addresses only, never connects
    allowed = {guard: {"import socket"}, local_ai: {"import http", "from urllib"},
               server_ai: {"import http", "from urllib"}, addresses: {"from urllib"}}
    for path in src.rglob("*.py"):
        content = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in allowed.get(path, ()):
                continue
            assert token not in content, (path, token)
    ai_client = local_ai.read_text(encoding="utf-8")
    assert "import http.client" in ai_client and "from urllib.parse import urlsplit" in ai_client
    assert "urllib.request" not in ai_client and "socket" not in ai_client
    assert "parse_endpoint(endpoint)" in ai_client  # every provider checks its endpoint first
    assert "socket.socket(" not in guard.read_text(encoding="utf-8")  # never opens a socket itself


def test_main_requires_no_ai_modules():
    assert not any(m.startswith(("torch", "transformers", "ollama", "paddle")) for m in sys.modules)


def test_s2_pdf_pipeline_and_export_make_no_network_calls(no_network, tmp_path):
    """T30 (S2 part): import -> extract -> render -> correct -> xlsx stays local."""
    from gearinspect.app.config import DataPaths
    from gearinspect.app.services import AnalysisService, create_context
    from gearinspect.synthetic.generator import render, scenario

    ctx = create_context(DataPaths(tmp_path / "d"))
    service = AnalysisService(ctx.repository, ctx.paths)
    pdf = tmp_path / "synthetic.pdf"
    pdf.write_bytes(render(scenario("nok", "tr")))
    run = service.analyze_pdf(pdf).run
    assert service.page_image(run.document_id, 0, scale=1.0)
    new = service.confirm_value(str(run.id), run.observations[1].id, author="A", reason="checked")
    service.export_excel(str(new.id), tmp_path / "out.xlsx", "tr")
    ctx.engine.dispose()
    assert no_network == []


def test_heavy_pdf_and_excel_libraries_are_lazy():
    """Startup must not import PDF/XLSX libraries (responsiveness, T30)."""
    import subprocess

    code = ("import sys; import gearinspect.app.bootstrap, gearinspect.ui.main_window; "
            "print(sorted(m for m in sys.modules if m.split('.')[0] in "
            "('pdfplumber','pdfminer','pypdfium2','openpyxl','PIL')))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                         env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    assert out.stdout.strip() == "[]"


# -- runtime network guard (S2 packaging) ---------------------------------------------


def test_guard_blocks_external_hosts_and_allows_loopback():
    from gearinspect.app import offline_guard

    with offline_guard.guarded() as attempts:
        with pytest.raises(offline_guard.NetworkBlockedError):
            socket.create_connection(("example.com", 443), timeout=1)
        with pytest.raises(offline_guard.NetworkBlockedError):
            socket.getaddrinfo("pypi.org", 443)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            with pytest.raises(offline_guard.NetworkBlockedError):
                s.connect(("93.184.216.34", 80))
            assert s.connect_ex(("127.0.0.1", 9)) != 0  # loopback is allowed (nothing listens there)
        finally:
            s.close()
        assert socket.getaddrinfo("localhost", 80)
    assert len(attempts) == 3
    assert not offline_guard.is_installed()


def test_app_main_installs_guard(tmp_path, capsys):
    pytest.importorskip("PySide6")
    from gearinspect.app import offline_guard
    from gearinspect.app.bootstrap import main

    assert main(["--data-dir", str(tmp_path / "d"), "--smoke-test"]) == 0
    assert offline_guard.is_installed()
    with pytest.raises(offline_guard.NetworkBlockedError):
        socket.create_connection(("example.com", 80), timeout=1)


def test_only_the_server_client_can_open_the_guard():
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "gearinspect"
    users = {p.relative_to(src).as_posix() for p in src.rglob("*.py")
             if "permitted(" in p.read_text(encoding="utf-8")}
    assert users == {"app/offline_guard.py", "ai/http_client.py"}
    client = (src / "ai" / "http_client.py").read_text(encoding="utf-8")
    assert "from urllib.request" not in client and "import urllib" not in client
    for loosened in ("CERT_NONE", "check_hostname = False", "_create_unverified_context", "os.environ"):
        assert loosened not in client
