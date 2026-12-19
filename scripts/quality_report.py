"""Engineering measurements of one build and its app data, for comparing builds.

    python scripts/quality_report.py data/builds/<id> export/<id>-web [--json out.json]

Read-only. It counts what the data holds; it is not an evaluation of accuracy or of use. The
sections follow the workstreams of the 2026-12 data quality work (docs/quality/data-quality-report.md):

  identity      corpus entities by status and method, merges, separations, abstentions, episode
                merges undone at corpus level, example names, items shared across entities, and
                the known regression cases (Muhammad, Hiawatha and others)
  relations     named relations in the app by group, their support (passages, episodes), pronoun
                endpoints, and relations whose endpoint lost its antecedent
  co-discussed  pairs, single-passage pairs, pairs from several episodes, and how close the two
                names stand (same sentence, adjacent sentences, further apart)
  related       related passages, across episodes, with no shared entity, repeated target episodes
  views         fingerprint contributions from passages naming several people, table stances,
                genealogy flags
  layers        the same records counted at three layers: intermediate build records (one line
                each in the build's .jsonl files), the canonical graph (graph.json) and the published
                app data, with type and predicate distributions and evidence coverage

Sentences are found with the pipeline's own splitter (passages.sentence_boundaries).
"""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spoken_record.passages import sentence_boundaries  # noqa: E402
from spoken_record.contextual import ContextualPolicy  # noqa: E402
from spoken_record.web_export import contextual_counts, read_joined  # noqa: E402
from spoken_record.web_models import WebExportConfig  # noqa: E402

CASES = ["Muhammad ibn al-Lait", "Prophet Muhammad", "Muhammad", "Hiawatha", "Bonaventure", "Hildegard of Bingen",
         "Boethius", "Boethius of Dacia", "Alexander", "William", "William of Ockham", "William of Occam", "Groucho",
         "Avicenna", "al-Avicenna"]


def jsonl(path: Path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def app_file(export: Path, name: str):
    path = export / "data" / name
    return json.loads(read_joined(export / "data", name)) if path.is_file() else None


def share(part, whole):
    return round(part / whole, 4) if whole else None


def identity(build: Path, graph: dict) -> dict:
    entities = jsonl(build / "corpus_entities.jsonl")
    candidates = jsonl(build / "identity_candidates.jsonl")
    roles = jsonl(build / "discourse_roles.jsonl")
    decisions = Counter(row["decision"] for row in candidates)
    undone = [row for row in candidates if row["retrieval_methods"] == ["same_episode_entity"] and row["decision"] == "abstain"]
    by_qid = defaultdict(list)
    for e in entities:
        if e.get("link_status") == "linked" and e.get("wikidata_qid"):
            by_qid[e["wikidata_qid"]].append(e)
    nodes = {n["id"]: n for n in graph["nodes"]}
    cases = {}
    for label in CASES:
        rows = [n for n in graph["nodes"] if n["label"] == label]
        cases[label] = [{"type": n["type"], "qid": n["qid"], "link_status": n["link_status"],
                         "mentions": n["mention_count"], "episodes": len(n["episode_ids"]),
                         "names": sorted({n["label"], *n["aliases"]})[:8], "role": n.get("role", {}).get("noun"),
                         "supported_relations": sum(r["decision"] == "supported" and n["id"] in (r["source"], r["target"])
                                                    for r in graph["relations"])}
                        for n in sorted(rows, key=lambda n: -n["mention_count"])[:4]]
    return {
        "corpus_entities": len(entities),
        "by_status": dict(Counter(e["resolution_status"] for e in entities)),
        "by_method": dict(Counter(e["resolution_method"] for e in entities)),
        "merged_entities": sum(len(e["episode_entity_ids"]) > 1 for e in entities),
        "multi_episode_entities": sum(e["episode_count"] > 1 for e in entities),
        "identity_decisions": dict(decisions),
        "episode_merges_undone": len(undone),
        "episode_merges_undone_entities": len({side for row in undone for side in (row["left_corpus_entity_id"],
                                                                                    row["right_corpus_entity_id"])}),
        "example_names": [{"label": nodes[r["corpus_entity_id"]]["label"], "noun": r["noun"], "sentences": r["sentences"],
                           "episodes": r["episodes"]} for r in roles if r["corpus_entity_id"] in nodes],
        "items_shared_across_types": sum(len({e["type"] for e in rows}) > 1 for rows in by_qid.values()),
        "items_shared_same_type": sum(len(rows) > 1 and len({e["type"] for e in rows}) == 1 for rows in by_qid.values()),
        "link_status": dict(Counter(e.get("link_status") for e in entities)),
        "cases": cases,
    }


def relations(build: Path, graph: dict, edges: list) -> dict:
    named = [e for e in edges if e["kind"] == "relation"]
    passage_episode = {p["id"]: p["episode_id"] for p in graph["passages"]}
    candidates = Counter()
    pronoun_supported = 0
    for r in graph["relations"]:
        if r["decision"] != "supported":
            continue
        pieces = [e for e in r["evidence"] if e["nli"] == "supported" and not e.get("boilerplate")]
        if pieces and all("coreference" in (e["subject_kind"] + e["object_kind"]) for e in pieces):
            pronoun_supported += 1
    unresolved = 0
    path = build / "relation_candidates.jsonl"
    if path.is_file():
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if '"endpoint_unresolved"' in line:
                    unresolved += 1
    candidates["endpoint_unresolved"] = unresolved
    episodes = [len({passage_episode[p] for p in e["evidence"]}) for e in named]
    return {
        "graph_relations": len(graph["relations"]),
        "graph_decisions": dict(Counter(r["decision"] for r in graph["relations"])),
        "named_edges": len(named),
        "named_by_predicate": dict(Counter(e["predicate"] for e in named).most_common()),
        "named_one_passage": sum(len(e["evidence"]) == 1 for e in named),
        "named_several_episodes": sum(n > 1 for n in episodes),
        "supported_only_through_pronouns": pronoun_supported,
        "candidates_endpoint_unresolved": unresolved,
        "edges_with_support_fields": sum("support" in e for e in named),
    }


def sentence_index(graph: dict) -> dict:
    """Per passage the sentence start offsets (relative to the passage)."""
    return {p["id"]: sentence_boundaries(p["text"], "en") or [0, len(p["text"])] for p in graph["passages"]}


def which_sentence(bounds: list[int], char: int) -> int:
    lo, hi = 0, len(bounds) - 2
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if bounds[mid] <= char:
            lo = mid
        else:
            hi = mid - 1
    return lo


def co_discussed(graph: dict, edges: list, bounds: dict, policy: ContextualPolicy | None = None) -> dict:
    co = [e for e in edges if e["kind"] == "co_discussed"]
    at = defaultdict(lambda: defaultdict(set))  # per entity and passage: sentence indexes
    for n in graph["nodes"]:
        for m in n["mentions"]:
            at[n["id"]][m["passage_id"]].add(which_sentence(bounds[m["passage_id"]], m["start"]))
    distance = Counter()
    pairs_near = 0
    for e in co:
        best = math.inf
        for pid in e["evidence"]:
            a, b = at[e["source"]].get(pid, ()), at[e["target"]].get(pid, ())
            if a and b:
                best = min(best, min(abs(x - y) for x in a for y in b))
        bucket = "same" if best == 0 else "adjacent" if best == 1 else "further" if best < math.inf else "unknown"
        distance[bucket] += 1
        pairs_near += best <= 1
    return {
        "pairs": len(co),
        "one_passage": sum(e["count"] == 1 for e in co),
        "several_episodes": sum(e.get("episodes", 1) > 1 for e in co),
        "closest_sentences": dict(distance),
        "neither_same_nor_adjacent": len(co) - pairs_near,
        "with_sentence_gaps": sum("gaps" in e for e in co),
        # The classes of contextual.py over the whole archive, and what normal exploration may draw,
        # by the export's own rule (the default for exports from before it).
        **contextual_counts(edges, {p["id"]: p["episode_id"] for p in graph["passages"]},
                            WebExportConfig(contextual=policy or ContextualPolicy())),
    }


def related(graph: dict, rows: list) -> dict:
    episode_of = {p["id"]: p["episode_id"] for p in graph["passages"]}
    cross = [r for r in rows if episode_of[r["source"]] != episode_of[r["target"]]]
    by_source = defaultdict(list)
    for r in rows:
        by_source[r["source"]].append(r)
    repeated = sum(len(v) - len({episode_of[r["target"]] for r in v}) for v in by_source.values())
    target_episodes = Counter(episode_of[r["target"]] for r in rows)
    top = target_episodes.most_common(1)[0][1] if target_episodes else 0
    return {
        "related": len(rows),
        "cross_episode": len(cross),
        "no_shared_entity": sum(not r["shared_entity_ids"] for r in rows),
        "same_target_episode_twice_for_a_source": repeated,
        "most_frequent_target_episode_share": share(top, len(rows)),
    }


def views(export: Path, graph: dict) -> dict:
    out = {}
    entities = app_file(export, "entities.json") or []
    people = {e["id"] for e in entities if e["type"] == "Person" and not e.get("generic") and not e.get("role")}
    per_passage = defaultdict(set)
    for e in entities:
        if e["id"] in people:
            for o in e["occurrences"]:
                per_passage[o["passage_id"]].add(e["id"])
    contributions = sum(len(v) for v in per_passage.values())
    out["person_passage_contributions"] = contributions
    out["from_passages_naming_several_people"] = share(sum(len(v) for v in per_passage.values() if len(v) > 1),
                                                       contributions)
    fingerprints = app_file(export, "fingerprints.json")
    if fingerprints:
        # The baseline's measure: contributions of profiled people from passages naming several people.
        out["fingerprints_attribution"] = fingerprints.get("attribution") or {"method": "passage"}
    table = app_file(export, "table.json")
    if table:
        seats = [s for c in table["concepts"] for s in c["seats"]]
        out["table_concepts"] = len(table["concepts"])
        out["table_stances"] = dict(Counter(s["stance"] for s in seats))
        out["table_guest_stances"] = dict(Counter(s["stance"] for c in table["concepts"] for s in c["guests"]))
        out["table_stance_names"] = table.get("stances")
    if fingerprints:
        out["fingerprint_people"] = len(fingerprints["people"])
    genealogy = app_file(export, "genealogy.json")
    if genealogy:
        lines = genealogy["lines"]
        out["genealogy_lines"] = len(lines)
        out["genealogy_checks"] = genealogy.get("checks")
    history = app_file(export, "concepts-in-time.json")
    if history:
        tests = [t for c in history["concepts"].values() for t in c["tests"]]
        judge = lambda t, name, adjusted: t[adjusted] if adjusted in t else t[name]
        out["concepts_in_time"] = {
            "permutation_unit": history["settings"].get("permutation_unit", "sentence"),
            "adjustment": history["settings"].get("adjustment"), "tests": len(tests),
            "differ_at_p_0_05": sum(t["p"] < 0.05 for t in tests),
            "differ_after_adjustment": sum(judge(t, "p", "q") < 0.05 for t in tests),
            "beyond_control_after_adjustment": sum(judge(t, "p", "q") < 0.05 and (c := judge(t, "control", "control_q")) is not None
                                                   and c < 0.05 for t in tests)}
    atlas = app_file(export, "atlas.json")
    if atlas:
        out["atlas"] = {"kept": atlas.get("kept"), "neighbours": atlas.get("neighbours"), "preservation": atlas.get("preservation")}
    for name in ("centuries.json", "genealogy.json", "fingerprints.json", "concepts-in-time.json", "atlas.json", "table.json"):
        view = app_file(export, name)
        if view and "contract" in view:
            out.setdefault("populations", {})[name] = view["contract"]["population"]
    return out


def layers(build: Path, graph: dict, export: Path, edges: list, policy: ContextualPolicy) -> dict:
    """Counts of the build's records at three layers, so that a figure is never quoted without
    saying which layer it comes from."""
    from spoken_record.contextual import eligible, summarize
    intermediate = {}
    for path in sorted(build.glob("*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            intermediate[path.name] = sum(1 for line in handle if line.strip())
    nodes = graph["nodes"]
    canonical = {
        "episodes": len(graph["episodes"]), "passages": len(graph["passages"]), "nodes": len(nodes),
        "nodes_by_type": dict(sorted(Counter(n["type"] for n in nodes).items())),
        "generic_nodes": sum(bool(n.get("generic")) for n in nodes),
        "mentions_on_nodes": sum(n.get("mention_count", 0) for n in nodes),
        "relations_by_decision": dict(sorted(Counter(r["decision"] for r in graph["relations"]).items())),
        "co_occurrence_pairs": len(graph["co_occurrence"]), "related_passages": len(graph["related"]),
        "boilerplate_spans": len(graph["boilerplate"])}
    entities = app_file(export, "entities.json") or []
    passages = app_file(export, "passages.json") or []
    type_of = {e["id"]: e["type"] for e in entities}
    named = [e for e in edges if e.get("kind") == "relation"]
    co = [e for e in edges if e.get("kind") == "co_discussed"]
    episode_of = {p["id"]: p["episode_id"] for p in passages}
    allowed = [e for e in co if eligible(summarize(e["evidence"], e.get("gaps") or [None] * len(e["evidence"]), episode_of), policy)]

    def pair(e):
        return "-".join(sorted((type_of.get(e["source"], "?"), type_of.get(e["target"], "?"))))
    named_passages = {p for e in named for p in e["evidence"]}
    entity_passages = {o["passage_id"] for e in entities for o in e.get("occurrences", [])}
    published = {
        "entities": len(entities), "entities_by_type": dict(sorted(Counter(type_of.values()).items())),
        "mentions_on_entities": sum(e.get("mention_count", 0) for e in entities),
        "named_relations": len(named),
        "named_by_predicate": dict(sorted(Counter(e["predicate"] for e in named).items())),
        "named_by_type_pair": dict(sorted(Counter(pair(e) for e in named).items())),
        "co_discussed_pairs": len(co), "co_discussed_eligible": len(allowed),
        "co_discussed_eligible_by_type_pair": dict(sorted(Counter(pair(e) for e in allowed).items())),
        "related_passages": len(app_file(export, "related.json") or []), "passages": len(passages)}
    coverage = {
        "named_with_evidence": share(sum(bool(e["evidence"]) for e in named), len(named)),
        "named_from_several_episodes": share(sum(len({episode_of.get(p) for p in e["evidence"]}) > 1 for e in named), len(named)),
        "passages_naming_a_published_entity": share(len(entity_passages & set(episode_of)), len(passages)),
        "passages_behind_a_named_relation": share(len(named_passages & set(episode_of)), len(passages)),
        "passages_with_audio_times": share(sum(p.get("start_s") is not None and p.get("end_s") is not None for p in passages), len(passages)),
        "episodes_with_audio_url": share(sum(bool(e.get("audio_url")) for e in graph["episodes"]), len(graph["episodes"])),
        "co_discussed_with_sentence_gaps": share(sum(bool(e.get("gaps")) for e in co), len(co))}
    return {"intermediate": intermediate, "canonical": canonical, "published": published, "evidence_coverage": coverage}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("build", type=Path)
    parser.add_argument("export", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    graph = json.loads((args.build / "graph.json").read_bytes())
    edges = app_file(args.export, "edges.json")
    bounds = sentence_index(graph)
    policy = ContextualPolicy(**(app_file(args.export, "site.json") or {}).get("contextual", {}))
    report = {"build": str(args.build), "export": str(args.export), "counts": graph.get("counts"),
              "identity": identity(args.build, graph), "relations": relations(args.build, graph, edges),
              "co_discussed": co_discussed(graph, edges, bounds, policy),
              "related": related(graph, app_file(args.export, "related.json") or []),
              "views": views(args.export, graph),
              "layers": layers(args.build, graph, args.export, edges, policy)}
    text = json.dumps(report, indent=1, ensure_ascii=False)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
