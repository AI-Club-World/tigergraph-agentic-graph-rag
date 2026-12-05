"""`.env.example` lists every environment variable the code reads, with placeholders only."""

from __future__ import annotations

import re
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[3]
READ = re.compile(r"""(?:environ\.get|getenv|_env|_env_int|flag)\(\s*["']([A-Z][A-Z0-9_]{2,})["']""")
SUBSCRIPT = re.compile(r"""environ\[\s*["']([A-Z][A-Z0-9_]{2,})["']\s*\]""")
# Read only to be set (tests) or part of a dynamic name; documented elsewhere.
NOT_CONFIGURATION = {"HF_HUB_OFFLINE", "PYTHONPATH", "PATH", "HOME"}


def _variables_read() -> set[str]:
    found: set[str] = set()
    sources = list((ROOT / "backend" / "src").rglob("*.py")) + list((ROOT / "scripts").glob("*.py")) \
        + list((ROOT / "backend" / "scripts").glob("*.py"))
    for path in sources:
        text = path.read_text(encoding="utf-8")
        found |= set(READ.findall(text)) | set(SUBSCRIPT.findall(text))
    return found - NOT_CONFIGURATION


def _listed() -> set[str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^(?:#\s*)?([A-Z][A-Z0-9_]{2,})=", text, re.M))


def test_every_variable_the_code_reads_is_listed():
    missing = sorted(_variables_read() - _listed())
    assert not missing, f".env.example is missing: {missing}"


def test_example_parses_and_holds_placeholders_not_secrets():
    values = dotenv_values(ROOT / ".env.example")
    for key in ("LLM_API_KEY", "LLM_NVIDIA_API_KEY", "LLM_GEMINI_API_KEY", "LLM_NVIDIA_MODEL",
                "LLM_GEMINI_MODEL", "LLM_MODEL", "TG_HOST"):
        assert values[key].startswith("<") and values[key].endswith(">"), key
    assert not values.get("LLM_FALLBACKS")  # no fallback unless configured


def test_run_and_build_scripts_do_not_source_dotenv():
    for name in ("run.sh", "build.sh"):
        text = (ROOT / name).read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        assert '. "$ROOT/.env"' not in code and "source " not in code, name
