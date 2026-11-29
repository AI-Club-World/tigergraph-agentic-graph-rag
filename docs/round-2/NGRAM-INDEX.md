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
