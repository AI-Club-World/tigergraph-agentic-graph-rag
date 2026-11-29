# Round 2 query catalogue

The agent reaches the graph through ten installed GSQL queries, one per tool. Each query is a file in
[`backend/src/ogr/graph/queries/`](../../backend/src/ogr/graph/queries/). The tool name the agent sees, the query
name, and the mapping between them are in [`backend/src/ogr/r2/graph_backend.py`](../../backend/src/ogr/r2/graph_backend.py)
(`QUERY_NAMES`). The tool descriptions the model reads are in [`backend/src/ogr/r2/tools.py`](../../backend/src/ogr/r2/tools.py).

Every query prints one `results` value. Parameters with a default may be omitted. Where a parameter is a
free-text field, the query matches it at a word boundary and case-insensitively. Rows are shaped into the
returned tuple fields listed below.

| Tool (agent sees) | Query | File |
|---|---|---|
| `find_events` | `r2_find_events` | [`r2_find_events.gsql`](../../backend/src/ogr/graph/queries/r2_find_events.gsql) |
| `medals_by_nation` | `r2_medals_by_nation` | [`r2_medals_by_nation.gsql`](../../backend/src/ogr/graph/queries/r2_medals_by_nation.gsql) |
| `event_series` | `r2_event_series` | [`r2_event_series.gsql`](../../backend/src/ogr/graph/queries/r2_event_series.gsql) |
| `athlete_medals` | `r2_athlete_medals` | [`r2_athlete_medals.gsql`](../../backend/src/ogr/graph/queries/r2_athlete_medals.gsql) |
| `repeat_winners` | `r2_repeat_winners` | [`r2_repeat_winners.gsql`](../../backend/src/ogr/graph/queries/r2_repeat_winners.gsql) |
| `entity_facts` | `r2_entity_facts` | [`r2_entity_facts.gsql`](../../backend/src/ogr/graph/queries/r2_entity_facts.gsql) |
| `find_entities` | `r2_find_entities` | [`r2_find_entities.gsql`](../../backend/src/ogr/graph/queries/r2_find_entities.gsql) |
| `source_records` | `r2_source_records` | [`r2_source_records.gsql`](../../backend/src/ogr/graph/queries/r2_source_records.gsql) |
| `text_search` | `r2_text_search` | [`r2_text_search.gsql`](../../backend/src/ogr/graph/queries/r2_text_search.gsql) |
| `read_document` | `r2_read_document` | [`r2_read_document.gsql`](../../backend/src/ogr/graph/queries/r2_read_document.gsql) |

Two tools do no graph work: `rank_rows` sorts the rows of an earlier result locally, and `finish` ends the agent's turn.
The graph types each query reads are described in [`GRAPH-SCHEMA.md`](GRAPH-SCHEMA.md).

---

### `r2_find_events`

**Purpose.** The events that match, one row each, with medallists, NOCs, venue and date. Matches the event name or
the page title at a word boundary.

**Parameters.** `sport` STRING `""` (case-insensitive; an exact name wins, otherwise either name may contain the other) · `year` INT `0` (0 = any Games) · `season` STRING `""`
(`Summer`, `Winter`, or any) · `event_contains` STRING `""`.

**Returns** (`EventRow`). `event_id`, `doc_id`, `title`, `event_name`, `sport`, `games`, `year`, `season`, `date_text`,
`venue`, `competitors`, `nations`, `medallists` (one string, `medal<TAB>name<TAB>noc<TAB>place` per line), `synthetic`
(true when the event page has no URL).

**Uses.** `OlympicEvent`, `Document` (via `OG_DESCRIBES`), `Sport`, `Games`, `Venue`, `Athlete` (via `WON`).

---

### `r2_medals_by_nation`

**Purpose.** Medal counts per NOC, highest first. A medal counts once per (event, medal kind, place), so a relay team
is one medal and two bronzes in one event are two.

**Parameters.** `sport` STRING `""` · `year` INT `0` · `season` STRING `""` · `medal` STRING `""` (`gold`, `silver`,
`bronze`, or all three).

**Returns** (`NationRow`). `noc`, `medal_count`, `events` (one `title<TAB>doc_id` line per event behind the count).

**Uses.** `OlympicEvent`, `Document`, `Sport`, `Games`, `Athlete` (via `WON`).

---

### `r2_event_series`

**Purpose.** Every edition of one event across Games, one row each, for change over time. `rank` marks how well the
row matches the requested name (2 = event name equals it, 1 = page title ends with it, 0 = looser match), so the
caller can keep the best row per edition.

**Parameters.** `event_contains` STRING (required) · `sport` STRING `""` · `season` STRING `""`.

**Returns** (`SeriesRow`). `year`, `season`, `event_id`, `title`, `doc_id`, `event_name`, `nations`, `competitors`,
`rank`, `medallists` (gold medallists, one line each).

The max and min over editions are computed in the Python layer (`graph_backend.series_extremes`), not in the query.

**Uses.** `OlympicEvent`, `Document`, `Sport`, `Games`, `Athlete` (via `reverse_WON`).

---

### `r2_athlete_medals`

**Purpose.** Every medal of one athlete. An exact `athlete_id` wins; with none, ids that contain the text at a word
boundary are used, so `biles` finds `simone biles`.

**Parameters.** `name` STRING (required, normalised by the caller: lower case, accents and punctuation removed).

**Returns** (`MedalRow`). `athlete`, `athlete_id`, `medal`, `noc`, `title`, `event_name`, `sport`, `year`, `doc_id`.

**Uses.** `Athlete`, `WON`, `OlympicEvent`, `Document`, `Sport`, `Games`.

---

### `r2_repeat_winners`

**Purpose.** Athletes who won the same medal in the same event (same sport, same `event_key`) at two or more Games.
Two passes over `WON`: the first collects the years per group, the second prints one row per edition of each group
with two or more.

**Parameters.** `sport` STRING `""` · `medal` STRING `"gold"` (`""` for any) · `season` STRING `""`.

**Returns** (`WinRow`). `athlete`, `athlete_id`, `event_name`, `event_key`, `sport`, `medal`, `year`, `doc_id`. The caller
folds these into one row per athlete and event with `years` and `doc_ids` lists.

**Uses.** `Athlete`, `WON` (`event_key` is the normalised event part of the page title, stable across editions),
`OlympicEvent`, `Document`, `Sport`, `Games`.

---

### `r2_entity_facts`

**Purpose.** The infobox facts of non-Olympic entities (films, office holders, people) whose name contains the text.
Each infobox key is one `Claim`; numbered keys such as `predecessor1` are kept.

**Parameters.** `name_contains` STRING (required) · `entity_type` STRING `""`.

**Returns** (`EntityRow`). `entity_id`, `name`, `entity_type`, `doc_id`, `facts`. Facts are one line each,
`predicate<TAB>value<TAB>has_num<TAB>value_num<TAB>note`.

**Uses.** `Entity`, `Claim` (via `reverse_ABOUT`).

---

### `r2_find_entities`

**Purpose.** Entities that have a fact whose key is `predicate` and whose value contains the text, returned with all
their facts. For example, films whose director is a given person.

**Parameters.** `entity_type` STRING `""` · `predicate` STRING `""` (empty = any key) · `value_contains` STRING `""` ·
`predicate_variants` SET<STRING>, filled by the caller with the key and its numbered forms (`director`, `director1`
… `director20`), because GSQL cannot strip the digits itself.

**Returns** (`EntityRow`). `name`, `doc_id`, `entity_id`, `entity_type`, `facts` (same line format as
`r2_entity_facts`). At most 200 entities, sorted by name then `doc_id`.

**Uses.** `Entity`, `Claim` (via `reverse_ABOUT`).

---

### `r2_source_records`

**Purpose.** The dated source records about an event: scoreboards, notices, schedules, bulletins, news and emails.
A record counts as about an event when a `REPORTS_ON` edge links them. With no year, a record whose own title or text
contains the phrase also counts, so an unlinked record is still found. With neither filter, every record is returned.

**Parameters.** `event_contains` STRING `""` · `year` INT `0`.

**Returns** (`RecordRow`). `doc_id`, `title`, `source_name`, `authority` (`official`, `operational`, `secondary`,
`unreliable`), `published_at` (ISO 8601 with offset), `published_text` (as written), `text`, `events` (doc_ids of linked
events, one per line). The caller sorts by instant, because the offsets differ and a string sort is not time order.

**Uses.** `SourceRecord`, `REPORTS_ON`, `OlympicEvent`, `Document`, `Games`.

---

### `r2_text_search`

**Purpose.** Chunks of article text, best match first. Each term is reduced to lower-case words (stop words dropped, at most
six terms); a term matches a chunk when all its words occur in it, in any order. A chunk is returned when at least one term
matches and is ranked by terms matched, then words matched, then document and chunk order. A literal `%` or `_` in a word
acts as a wildcard (`LIKE`).

**Parameters.** `t1`..`t6` STRING (word groups built from the tool's `terms`; unused groups empty) · `max_rows` INT `10` (the tool's `limit`; `LIMIT` is a GSQL keyword).

**Returns** (`HitRow`). `doc_id`, `seq`, `title`, `chunk_id`, `text` (the whole chunk; the caller trims it).

**Uses.** `Chunk`, `Document` (via `HAS_CHUNK`).

---

### `r2_read_document`

**Purpose.** The chunks of one document in reading order. The character budget and the removal of the overlap
between neighbouring chunks are applied by the caller, so the live and local backends return the same text.

**Parameters.** `doc_id` STRING (required).

**Returns** (`ChunkRow`). `doc_id`, `title`, `chunk_id`, `seq`, `text`.

**Uses.** `Document`, `Chunk` (via `HAS_CHUNK`).

---

### Keeping this catalogue true

The source of truth is the query files and `QUERY_NAMES`. If a query gains or loses a parameter, change its
entry here in the same commit. The parity test (`backend/scripts/r2_parity.py`) runs each tool against both the live
graph and the local copy, so a change that breaks a query's output shows up there.
