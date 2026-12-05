# Round 2 - Run history

Dated engineering log of the Round-2 bring-up, development runs and the final submission
run (all 2026-11-28, times UTC). Per-run reports are in [`runs/`](runs/). The submitted
numbers are in `submission/round-2/metrics.json`; this page only narrates how they came about.
Model for every LLM run below: the nemotron model served through NVIDIA's API (native tool calls).

| When | Step | Result |
|---|---|---|
| Build 1 | First `./build.sh` on the TigerGraph workspace | Succeeded after fixes: the edge `DESCRIBES` renamed `OG_DESCRIBES` (the global edge name was already used by another graph in the workspace); `SumAccum<STRING>` instead of `StringAccum`; list-parameter size via `FOREACH`; the schema cache is refreshed after schema-change jobs; counts are read after the asynchronous upserts settle (the first snapshot was about half). Settled counts equalled the offline model. About 11.5 minutes. |
| Parity | `backend/scripts/r2_parity.py`: each tool on TigerGraph and on the in-process copy, 26 parameter sets | 17 of 22 identical at first; 26 of 26 after four fixes: the `WON` edge keeps the athlete name as each event writes it (`athlete_name`); `repeat_winners` groups by athlete id; `event_series` tie-break on the matching edition is the same on both sides; gold order is `(place, name)` on both sides. One of 10,764 modelled `WON` rows merges with another on the server (10,763 stored). |
| Smoke | 3 public questions on TigerGraph | Token sums per answer equal the LLM steps; every TigerGraph step matched a query-log line; answers validated. |
| Dev baseline | Local backend, `dev` split (36) | 77.0% / 80.5% on two runs ([report](runs/dev-local-baseline.md)). |
| Dev fixes | General prompt and tool changes from error analysis (medal scope, NOC codes, series answer shape, status policy, stating the basis, redundant-field trimming; prompt `r2-agent-v2`) | Dev accuracy 80.5 to 90.8% on the local backend, status match 32 to 34 of 36; run-to-run noise about 3 points ([report](runs/dev-local-after-fixes.md)). |
| Dev and check | Live TigerGraph, public split, `check` run once | dev 86.2% (status 32/36), check 81.3% (status 12/14); tokens mean about 12.7k to 12.9k per question; TigerGraph calls per question 3.0 and 3.9 ([report](runs/live-tg-dev-check.md)). |
| Final | Clean build, then `FRESH=1 ./run.sh` for the public set and once for the hidden set; code commit `1114450`, files committed under `submission/round-2/` | Build 753 s. Public run 608 s: 88.8% on our own scorer. Hidden run 712 s: answered 42, partial 3, `not_in_corpus` 5; hidden accuracy not computed. The validator passed with 0 errors and 0 warnings over 338 query-log entries. |

Final-run figures (from `submission/round-2/metrics.json`): tokens per question 13.2k (public)
and 18.6k (hidden); latency p50 / p95 9.5 s / 27.4 s (public) and 12.2 s / 24.9 s (hidden);
TigerGraph queries per question 3.34 and 3.42; LLM calls per question 3.06 and 3.12.

Notes: the query log and outputs are relative to the working directory, so the final run
set `R2_QUERY_LOG` to an absolute path and moved the outputs to `out/r2/` (no code change).
`cost_usd_total` is 0 because no price variables were set. The graph has no rows for
`Source`, `Dataset`, `SUPERSEDES`, `CONTRADICTS`, `FROM_SOURCE`, `IN_DATASET` or the
embedding types: the earlier claim-resolution layer is not used in Round 2.

2026-11-28 — Improvement batch (text_search word matching, tolerant sport filter, source-record prompt
rules, empty-result stop rule, tool-set switch): three full public runs on TigerGraph scored 92.6, 90.0
and 90.8 (baseline 88.8) but mean tokens stayed 14.5k-15.2k against the 13.2k limit, so the gate was not
met and the code was reverted (see `runs/improvement-batch.md`). Queries reinstalled, parity 26/26.

2026-11-29 — Improvement batch kept at prompt v5 (owner decision: accuracy 90.0-92.6 against 88.8
outweighs about 10-16 % more tokens). The reverts of 2026-11-28 were reverted; the agent, tools and GSQL
equal `1ffb80f` again. The final submission run uses this version.
- 2026-11-29: queries reinstalled for the v5 code; r2_parity.py 34/34 identical.

2026-11-29 — Final submission run. Code commit `a9b91f2`. Clean build 800 s. Parity `backend/scripts/r2_parity.py`: 34 of 34 identical. Public run (`FRESH=1`, exit 0, self-scored over all 50): accuracy 92.2%, 1,780 s. Hidden run (`FRESH=1`, once): 48 answered on the first pass, then the two questions that failed on provider rate limits were answered by one resume of the same command (no `FRESH`); end-to-end 2,111 s, with the hidden metrics recomputed for that wall time. Hidden status counts: answered 43, partial 3, `not_in_corpus` 4; accuracy not computed. Tokens: public 717,000 in total (mean 14,340 per question); hidden 822,705 (mean 16,454). Latency p50 / p95: public 22.9 s / 87.9 s; hidden 19.4 s / 103.6 s; the high percentiles include the rate-limit retry waits. TigerGraph calls per question: public 2.64; hidden 3.10. Validator (`scripts/validate_submission.py`, full mode, `submission/round-2`): passed, 0 errors, 0 warnings, 297 query-log entries. Files and commands: `submission/round-2/RUN-INFO.md`.

- 2026-11-29: ablation, public, text-only toolset: 41 of 50 answered after 2 resumes (9 LLM rate-limited); 64.0% vs 90.5% for graph tools on the same 41; repro_check 1 of 3 qids identical trace (`docs/round-2/runs/ablation.md`).

2026-11-29 (evening) — Candidate run on branch r2-improve, code `39a5c6c` (prompt v5, flags off, fixes on), because the original model was retired: public 94.7% self-scored (45/1/4, 14,807 tokens per question), hidden 42/3/5 (21,314 tokens per question), one worker, no 429s; graph-determinism check PASS; validator 0 errors. The graph was not rebuilt; at that time the workspace also held an experimental additive layer from another branch (loaded 29 Nov, removed before the final run); this code does not read it. Details: `submission/round-2/RUN-INFO.md`; evaluation record: `runs/evaluated-not-adopted.md`.

2026-11-29 (night) — Final regeneration on branch r2-improve-final, code `ec40c33` (behaviour identical to 39a5c6c plus an LLM cache that is off by default): public 91.3% self-scored (44/2/4, 12,929 tokens per question), hidden 39/4/7 (19,066 tokens per question), one worker; graph-determinism check PASS; validator 0 errors; live graph counts equal the submitted `graph_counts.json`. Details: `submission/round-2/RUN-INFO.md`.
2026-11-30 — Regeneration on branch r2-improve-adopt, code `740860d`: `R2_EMPTY_PROBE` and `R2_LOOP_HYGIENE` on by default (evidence: 3 runs against 3 on the public set, tokens -7.3% [-1,917, -240], accuracy 92.4 against 91.8). Public 92.8% self-scored (44/2/4, 14,946 tokens per question), hidden 42/2/6 (16,778 tokens per question), one worker; graph-determinism PASS, validator 0 errors, strict replay of the hidden set 50/50. Details: `submission/round-2/RUN-INFO.md`.
