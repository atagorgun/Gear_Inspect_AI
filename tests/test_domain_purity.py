"""The domain engine must not depend on UI, database, AI or network code."""

import ast
import subprocess
import sys
from pathlib import Path

DOMAIN = Path(__file__).resolve().parents[1] / "src" / "gearinspect" / "domain"
FORBIDDEN = {"PySide6", "sqlalchemy", "alembic", "socket", "urllib", "http", "requests",
             "ssl", "asyncio", "subprocess", "gearinspect.ui", "gearinspect.persistence",
             "gearinspect.app"}


def test_domain_sources_import_nothing_forbidden():
    for path in DOMAIN.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                assert not any(name == f or name.startswith(f + ".") for f in FORBIDDEN), (path, name)


def test_importing_domain_loads_no_qt_or_database():
    code = ("import sys, gearinspect.domain, gearinspect.domain.engine;"
            "bad=[m for m in ('PySide6','sqlalchemy','alembic') if m in sys.modules];"
            "print(bad); sys.exit(1 if bad else 0)")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
