# Deterministic name index (N-gram-embedding-inspired)

Idea taken from the N-gram Embedding of the Qwen3.8-Flash-Next / Qwen4 architecture posts: a
deterministically addressed lookup over the local context (the current token and a few preceding
ones), computed ahead of the model and fed to it as extra signal, with no matrix-multiply cost. We
cannot change the model, so the analogue lives in the retrieval layer.

## What it does

- At agent start the corpus model (the same corpus file the graph is built from) is turned into a
  table: every 1-3 word n-gram of an event, athlete, sport, venue, entity or source-record name maps
  to (type, id, label). Built once per process, from the corpus only, never from questions.
- For each question, the question's own 1-3 word n-grams are looked up. Longer matches and rarer
  n-grams weigh more; n-grams shared by very many names are ignored. Up to 8 hits are added after the
  question as an "Index hits" block ("hints only, verify with the tools"). No LLM call, no embeddings,
  no question-specific rule.
- Same hits for the local and the TigerGraph backend (tested): the table is built from the corpus
  file, not read from the graph. R2_CORPUS overrides the corpus path; R2_NGRAM_INDEX=0 turns it off.

## Status of the TigerGraph-native variant

Not built. A graph-native copy (a term vertex with edges to entities and an installed lookup query)
would need a schema addition on the live graph; the in-memory table gives the same hits without it.

## Same-model A/B (Kaggle lightning, development only)

Local backend, 1 worker, full public set, same code except `R2_NGRAM_INDEX` (baseline = index off, which equals the
submitted v5 behaviour). Tokens are provider-reported. Scored on the 49 questions both arms completed; this model
is much weaker than the one used for the submission (baseline 41.8% here), so the numbers are context, not a
prediction for the submission model. Single run per arm.

| Metric | Baseline (index off) | Index on |
|---|---:|---:|
| Accuracy | 41.8 | 61.1 (+19.3) |
| Mean tokens / question | 36,996 | 44,939 (+21%) |
| Median tokens | 30,926 | 34,532 |
| Input / output tokens (total) | 1,782,079 / 30,729 | 2,172,930 / 29,058 |
| LLM calls / question | 5.20 | 6.33 |
| Tool steps / question | 3.82 | 5.35 |
| Status match | 23/49 | 32/49 |
| Empty text_search calls | 11/46 | 15/46 |
| Accuracy, gold answered (43) / not_in_corpus (4) / partial (2) | 40.0 / 75.0 / 13.6 | 64.5 / 50.0 / 9.1 |
| Statuses returned | answered 21, partial 15, not_in_corpus 13 | answered 35, partial 11, not_in_corpus 4 |

Notes and caveats:
- The baseline gives up on many questions (13 `not_in_corpus`); the index hints send the model to the right
  tools, which is where the accuracy comes from, at the price of about 21% more tokens and 1.5 more tool
  steps per question.
- Gold-`not_in_corpus` accuracy fell (75 to 50, 4 questions).
- r2-pub-004: the baseline never completed it; the served model's tool-call output failed to parse server-side
  (HTTP 500, "expected element type function but have parameter") on every retry. The index arm completed it, so
  the table uses the 49 common questions.
- Not measured: the index alone on the full set with the submission model (rate limits). On a 14-question
  subset with that model it gave +1.7 points and no token change, within noise.
