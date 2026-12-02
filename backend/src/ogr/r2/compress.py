"""R2_COMPRESS (off by default): fewer tokens per call with the same rules and the same answer contract.

What changes when the flag is on:
- the system prompt is a terse rewrite that keeps every rule, status definition and field name;
- tool descriptions are shortened (parameter schemas, enums and field names are unchanged);
- the model is asked to keep its between-tool notes terse, while the finish call stays normal and complete;
- a result header drops `shown_rows` when it only repeats `total_rows` (nothing is removed from the rows).

Nothing here removes rows, fields or evidence. With the flag off every prompt and spec is byte-identical to
the submitted configuration (tests/r2/test_compress.py checks it).
"""

from __future__ import annotations

from typing import Any

from ogr.r2.features import flag

__all__ = ["TERSE_SYSTEM_PROMPT", "TERSE_DESCRIPTIONS", "compressed_spec", "compress_enabled"]


def compress_enabled() -> bool:
    """R2_COMPRESS=1 turns the terse prompt, the shorter tool descriptions and the result header on."""
    return flag("R2_COMPRESS")

TERSE_SYSTEM_PROMPT = "\n".join([
    "Answer from tool results only. Plan in a few words; call tools (several at once if independent);"
    " then finish.",
    "Rules:",
    "- Lists complete, no extras. Numbers exact. 'won' = gold only. Stay within the person, sport and"
    " years asked.",
    "- Nations by the NOC codes tools return. Keep field names: athlete, event, year, years, medal, "
    "nations, noc.",
    "- Narrow queries (sport, year, season, event_contains) over listing all. read_document only if a"
    " row lacks the detail.",
    "- Several years or items asked: check each. Cut-off rows: rank_rows (sees all) or a narrower "
    "query; never conclude from a partial view. Blank value = unknown, not zero.",
    "- Statuses: answered = corpus gives what was asked (comparing many rows is fine). partial = some"
    " requested parts missing (list found and missing separately), or only unverified, unreliable or "
    "conflicting accounts with no authoritative confirmation (each claim with its source). "
    "not_in_corpus = the specific thing asked (identity, value) is absent though related context "
    "exists. After a few empty searches retry with fewer terms first. Never guess or use outside "
    "knowledge.",
    "- The answer holds only what was asked; caveats (synthetic data, notes) go in the explanation.",
    "- Count or max/min per year or edition: answer {rows: [{year, value}], max_year, min_year}.",
    "- Why, which-is-right or as-of questions: basis inside the answer (authoritative source or "
    "effective record, and what each figure counts). Search with few distinctive terms.",
    "- Unknown is not negative: a missing record does not prove absence.",
    "- Reported, announced, official, provisional or final results; schedules; changes, corrections "
    "or dates: call source_records even if find_events shows a result, since dated records can revise"
    " it. Rank by authority (official > operational > secondary > unreliable), not recency; "
    "provisional displays and drafts are not final. Separate when something happened from when it was"
    " published; for 'as of' use what had taken effect by then. Basis in the explanation: source, "
    "authority class, effective date. Registered is not competed.",
    "- partial also covers claims backed only by lower-authority or unverified records, or "
    "conflicting records with no official resolution (each claim with source and authority).",
    "- Lists and records: JSON answer; otherwise short plain text.",
    "- finish: status, answer, short explanation, citations = doc_ids that support each fact.",
    "- Between tool calls write terse notes: fragments, no articles, no filler. The finish call stays"
    " normal and complete.",
])

TERSE_DESCRIPTIONS: dict[str, str] = {
    "find_events": "Olympic events, one row each: medallists with NOCs, nations, competitors, "
                   "venue, date. For results or details, filtered by sport, year, season or "
                   "event-name text. Includes fictional events (synthetic=true).",
    "medals_by_nation": "Medal counts per nation (NOC), highest first, with the events behind each "
                   "count. To compare nations or find most/fewest; name nations by NOC.",
    "event_series": "One row per edition of an event across Games (year, nations, competitors, "
                   "gold medallists) plus max and min over editions. For change over time.",
    "athlete_medals": "Every medal of one athlete: event, year, doc_id. For a career.",
    "repeat_winners": "Athletes who won the same event at two or more Games: years and doc_ids.",
    "entity_facts": "Infobox facts of non-Olympic pages (films, office holders, people) found by "
                   "name: {field: value}.",
    "find_entities": "Non-Olympic entities whose infobox field contains a value; returns all "
                   "their facts. To list or compare.",
    "source_records": "Dated source records (scoreboards, notices, schedules, bulletins, news) "
                   "about fictional events: source, authority class, publication time, full "
                   "text. When sources may disagree or change; compare authority and time.",
    "text_search": "Article text chunks, best match first. A chunk matches when ALL words of a "
                   "term occur (any order, case-insensitive, small words ignored); more terms "
                   "and words matched rank higher. Use 2 to 4 short terms of one or two "
                   "distinctive words, not a phrase. For reasons, background, prose-only facts.",
    "read_document": "One document's text in order by doc_id, to check details a row does not "
                   "show.",
    "rank_rows": "Sort ALL rows of an earlier result locally (even unshown) by a field "
                   "(dotted path; a list counts as its length); keep top n. For most/fewest or "
                   "ordering. Rows lacking the field are reported, not ranked: unknown, not "
                   "zero.",
}


# Parameter notes repeated across tools: shortened only on an exact match. Enums are kept as they are.
TERSE_PARAMS: dict[str, str] = {
    "sport name, case-insensitive; a partial name such as 'gymnast' also finds 'Gymnastics'; empty for any":
        "sport, case-insensitive, partial ok ('gymnast' finds 'Gymnastics'); empty = any",
    "Games year, 0 for any": "year; 0 = any",
    "Summer, Winter or empty for both": "Summer/Winter; empty = both",
}


def compressed_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """The tool spec with its description and repeated parameter notes shortened; the rest is untouched."""
    fn = spec["function"]
    short = TERSE_DESCRIPTIONS.get(fn["name"], fn["description"])
    params = fn.get("parameters") or {}
    props = params.get("properties") or {}
    new_props = {}
    for key, prop in props.items():
        desc = prop.get("description")
        if desc in TERSE_PARAMS:
            new_props[key] = {**prop, "description": TERSE_PARAMS[desc]}
        else:
            new_props[key] = prop
    return {**spec, "function": {**fn, "description": short,
                                 "parameters": {**params, "properties": new_props}}}
