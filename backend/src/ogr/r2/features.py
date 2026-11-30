"""Environment-flag helpers for the optional switches of the Round-2 agent. `flag(name)` is true only when
the variable is set to a true value (off by default); `flag_default_on(name)` is true unless the variable
is set to a false value (on by default, the default lives here in code and does not depend on .env).
Nothing here parses question text.
"""

from __future__ import annotations

import os

__all__ = ["flag", "flag_default_on"]


def flag(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def flag_default_on(name: str) -> bool:
    """A flag that is ON unless the variable is set to a false value (0, false, no, off). The default lives
    here, in code, so it does not depend on .env (run.sh does not source it)."""
    return (os.environ.get(name) or "").strip().lower() not in ("0", "false", "no", "off")
