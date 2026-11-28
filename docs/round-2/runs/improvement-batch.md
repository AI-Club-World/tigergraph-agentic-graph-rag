# Improvement batch (public set, TigerGraph) — gate not met, changes reverted

Baseline: the submitted public run (`submission/round-2/answers_public.jsonl`, 88.8 % self-scored,
mean 13,153 tokens/question). Gate: accuracy >= 88.8 and mean tokens < 13.2k. Each variant was run
once over all 50 public questions on TigerGraph (same model, same graph); runs are single samples,
so differences of a few points or a few hundred tokens are within run-to-run noise.

## Changes tried (general; no question wording, ids or answers in code or prompts)

1. `text_search`: a term matches on its words (all words, any order, case-insensitive, stop words
   ignored); a chunk qualifies when at least one term matches and is ranked by terms then words
   matched. GSQL (`t1..t6` word-group parameters) and `LocalR2Graph` share one tokenizer.
2. Sport filters: an exactly named sport wins, otherwise either name may contain the other
   ("snowboard" finds "Snowboarding"); GSQL and local identical.
3. Prompt rules for source records (call `source_records` for reported/official/provisional results,
   rank by authority class not recency, effective vs publication time, state the basis, `partial`
   for unverified or unresolved conflicts).
4. Stop rule: after 3 consecutive empty retrieval results the tool result says to finish; after 5
   the loop forces `finish`. Tighter row/char caps (40 rows, 16k characters, 8 chunk rows of 1,500
   characters, 4,000-character default document read).
5. `R2_TOOLSET=text_only` ablation switch (off by default).

Tool parity after 1-2 (before the revert): 34 of 34 parameter sets identical (`backend/scripts/r2_parity.py`).

## Results

| Run | Prompt | Accuracy | Mean tokens | Mean latency | text_search calls / empty | not_in_corpus (n, mean tokens) | Questions better / worse than baseline |
|---|---|---|---|---|---|---|---|
| Baseline (submitted) | v2 | 88.8 | 13,153 | 12.1 s | 55 / 39 | 5, 23.2k | – |
| Batch, run 1 | v3 | 92.6 | 15,199 | 38.5 s | 44 / 19 | 3, 33.8k | 10 / 4 |
| Batch, run 2 (lower caps, narrow-query rule) | v4 | 90.0 | 14,477 | 31.2 s | 36 / 16 | 5, 21.7k | 9 / 5 |
| Batch, run 3 (condensed prompt) | v5 | 90.8 | 15,099 | 37.1 s | 33 / 8 | 3, 22.7k | 9 / 7 |

Latency in the batch runs includes provider rate-limit back-off (HTTP 429, a few questions needed a
second pass), so it is not comparable with the baseline; tokens are unaffected by retries.

Per failure kind:
- Empty `text_search` calls: 39 of 55 -> 8 of 33 (replaying the baseline's 55 calls against the new
  matcher gives 10 empty). Fixed.
- Sport filter miss ("snowboard"): fixed by the tolerant match (3 rows for the repeat-winners probe).
- Source-record questions: higher scores on the questions that had lost points (e.g. several 0.0-0.6
  questions now 1.0) in every run, but with run-to-run flips on others.
- Tokens: not reduced. The remaining cost is a few long, wandering questions (list tools returning
  many rows, repeated document reads) that the empty-result stop rule does not catch, and a longer
  prompt (about +400 input tokens per model call in runs 1-2).

## Decision

No variant met both gate conditions (tokens stayed 10-16 % above the baseline limit in all three
runs), and the rule allowed two further iterations only. The four code commits were reverted on
`round-2` (history kept; the changes can be re-applied by reverting the reverts):
`7b5ef97` (1, 2), `32f0561` (3, 4, 5), `06f670b` (caps, narrow-query rule), `1ffb80f` (condensed
prompt). The installed queries were reinstalled from the reverted files and tool parity was checked
again: 26 of 26 identical. `submission/round-2/` is untouched.

Observation for the reviewer: accuracy was at or above the baseline in all three runs (90.0-92.6),
and the empty-search defect is fixed; only the token condition fails. A decision to keep items 1, 2
and 5 and drop the prompt and cap changes would need its own gate run.
