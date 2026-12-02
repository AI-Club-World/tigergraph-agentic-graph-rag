# Round-2 agent, live UI run (default switches)

Real Round-2 page (`Ask live`), run from the `origin/round-2` commit `d30a934` in a clean worktree, with the live API and TigerGraph (workspace active), default switches and the real environment (`R2_LLM_CACHE` off). One question at a time, each at 1440×900, device scale 1.

Each question has two screenshots: `-a-mid-search` (the in-progress panel with its live steps, taken about 2 s after Ask) and `-b-result` (the full page with the answer, metrics and trace). Results come from the run view the page polls (`GET /r2/ask/{run_id}`).

Provider and model are read from each LLM step in the trace; the step's own fields name what served it.

| # | Question | Status | Answer (short) | Tokens in | Tokens out | Latency (ms) | LLM calls | TigerGraph queries | Provider / model |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| 01-best-pub014 | List Kaori Icho's Olympic titles found in the corpus, with weight category and year. | answered | [{"weight_category": "Women's freestyle 63 kg", "year": 2004}, {"weight_category": "Women's freestyle 63 kg", "year": 2008}, {"weight_category": "Wome… | 6,253 | 506 | 6,200 | 2 | 1 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×2 |
| 02-average-pub008 | How many different countries won canoeing gold at Paris 2024 according to the corpus? Name them. | answered | 8 countries won canoeing gold at Paris 2024: AUS, CAN, CHN, CZE, FRA, GER, ITA, NZL. | 8,896 | 1,231 | 8,752 | 2 | 1 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×2 |
| 03-worst-pub028 | Who won the women's 4 × 100 metres relay at the 2028 Summer Olympics? | not_in_corpus | (none: not in corpus) | 73,405 | 2,168 | 21,430 | 7 | 7 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×7 |
| 04-highest-gold | who won highest gold? | answered | USA won the highest number of gold medals: 309 gold medals. | 81,926 | 2,714 | 30,873 | 4 | 5 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×4 |
| 05-second-silver | who won second highest silver? | partial | {"second_highest_silver_2024": {"noc": "CHN", "count": 25, "behind": {"noc": "USA", "count": 43}}, "note": "For the all-time silver tally by nation, U… | 227,359 | 7,474 | 77,865 | 7 | 2 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×7 |
| 06-topper-swimming | who is topper in swimming? | partial | Based on the swimming records available in the corpus (1988–2004 Summer Olympics), the top gold-medal winners are:  - Kristin Otto (GDR) — 4 gold meda… | 66,156 | 5,868 | 49,722 | 5 | 7 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×5 |
| 07-second-topper-running | who is second topper in running? | answered | Interpreting "running" as Olympic track running events and "topper" as most gold medals: Usain Bolt is first with 6 running golds (Men's 100 m: 2008, … | 39,013 | 6,239 | 78,478 | 4 | 6 | nvidia / nvidia/nemotron-3.5-super-vl-120b-a12b ×4 |

## Screenshots

- `docs/round-2/ui/live/01-best-pub014-a-mid-search.png`
- `docs/round-2/ui/live/01-best-pub014-b-result.png`
- `docs/round-2/ui/live/02-average-pub008-a-mid-search.png`
- `docs/round-2/ui/live/02-average-pub008-b-result.png`
- `docs/round-2/ui/live/03-worst-pub028-a-mid-search.png`
- `docs/round-2/ui/live/03-worst-pub028-b-result.jpg`
- `docs/round-2/ui/live/04-highest-gold-a-mid-search.png`
- `docs/round-2/ui/live/04-highest-gold-b-result.png`
- `docs/round-2/ui/live/05-second-silver-a-mid-search.png`
- `docs/round-2/ui/live/05-second-silver-b-result.jpg`
- `docs/round-2/ui/live/06-topper-swimming-a-mid-search.png`
- `docs/round-2/ui/live/06-topper-swimming-b-result.jpg`
- `docs/round-2/ui/live/07-second-topper-running-a-mid-search.png`
- `docs/round-2/ui/live/07-second-topper-running-b-result.jpg`

## Notes

- Status and answers are the agent's own output, shown unedited in the UI; the short column truncates long answers.
- `03-worst-pub028`: the corpus does not hold the 2028 Games, so `not_in_corpus` with no answer is the expected outcome.
- `05-second-silver` and `06-topper-swimming` returned `partial`; their answers list what was found and what is missing.
- Latency is the agent's own timing from the response. Wall-clock time in the browser was 8 s to 81 s per question, including the page's polling.
