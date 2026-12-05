# Direct route experiment (R2_DIRECT_ROUTE), public set only

Flag off by default; the submission path is unchanged (golden prompt and tool-spec tests pass). Not adopted.

## What was run
3 runs with `R2_DIRECT_ROUTE=1` against 3 control runs at the default, all six started together on the public set
(`tools/direct_route_eval.sh`, first version), live TigerGraph, default provider order (NVIDIA first).

**Confound, stated plainly:** with six runs in parallel NVIDIA hit its rate limit and calls failed over to Gemini
(control 37% of LLM calls, flag-on 68%). The two arms therefore did not run on the same model. A second attempt
pinned to NVIDIA (`LLM_PROVIDER_ORDER=nvidia`, one pair at a time) was stopped: NVIDIA returned 429 after retries
on a large share of questions (26 failed records in 51 answers), so the records were not usable and the quota is
shared with another experiment. A clean same-model comparison needs a quieter provider window.

## Results of the mixed run (3 against 3, paired per qid, bootstrap over qids)
| | control | flag on |
|---|---:|---:|
| accuracy mean (own scorer) | 92.7% | 87.6% |
| tokens per question, mean / p50 / p95 | 20,354 / 16,611 / 48,769 | 21,650 / 18,177 / 50,705 |
| latency per question, mean / p50 / p95 (s) | 16.4 / 13.4 / 28.8 | 23.1 / 17.6 / 50.4 |

Paired accuracy difference (flag on minus control): -5.2 points, 95% CI -10.0 to -1.2. Tokens were not lower.

Routing (150 flag-on question runs): 43 direct (29%), 16 direct tried then escalated, 91 router chose the agent
(61%). The router call is a pure extra cost on those 91 (about 0.8k tokens plus a call).

| route taken | n | score flag on | score control (same qids) | tokens flag on | tokens control |
|---|---:|---:|---:|---:|---:|
| direct | 43 | 0.916 | 0.967 | 4,082 | 9,468 |
| direct, then escalated | 16 | 0.958 | 0.946 | 15,160 | 12,478 |
| router chose the agent | 91 | 0.843 | 0.905 | 31,092 | 26,883 |

Where the route works it saves tokens (4.1k against 9.5k for the same questions, -57%) at about 5 points of
accuracy on those questions (r2-pub-003: 0.79 against 1.00; r2-pub-016: 0.57 against 0.86, a single lookup that
returned all rows but the compact answer call answered less completely). Questions r2-pub-040 to 050
(conflict, temporal): all 33 runs went to the agent (the router sent them there, as intended); mean score 0.801
against 0.802 for control, so no loss there. The "router chose the agent" group scores lower in the mixed run
(0.843 against 0.905, for example r2-pub-026 and r2-pub-032) but those runs went through the same loop as the
control; most of that gap is the Gemini share (68% against 37%) and run-to-run noise, not the route.

Provider-pure stratum (questions whose every LLM step was NVIDIA, at least 2 of 3 runs in both arms, 22 qids):
score -3.4 points (CI -7.1 to -0.2), tokens -3,027 per question (CI -5.0k to -1.0k). Small and selected, so
indicative only.

## Verdict
Adoption bar (accuracy CI lower bound at least about -1 point and clearly lower tokens): **not met.** The direct
path itself is cheap but loses a few points, and with a model that routes most questions to the agent the router
call adds cost to the majority; there was no net token saving in this run. Reasons seen in traces: the compact
answer call can run out of its output budget on a reasoning model (one escalation came from "no answer" after
4,096 output tokens), and it answers lists less completely than the full loop.

## Representative traces (mixed run)
### Direct hit: r2-pub-003 status=answered tokens=4601+1480 latency=9.1s
- 1 route tokens=787+164 nvidia 
- 2 find_events query=r2_find_events params={"sport": "wrestling", "year": 2024, "season": "Summer", "event_contains": ""} rows=18  
- 3 direct_answer tokens=3814+1316 nvidia 
- 4 direct_route  stop_reason=direct_route: find_events then one answer call

### Escalation: r2-pub-004 status=answered tokens=10973+5147 latency=55.8s
- 1 route tokens=809+301 nvidia 
- 2 event_series query=r2_event_series params={"event_contains": "10 metre air rifle", "sport": "Shooting", "season": "Summer"} rows=10  
- 3 direct_answer tokens=1875+4096 nvidia 
- 4 direct_route  escalated to the full agent: direct answer no answer
- 5 llm_step tokens=3812+333 nvidia 
- 6 find_events query=r2_find_events params={"sport": "Shooting", "year": 2012, "season": "Summer", "event_contains": "women's 10 metre air rifle"} rows=1  
- 7 find_events query=r2_find_events params={"sport": "Shooting", "year": 2024, "season": "Summer", "event_contains": "women's 10 metre air rifle"} rows=1  
- 8 find_events query=r2_find_events params={"sport": "Shooting", "year": 2028, "season": "Summer", "event_contains": "women's 10 metre air rifle"} rows=1  
- 9 llm_step tokens=4477+417 nvidia 

### Conflict question (router chose the agent): r2-pub-041 status=answered tokens=21645+1532 latency=15.4s
- 1 route tokens=608+83 gemini 
- 2 direct_route  router chose the full agent
- 3 plan tokens=2319+151 gemini 
- 4 text_search query=r2_text_search params={"t1": ["bouchardy"], "t2": ["jury"], "t3": ["blog"], "t4": [], "t5": [], "t6": [], "max_rows": 10} rows=10  
- 5 athlete_medals query=r2_athlete_medals params={"name": "bouchardy"} rows=0  
- 6 source_records query=r2_source_records params={"event_contains": "bouchardy", "year": 0} rows=3  
- 7 llm_step tokens=6643+140 gemini 
- 8 source_records query=r2_source_records params={"event_contains": "100 metres", "year": 2028} rows=3  
- 9 find_events query=r2_find_events params={"sport": "", "year": 2028, "season": "", "event_contains": "100 metres"} rows=2  
- 10 text_search query=r2_text_search params={"t1": ["bondarchuk"], "t2": [], "t3": [], "t4": [], "t5": [], "t6": [], "max_rows": 10} rows=10  
- 11 llm_step tokens=12075+1158 gemini 

