# Source resolution in the graph (additive layer)

Source conflicts (official against secondary, superseded figures, as-of dates) are resolved when the
graph is built, from generic dataset fields only: the authority class of the source line, the
publication time, an explicit "effective <date>" when the text has one, and the event link. No question
wording is used. Code: `backend/src/ogr/r2/resolution.py`; loader `load_r2_sources` in `r2/build.py`;
live graph: `backend/scripts/r2_add_sources.py` (additive only).

## What is written

| Item | Count | Notes |
|---|---|---|
| Source vertices (existing type, reused) | 37 | one per publisher (a trailing "(signed ...)" qualifier is dropped), class = best class of its records |
| Document -FROM_SOURCE-> Source (existing edge, reused) | 39 | one per source record |
| SourceRecord -RECORD_SUPERSEDES-> SourceRecord (new edge) | 20 | `reason` authority / effective_date / both, `field`, `effective_from` |
| SourceRecord -RECORD_CONTRADICTS- SourceRecord (new, undirected) | 2 | rival records, neither supersedes the other |

`SUPERSEDES` and `CONTRADICTS` already exist as Claim-to-Claim edges, so the record-level edges have their own
names. A pair of records about one event that state different values of one field (venue, start
time, head count of one population, duration, podium, nationality) gets an edge: different classes, the higher
authority wins (`both` when it is also effective later); same official or operational class, the later
effective time wins; otherwise they contradict. `as_of` is applied at query time: a record, or an
edge whose winner, takes effect after it does not count.

## Live graph: counts before and after

Only the rows below changed; every other vertex and edge count is identical (Document 3530,
OlympicEvent 2727, Athlete 8041, WON 10763, SourceRecord 39, REPORTS_ON 48, Entity 747, Claim 12856,
Chunk 18811, Claim-level SUPERSEDES / CONTRADICTS 0).

| Type | Before | After |
|---|---|---|
| Source | 0 | 37 |
| FROM_SOURCE (and reverse) | 0 | 39 |
| RECORD_SUPERSEDES (and reverse) | 0 (type absent) | 20 |
| RECORD_CONTRADICTS | 0 (type absent) | 2 |

The step added two edge types by a schema change job and one installed query, `r2_event_resolution`; the ten
`r2_*` queries were neither dropped nor reinstalled. `r2_parity.py`: 42/42 identical (the 34 earlier cases plus 8
for the new query).

## Tool

`resolve_source_records(event_contains, year, as_of)` exists behind `R2_SOURCE_RESOLUTION` (default off). It
returns the record that stands, in full, then every other record as a header (doc_id, authority, published_at,
effective_at, superseded_by, contradicts, `after_as_of`, 200-character excerpt).

## What it returns for the public source-disagreement questions

Read from the public questions' expected data only (no model run).

| Question | Call | Resolved record | Others |
|---|---|---|---|
| pub-044 (final venue as of 2 July 2028) | event "omnium", as_of 2028-07-02 | SYN-LA28-S030 (official, supersedes S037 and S005) | S037 superseded by S030; S005 superseded by S030; S032, S010, S006 not in effect yet (after_as_of) |
| pub-045 (registered against competed) | event "10 metre air pistol" | SYN-LA28-S004 (official certificate, supersedes S014 and S024) | S039 (registration snapshot) stands, different population; S014 and S024 superseded by S004 |
| pub-047 (newsletter 42 against 40) | same call | SYN-LA28-S004 | S024 (newsletter) superseded by S004, authority |
| pub-048 (equipment stoppage) | event "women's individual", year 2028 | SYN-LA28-S028 (operational log, no verified duration) | S003 and S027 contradict each other (14 against 11 minutes), none supersedes the other |

For pub-045 and pub-047 the event article (SYN-LA28-075) is not a source record, so it is read with `read_document`.

## Token size

On these four calls the result is 2078 estimated tokens against 2290 for `source_records` (about 9 percent
smaller). The corpus records are short (most under 300 characters), so the 200-character headers save
little; the saving grows with record length. The aim is fewer wrong comparisons, not fewer tokens.
