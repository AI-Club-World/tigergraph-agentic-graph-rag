# Experimental flags on `r2-improve-combo`

Every mechanism built so far is available behind its own environment flag. All are **off by default**; with all
off the system prompt and tool specs equal the submission code `be2c639` (golden files and test in
`backend/tests/r2/test_combo_flags.py`). A flag is on when set to `1`, `true`, `yes` or `on`. Results are the
public-set runs recorded in `runs/evaluated-not-adopted.md` (single runs differ by about +-3 points). Combining
flags beyond the pair `R2_EMPTY_PROBE` + `R2_LOOP_HYGIENE` has not been measured here.

| Flag | What it does | Earlier measured result | Source commit |
|---|---|---|---|
| `R2_CANONICAL_ORDER` | Sorts every tool result by a stable key (ties by row content, set-like fields sorted) before the model sees it | Arm E (with the citation filter): 91.5 against D 92.5 (mean of 3); no gain, no lower instability; `pub-047` regressed in all 3 runs | 95a5a70 (7483ff0) |
| `R2_CITATION_FILTER` | Drops cited doc_ids that share no number or distinctive word with the answer (never empties a citation list) | Never fired in the arm-E runs: no effect measured | 95a5a70 |
| `R2_SOURCE_RESOLUTION` | Adds the tool `resolve_source_records`; the graph build then also loads Source/FROM_SOURCE/RECORD_SUPERSEDES/RECORD_CONTRADICTS and installs `r2_event_resolution` | E+SR: 91.5, sd 3.91 against 0.99 for E: no gain, more variance | b4efe38, 2609a44 |
| `R2_COUNT_ROWS` | Adds the `count_rows` tool and its prompt rule | In arm B (with the next two and `R2_NGRAM_INDEX`): 90.2 against 87.2 for A, +12% tokens | e860672 |
| `R2_NO_NEW_EVIDENCE_STOP` | Forces finish when the last tool calls showed no new document | In arm B (above) | e860672 |
| `R2_AUTHORITY_ORDER` | Orders `source_records` by authority class and marks records after `as_of` | In arm B (above) | e860672 |
| `R2_NGRAM_INDEX` | N-gram index for name matching | In arm B (above) | e860672 |
| `R2_STATUS_VERIFY` | One short review call before accepting `not_in_corpus`/`partial`; may force one more finish | Arm C: 86.2 against B 90.2; turned two correct answers into `not_in_corpus` | e860672 |
| `R2_STEP_MAX_TOKENS` | Output-token cap for tool-calling turns (number, default 0 = off; the final turn keeps `LLM_MAX_TOKENS`) | Part of v6 arm A (default 1500 there); not measured separately | 80d4ed6 (off by default since 39a5c6c) |
| `R2_PROMPT_SHAPE` | Appends to the list-answer rule: include the field names and labels the tool rows give | In arm A (87.2); a repeated BASE run showed the same shape losses, so not shown to be the cause | 80d4ed6 / 222e321 |
| `R2_PROMPT_REGISTERED_V6` | Rewords "Registered is not competed" to "A count of entries or registrations is not a count of starters or results unless the source says so" | In arm A (87.2); not measured separately | 80d4ed6 / 222e321 |
| `R2_GATED_VOTE` | Gated self-consistency on the finish turn (see the commit and `features.py`) | No measured result recorded here | 1835ea1 (`r2-gated-vote-2`) |
| `R2_SEMANTIC_SEARCH` | `tool`: adds `semantic_search(query, k<=8)` (TigerGraph vector search); `fallback`: a `text_search` with 0 rows is retried as an embedding search. Needs the vectors (`./build.sh --embeddings`); `scripts/remove_experimental_layers.py` removes the extra layers | See `runs/semantic-search.md` (live test report) | 9fa8a2e (`r2-graph-vectors`) |
| `R2_EMPTY_PROBE` | An empty search also lists the nearest stored values | 3 runs against 3 (public set, base be2c639, both flags together): accuracy 92.4 against 91.8, paired CI [-1.4, +2.7] points; tokens/q 13,422 against 14,482 (-7.3%, CI excludes 0); the probe fired 21-25 times per run; the duplicate refusal never fired (figures reported by the evaluation session) | be2c639 |
| `R2_LOOP_HYGIENE` | An exact repeat of an earlier tool call is not run again | 3 runs against 3 (public set, base be2c639, both flags together): accuracy 92.4 against 91.8, paired CI [-1.4, +2.7] points; tokens/q 13,422 against 14,482 (-7.3%, CI excludes 0); the probe fired 21-25 times per run; the duplicate refusal never fired (figures reported by the evaluation session) | be2c639 |

`R2_SEMANTIC_SEARCH` was merged from `r2-graph-vectors` (9fa8a2e). `active_tool_names()` in `backend/src/ogr/r2/tools.py` holds
a comment marking where a further flag-gated tool goes. `R2_LLM_CACHE` and the instability scripts were already
in the base and are unchanged.

Prompt arms: v5 is the default text; the two prompt flags together reproduce the v6 wording of arm A.
