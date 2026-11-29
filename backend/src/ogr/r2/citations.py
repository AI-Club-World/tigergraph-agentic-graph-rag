"""Citation-support filter: a cited doc_id must share something checkable with the answer.

`ToolContext.doc_text` holds, per doc_id, the text of the rows the model was shown for it. A cited
doc_id is kept when that text shares at least one number or one distinctive word (>= 5 letters, not a
stop word) with the answer plus the explanation. A doc with no recorded text cannot be judged and is
kept. The filter never empties a record's citations: if every cited doc fails, the one with the most
overlap is kept (when it has any). Deterministic, no model call.
"""

from __future__ import annotations

import json
import re
from typing import Any

_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_WORD = re.compile(r"[^\W\d_]{5,}", re.UNICODE)
_STOP = frozenset(
    "about above after again against being below between could doing during further having itself "
    "other ought their theirs there these those through under until where which while whose would "
    "answer answers explanation corpus record records document documents source sources found based "
    "given listed result results rows returned status shown shows using value values".split())


def _flatten(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def tokens(text: str) -> set[str]:
    """Numbers (as digits, separators kept) and distinctive lower-case words of `text`."""
    low = text.lower()
    nums = {m.group(0) for m in _NUM.finditer(low)}
    words = {w for w in _WORD.findall(low) if w not in _STOP}
    return nums | words


def support_score(doc_text: str, claim_tokens: set[str]) -> int:
    return len(tokens(doc_text) & claim_tokens)


def filter_citations(cited: list[str], doc_text: dict[str, str], answer: Any, explanation: str,
                     keep_one: bool = True) -> tuple[list[str], list[str]]:
    """(kept, dropped). See the module docstring for the rules. `keep_one=False` (back-filled
    citations, which the model never chose) may return nothing when no doc supports the answer."""
    if not cited:
        return [], []
    claim = tokens(_flatten(answer) + " " + explanation)
    scores = {d: (support_score(doc_text[d], claim) if doc_text.get(d) else None) for d in cited}
    kept = [d for d in cited if scores[d] is None or scores[d] > 0]
    if not kept and not keep_one:
        return [], list(cited)
    if not kept:  # never leave a cited record without citations: keep the best-overlapping doc
        best = max(cited, key=lambda d: (scores[d] or 0))
        kept = [best] if (scores[best] or 0) > 0 else []
        if not kept:
            return list(cited[:1]), list(cited[1:])  # nothing overlaps at all: keep the first cited
    return kept, [d for d in cited if d not in kept]
