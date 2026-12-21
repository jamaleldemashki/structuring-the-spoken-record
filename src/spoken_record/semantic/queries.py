"""Competency questions: SPARQL over the export, compared with answers computed from graph.json.

Each question (ontology/queries/cqNN-*.rq) is asked of the whole archive, not of one example, so
the comparison covers every entity, assertion and passage the question touches. The reference
answer is computed here from graph.json and the build's settings, without the RDF: if the export
lost an identifier, a membership or a piece of evidence, the two answers differ. The questions use
the vocabulary of the philosophy domain profile (Concept, Person, Work, student_of, the era
facet); another domain writes its own.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from time import perf_counter

QUERIES = Path(__file__).parent / "ontology" / "queries"
XSD_INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def references(source) -> dict[str, set[tuple]]:
    """The answer to each question, from graph.json."""
    from spoken_record.contextual import qualify, summarize
    from spoken_record.web_export import co_discussed_edges, only_in_boilerplate

    graph = source.graph
    episode_of = {p["id"]: p["episode_id"] for p in graph["passages"]}
    era = {e["id"]: (e.get("facets") or {}).get(source.web.site.era_facet) for e in graph["episodes"]}
    types = {n["id"]: n["type"] for n in graph["nodes"]}
    # The relations the archive states: NLI supported them and the checks after the merge did not
    # withhold them (a build before Phase 4 has no checks).
    supported = [r for r in graph["relations"] if r["decision"] == "supported" and r.get("status") != "withheld"]
    pieces = {r["id"]: [e for e in r["evidence"] if e["nli"] == "supported"] for r in supported}
    from spoken_record.adapters.base import stable_id
    claims_ = [c for c in graph.get("claims", []) if c["source"]["entity"] or c["source"]["kind"] == "narrator"]
    between_ideas = [(stable_id("ra", c["id"], rel["predicate"]), c, rel) for c in claims_
                     if (rel := c["concept_relation"]) and rel["subject"] and rel["object"]
                     and rel["decision"] == "supported" and rel["status"] != "withheld"]
    out: dict[str, set[tuple]] = {}

    out["cq01"] = {(n["id"], episode_of[m["passage_id"]]) for n in graph["nodes"] if n["type"] == "Concept" for m in n["mentions"]}
    out["cq02"] = {(r["id"], e["passage_id"]) for r in supported for e in pieces[r["id"]]} | {
        (ident, c["passage_id"]) for ident, c, _ in between_ideas}
    out["cq03"] = {(r["source"], r["target"]) for r in supported if r["predicate"] == "student_of"
                   and types[r["source"]] == types[r["target"]] == "Person"}
    out["cq04"] = ({(r["source"], r["target"]) for r in supported if r["predicate"] == "authored"
                    and types[r["source"]] == "Person" and types[r["target"]] == "Work"}
                   | {(r["target"], r["source"]) for r in supported if r["predicate"] == "attributed_to"
                      and types[r["target"]] == "Person" and types[r["source"]] == "Work"})
    visible = [n for n in graph["nodes"] if not only_in_boilerplate(n)]
    shown = {n["id"] for n in visible if not n.get("generic")}
    related = {frozenset((r["source"], r["target"])) for r in supported} | {
        frozenset((rel["subject"], rel["object"])) for _, _, rel in between_ideas}
    out["cq05"] = {(e["id"],) for e in co_discussed_edges(graph["co_occurrence"], types, source.web, shown)
                   if qualify(summarize(e["evidence"], e.get("gaps"), episode_of), source.web.contextual) != "weak"
                   and frozenset((e["source"], e["target"])) not in related}
    eras = defaultdict(set)
    for n in graph["nodes"]:
        if n["type"] == "Concept":
            for m in n["mentions"]:
                if era[episode_of[m["passage_id"]]] is not None:
                    eras[n["id"]].add(era[episode_of[m["passage_id"]]])
    out["cq06"] = {(ce, len(values)) for ce, values in eras.items() if len(values) >= 2}
    out["cq07"] = {(n["id"],) for n in graph["nodes"] if n["resolution_status"] == "unresolved"}
    out["cq08"] = {(r["id"],) for r in supported if not any(e["subject_kind"] == e["object_kind"] == "mention" for e in pieces[r["id"]])}
    out["cq09"] = {(r["id"], len(episodes)) for r in supported
                   if len(episodes := {episode_of[e["passage_id"]] for e in pieces[r["id"]]}) >= 2}
    out["cq10"] = {(r["source"], r["target"]) for r in graph["related"]}
    non_assertive = set((graph.get("provenance") or {}).get("non_assertive", []))
    stating = [c for c in claims_ if c["source"]["entity"] and c["function"] not in non_assertive]
    out["cq11"] = {(c["source"]["entity"], c["id"], camel(c["family"]), camel(c["stance"])) for c in stating}
    out["cq12"] = {(c["source"]["entity"], camel(c["stance"]), (c["other"] or {}).get("entity") or "", c["id"])
                   for c in stating if c["family"] == "proposition_stance"}
    return out


def camel(value: str) -> str:
    from spoken_record.semantic.rdf import camel as term
    return term(value)


def local(value: str) -> str:
    """The record id or term at the end of an IRI; literals as they are."""
    return value.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def answer(store, path: Path, base: str) -> tuple[set[tuple], float]:
    query = path.read_text().replace("%BASE%", base)
    started = perf_counter()
    rows = store.query(query)
    names = [v.value for v in rows.variables]
    found = set()
    for row in rows:
        values = []
        for name in names:
            term = row[name]
            if term is None:
                values.append("")
            elif getattr(term, "datatype", None) is not None and term.datatype.value == XSD_INTEGER:
                values.append(int(term.value))
            else:
                values.append(local(term.value))
        found.add(tuple(values))
    return found, round(perf_counter() - started, 3)


def run(store, source, base: str) -> list[dict]:
    expected = references(source)
    results = []
    for path in sorted(QUERIES.glob("cq*.rq")):
        key = path.name[:4]
        found, seconds = answer(store, path, base)
        want = expected[key]
        results.append({"question": path.stem, "rows": len(found), "expected_rows": len(want), "same": found == want,
                        "only_in_rdf": sorted(map(str, found - want))[:3], "only_in_graph": sorted(map(str, want - found))[:3],
                        "seconds": seconds, "question_text": path.read_text().splitlines()[0].lstrip("# ")})
    return results
