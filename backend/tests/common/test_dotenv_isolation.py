"""A .env file must not leak into the test environment (OGR_SKIP_DOTENV, set by tests/conftest.py)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"


def _probe(tmp_path: Path, skip: str | None) -> str:
    (tmp_path / ".env").write_text("OGR_DOTENV_PROBE=from-dotenv\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("OGR_DOTENV_PROBE", "OGR_SKIP_DOTENV")}
    env["PYTHONPATH"] = str(SRC)
    if skip is not None:
        env["OGR_SKIP_DOTENV"] = skip
    code = "import ogr.common.config, os; print(os.environ.get('OGR_DOTENV_PROBE', 'unset'))"
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True,
                         text=True, check=True)
    return out.stdout.strip()


def test_tests_run_with_dotenv_skipped():
    assert os.environ.get("OGR_SKIP_DOTENV") == "1"


def test_dotenv_is_loaded_by_default_and_skipped_on_request(tmp_path):
    assert _probe(tmp_path, None) == "from-dotenv"
    assert _probe(tmp_path, "1") == "unset"
