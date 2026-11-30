# Round 2 graph schema

The graph `OlympicGraphRAG` holds the corpus as typed vertices and edges. Counts below are the ones the
submitted build recorded in [`submission/round-2/graph_counts.json`](../../submission/round-2/graph_counts.json)
(a clean build of [`docs/round-2/data/corpus.jsonl`](data/corpus.jsonl) on the submission commit).

The schema is installed in three steps, each in a file under `backend/src/ogr/graph/`:

| File | What it adds |
|---|---|
| `schema.gsql` | The base graph: documents, chunks, Olympic events, games, sports, venues, and the optional embedding types. Drops and recreates the graph on each build. |
| `schema_round2.gsql` | The fact layer: `Claim`, `Entity`, `Source`, `Dataset` and their edges (`ASSERTS`, `ABOUT`, `SUPERSEDES`, `CONTRADICTS`, and so on). |
| `schema_r2_answer.gsql` | The answer layer: `Athlete`, `WON`, `SourceRecord`, `REPORTS_ON`. |

## Diagram

Vertex types are boxes with their counts. Edge labels give the edge type and its count. Edges with a zero count
are shown dashed, because the schema defines them but the corpus produced no rows for them.

```mermaid
flowchart LR
  Document["Document<br/>3,530"]
  Chunk["Chunk<br/>18,811"]
  Event["OlympicEvent<br/>2,727"]
  Games["Games<br/>24"]
  Sport["Sport<br/>48"]
  Venue["Venue<br/>398"]
  Athlete["Athlete<br/>8,041"]
  SourceRecord["SourceRecord<br/>39"]
  Claim["Claim<br/>12,856"]
  Entity["Entity<br/>747"]
  Source["Source<br/>0"]
  Dataset["Dataset<br/>0"]

  Document -- "HAS_CHUNK 18,811" --> Chunk
  Document -- "OG_DESCRIBES 2,727" --> Event
  Document -- "ASSERTS 12,856" --> Claim
  Event -- "AT_GAMES 2,727" --> Games
  Event -- "IN_SPORT 2,727" --> Sport
  Event -- "HELD_AT 2,612" --> Venue
  Event -- "NEXT_EDITION / PREV_EDITION 1,497 / 1,499" --> Event
  Athlete -- "WON 10,763" --> Event
  SourceRecord -- "REPORTS_ON 48" --> Event
  Claim -- "ABOUT 12,856 (to Event or Entity)" --> Event
  Claim -- "ABOUT (to Entity)" --> Entity
  Claim -. "SUPERSEDES 0" .-> Claim
  Claim -. "CONTRADICTS 0" .- Claim
  Document -. "FROM_SOURCE 0" .-> Source
  Document -. "IN_DATASET 0" .-> Dataset
```

The Round-1 embedding types (`Embedding_BGELarge`, `Embedding_EmbeddingGemma`, `Embedding_GteLarge`, `Embedding_Mxbai`,
`Embedding_Qwen`) exist in the schema with zero rows in this build, and are left out of the diagram.

## Vertex types

| Type | Primary id | Main attributes | Count |
|---|---|---|---:|
| `Document` | `doc_id` | `title`, `url`, `infobox_type`, `approx_tokens`, `wikipedia_pageid` | 3,530 |
| `Chunk` | `chunk_id` | `doc_id`, `text`, `seq`, `token_count` | 18,811 |
| `OlympicEvent` | `event_id` | `event_name`, `competitors`, `nations`, `date_text`, `date_year`, `gold`, `silver`, `bronze`, `gold_noc`, `win_value`, `parse_confidence` | 2,727 |
| `Games` | `games_id` | `year`, `season` | 24 |
| `Sport` | `sport_name` | | 48 |
| `Venue` | `venue_name` | | 398 |
| `Athlete` | `athlete_id` (normalised name) | `name` | 8,041 |
| `SourceRecord` | `doc_id` | `title`, `source_name`, `authority`, `published_at`, `published_text`, `text` | 39 |
| `Claim` | `claim_id` | `doc_id`, `subject_id`, `subject_name`, `predicate`, `value_text`, `value_num`, `has_num`, `valid_from`, `valid_to`, `observed_at`, `source_id`, `extraction_conf`, `hedged`, `revision`, `value_note` | 12,856 |
| `Entity` | `entity_id` | `name`, `entity_type` | 747 |
| `Source` | `source_id` | `name`, `source_class`, `reliability_prior`, `reliability_est` | 0 |
| `Dataset` | `dataset_id` | `title`, `adapter` | 0 |
| `Embedding_*` (five types) | `chunk_id` | vector `emb` | 0 each |

## Edge types

Some directed edge types also have a `reverse_` edge (for example `reverse_WON`, `reverse_OG_DESCRIBES`, `reverse_ABOUT`); the query files use it to walk from the target back to the source. Edges without one are walked forward only.

| Edge | From → to | Attributes | Count |
|---|---|---|---:|
| `OG_DESCRIBES` | `Document` → `OlympicEvent` | | 2,727 |
| `AT_GAMES` | `OlympicEvent` → `Games` | | 2,727 |
| `IN_SPORT` | `OlympicEvent` → `Sport` | | 2,727 |
| `HELD_AT` | `OlympicEvent` → `Venue` | `date_text` | 2,612 |
| `NEXT_EDITION` / `PREV_EDITION` | `OlympicEvent` → `OlympicEvent` | | 1,497 / 1,499 |
| `HAS_CHUNK` | `Document` → `Chunk` | | 18,811 |
| `WON` | `Athlete` → `OlympicEvent` | `medal`, `noc`, `place`, `event_key`, `athlete_name` | 10,763 |
| `REPORTS_ON` | `SourceRecord` → `OlympicEvent` | `score` | 48 |
| `ASSERTS` | `Document` → `Claim` | | 12,856 |
| `ABOUT` | `Claim` → `OlympicEvent` or `Entity` | | 12,856 (both targets together) |
| `SUPERSEDES` | `Claim` → `Claim` | `reason` | 0 |
| `CONTRADICTS` | `Claim` – `Claim` (undirected) | `reason` | 0 |
| `IN_DATASET` | `Document`, `Chunk`, `Claim`, `Source`, `Entity` → `Dataset` | | 0 |
| `FROM_SOURCE` | `Document` → `Source` | | 0 |
| `HAS_EMBEDDING` | `Chunk` → `Embedding_*` | | 0 |

NEXT_EDITION (1,497) and PREV_EDITION (1,499) are counted separately: each edge comes from the event's own `next` or `prev` infobox year and exists only when that year resolves to another event of the same sport and event name (`backend/src/ogr/ingest/load.py`), so the two counts differ by the events that resolve in one direction only.

## Reading the counts

- **`WON` has one row per medal.** A relay team is one medal; two bronzes in one event are two rows. `place` (1 to 3)
  keeps them apart. The graph holds 10,763 `WON` edges, one fewer than the 10,764 rows in the source, because one row merges
  with another (`WON` has no edge discriminator).
- **`ABOUT` is one count.** The file does not split the 12,856 `ABOUT` edges between `OlympicEvent` and `Entity`.
- **`Athlete` names.** `athlete_id` is the normalised name (lower case, accents and punctuation removed). The name as
  an event's page writes it is kept on the `WON` edge (`athlete_name`), because spellings differ across editions.
- **`SourceRecord` is a separate evidence type.** The 39 records are dated source texts about the fictional 2028 events.
  They link to events only through `REPORTS_ON` (48 links). A record can also be found by text when no link exists.
- **Zero-count types.** `Source`, `Dataset`, `SUPERSEDES`, `CONTRADICTS`, `IN_DATASET`, `FROM_SOURCE`, `HAS_EMBEDDING`
  and the embedding types are defined but empty in this build. The Round-2 queries do not depend on them.

The query that reads each of these types is listed in [`QUERY-CATALOGUE.md`](QUERY-CATALOGUE.md).
