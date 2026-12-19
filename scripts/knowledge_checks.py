"""Read-only consistency checks of a build's knowledge records and its app data.

Nothing is written except the optional report file. Run after a build, next to
``spoken-record validate`` (which proves the app data follows from graph.json); this script
checks what validate does not: referential integrity across all files, the views, identity
and relation semantics, evidence alignment and counts that are computed in more than one place.

    python scripts/knowledge_checks.py --build data/builds/hop-101-350-c --data web/public/data
    python scripts/knowledge_checks.py ... --report /tmp/knowledge_report.json

Each check prints one line: OK, NOTE (a property worth knowing) or FAIL (a broken guarantee).
The exit code is 1 when any check fails.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def jsonl(path: Path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def app_file(data: Path, name: str):
    """Read one app data file, joining split parts the way the app does."""
    value = load(data / f"{name}.json")
    if isinstance(value, dict) and "split_parts" in value:
        rows = []
        for part in value["split_parts"]:
            rows.extend(load(data / part))
        return rows
    return value


class Report:
    def __init__(self):
        self.rows = []

    def add(self, check, status, detail, **numbers):
        self.rows.append({"check": check, "status": status, "detail": detail, **numbers})
        print(f"{status:<4}  {check}: {detail}")

    def expect(self, check, broken, total, what, examples=()):
        if broken:
            self.add(check, "FAIL", f"{broken} of {total} {what}", broken=broken, total=total,
                     examples=list(examples)[:5])
        else:
            self.add(check, "OK", f"all {total} {what}", broken=0, total=total)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True, help="the app data folder (export data or web/public/data)")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    r = Report()

    entities = app_file(args.data, "entities")
    edges = app_file(args.data, "edges")
    passages = app_file(args.data, "passages")
    episodes = app_file(args.data, "episodes")
    related = app_file(args.data, "related")
    graph = load(args.build / "graph.json")
    entity = {row["id"]: row for row in entities}
    passage = {row["id"]: row for row in passages}
    episode = {row["id"]: row for row in episodes}

    # Referential integrity of the app data.
    occurrences = [(row["id"], o) for row in entities for o in row["occurrences"]]
    r.expect("occurrence passages exist", sum(o["passage_id"] not in passage for _, o in occurrences),
             len(occurrences), "occurrences point to a passage")
    bad = [o for _, o in occurrences if o["passage_id"] in passage
           and not 0 <= o["start"] < o["end"] <= len(passage[o["passage_id"]]["text"])]
    r.expect("occurrence ranges inside passage", len(bad), len(occurrences), "ranges fit their passage text")
    r.expect("passage episodes exist", sum(p["episode_id"] not in episode for p in passages), len(passages),
             "passages belong to a known episode")
    r.expect("edge endpoints exist", sum(e["source"] not in entity or e["target"] not in entity for e in edges),
             len(edges), "edges join two known topics")
    evidence = [(e["id"], pid) for e in edges for pid in e["evidence"]]
    r.expect("edge evidence exists", sum(pid not in passage for _, pid in evidence), len(evidence),
             "evidence references point to a passage")
    r.expect("related passages exist", sum(x["source"] not in passage or x["target"] not in passage for x in related),
             len(related), "related-passage pairs point to passages")
    r.expect("entity episodes match occurrences",
             sum(sorted({passage[o["passage_id"]]["episode_id"] for o in row["occurrences"]}) != sorted(row["episode_ids"])
                 for row in entities), len(entities), "topics list exactly the episodes of their occurrences")
    r.expect("mention count matches occurrences", sum(row["mention_count"] != len(row["occurrences"]) for row in entities),
             len(entities), "topics have mention_count equal to their occurrences")
    for e in episodes:
        e["_n"] = 0
    for p in passages:
        episode[p["episode_id"]]["_n"] += 1
    r.expect("episode passage counts", sum(e["passage_count"] != e["_n"] for e in episodes), len(episodes),
             "episodes report their real passage count")

    # Evidence alignment: does an evidence passage name both ends of its edge?
    named = defaultdict(set)
    for entity_id, o in occurrences:
        named[o["passage_id"]].add(entity_id)
    relations = [e for e in edges if e["kind"] == "relation"]
    pieces = [(e, pid) for e in relations for pid in e["evidence"]]
    both = sum(e["source"] in named[pid] and e["target"] in named[pid] for e, pid in pieces)
    one = sum((e["source"] in named[pid]) != (e["target"] in named[pid]) for e, pid in pieces)
    r.add("relation evidence names both ends", "NOTE",
          f"{both} of {len(pieces)} evidence passages name both topics, {one} name one, "
          f"{len(pieces) - both - one} name neither (an end reached through a pronoun or a filtered mention is not an occurrence)",
          both=both, one=one, total=len(pieces))
    co = [e for e in edges if e["kind"] == "co_discussed"]
    r.expect("co-discussed evidence names both ends",
             sum(not (e["source"] in named[pid] and e["target"] in named[pid]) for e in co for pid in e["evidence"]),
             sum(len(e["evidence"]) for e in co), "co-discussed evidence passages name both topics")
    r.expect("co-discussed count equals evidence", sum(e["count"] != len(e["evidence"]) for e in co), len(co),
             "co-discussed edges have count equal to their evidence")

    # Relation semantics.
    r.expect("no self loops", sum(e["source"] == e["target"] for e in edges), len(edges), "edges join two different topics")
    key = Counter((e["source"], e["predicate"], e["target"]) for e in relations)
    r.expect("one edge per triple", sum(n - 1 for n in key.values() if n > 1), len(relations), "relation edges are unique triples")
    reverse_same = sum((e["target"], e["predicate"], e["source"]) in key for e in relations if e["source"] < e["target"])
    r.add("same predicate in both directions", "NOTE",
          f"{reverse_same} topic pairs carry the same predicate both ways (for example A influenced_by B and B influenced_by A)",
          pairs=reverse_same)
    inverse_pairs = sum((e["target"], "attributed_to", e["source"]) in key for e in relations if e["predicate"] == "authored")
    r.add("authored and attributed_to duplicates", "NOTE",
          f"{inverse_pairs} person-work pairs are stored both as authored and as attributed_to (one fact, two edges)",
          pairs=inverse_pairs)
    by_predicate = Counter(e["predicate"] for e in relations)
    r.add("relation edges per predicate", "NOTE", ", ".join(f"{k} {v}" for k, v in by_predicate.most_common()),
          **{f"predicate_{k}": v for k, v in by_predicate.items()})

    # Identity: one topic per external item and type.
    by_item = defaultdict(list)
    for row in entities:
        if row["qid"] and row["link_status"] == "linked":
            by_item[(row["type"], row["qid"])].append(row["label"])
    duplicates = {k: v for k, v in by_item.items() if len(v) > 1}
    r.expect("one topic per Wikidata item and type", len(duplicates), len(by_item), "linked (type, item) pairs",
             [f"{k[1]} {v}" for k, v in sorted(duplicates.items())])
    statuses = Counter(row["link_status"] for row in entities)
    single = sum(len(row["episode_ids"]) == 1 for row in entities)
    r.add("link coverage", "NOTE", ", ".join(f"{k} {v}" for k, v in statuses.most_common())
          + f"; {single} of {len(entities)} topics occur in one episode only", single_episode=single, **statuses)

    # Temporal facts.
    lives = [(row["label"], row["life"]) for row in entities if row.get("life")]
    wrong = [label for label, life in lives if life.get("start") is not None and life.get("end") is not None
             and life["start"] > life["end"]]
    r.expect("lifespans ordered", len(wrong), len(lives), "lifespans start before they end", wrong)
    outliers = [f'{label} {life.get("start")}' for label, life in lives
                if life.get("start") is not None and life["start"] < -1500]
    r.add("lifespans before 1500 BCE", "NOTE" if outliers else "OK",
          f"{len(outliers)} dated topics start before 1500 BCE: {outliers[:5]}", count=len(outliers))
    approx = sum(bool(life.get("approximate")) for _, life in lives)
    r.add("lifespan precision", "NOTE", f"{approx} of {len(lives)} lifespans are marked approximate", approximate=approx)

    # Views: every id they show must be a topic of the app, every passage a passage.
    def walk(value, found):
        if isinstance(value, dict):
            for k, v in value.items():
                if isinstance(k, str) and k.startswith("ce-"):
                    found["ce"].add(k)
                walk(v, found)
        elif isinstance(value, list):
            for v in value:
                walk(v, found)
        elif isinstance(value, str):
            if value.startswith("ce-"):
                found["ce"].add(value)
            elif value.startswith("p-"):
                found["p"].add(value)
            elif value.startswith("ep-"):
                found["ep"].add(value)
    for name in ["centuries", "genealogy", "fingerprints", "concepts-in-time", "atlas", "table"]:
        path = args.data / f"{name}.json"
        if not path.exists():
            r.add(f"view {name}", "FAIL", "file missing")
            continue
        view = load(path)
        found = {"ce": set(), "p": set(), "ep": set()}
        walk(view, found)
        missing = len(found["ce"] - entity.keys()) + len(found["p"] - passage.keys()) + len(found["ep"] - episode.keys())
        r.expect(f"view {name} references", missing, sum(len(v) for v in found.values()), "ids resolve in the app data")
        if "schema_version" not in view:
            r.add(f"view {name} version", "NOTE", "no schema_version in the file")

    # Counts computed twice: the views against the app edges.
    co_by_pair = {frozenset((e["source"], e["target"])): e for e in co}
    centuries = load(args.data / "centuries.json")
    differ = [t for t in centuries["together"] if frozenset((t["a"], t["b"])) in co_by_pair
              and co_by_pair[frozenset((t["a"], t["b"]))]["count"] != t["n"]]
    absent = [t for t in centuries["together"] if frozenset((t["a"], t["b"])) not in co_by_pair]
    r.expect("centuries together equals co-discussed", len(differ) + len(absent), len(centuries["together"]),
             "arcs have the count of their co-discussed edge")
    said = {(e["source"], e["predicate"], e["target"]) for e in relations}
    r.expect("centuries said are app edges", sum((s["a"], s["predicate"], s["b"]) not in said
                                                 and (s["b"], s["predicate"], s["a"]) not in said
                                                 for s in centuries["said"]),
             len(centuries["said"]), "stated arcs are relation edges of the app")
    genealogy = load(args.data / "genealogy.json")
    r.expect("genealogy lines are app edges",
             sum((line["subject"], line["predicate"], line["earlier"] if line["subject"] == line["later"] else line["later"]) not in said
                 for line in genealogy["lines"]), len(genealogy["lines"]), "lines are relation edges of the app")

    # Graph against app: what the export leaves out.
    nodes = {n["id"] for n in graph["nodes"]}
    r.add("graph nodes not in the app", "NOTE",
          f"{len(nodes - entity.keys())} graph nodes are not app topics; {len(entity.keys() - nodes)} app topics are not graph nodes",
          graph_only=len(nodes - entity.keys()), app_only=len(entity.keys() - nodes))
    decisions = Counter(rel["decision"] for rel in graph["relations"])
    r.add("relation verdicts in graph.json", "NOTE", ", ".join(f"{k} {v}" for k, v in decisions.most_common()), **decisions)

    # Identifier namespaces.
    prefixes = Counter(row["id"].split("-")[0] for row in entities)
    r.expect("app topic ids are corpus entities", sum(v for k, v in prefixes.items() if k != "ce"), len(entities), "topic ids use the ce- prefix")

    if args.report:
        args.report.write_text(json.dumps(r.rows, indent=1), encoding="utf-8")
    raise SystemExit(1 if any(row["status"] == "FAIL" for row in r.rows) else 0)


if __name__ == "__main__":
    main()
