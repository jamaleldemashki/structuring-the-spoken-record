"""Measures per series and per kind of episode (interview or not) for one build.

Read-only. For the transfer question: what the pipeline finds in each series of the archive,
relative to the amount of speech. An episode counts as an interview when its title has the form
"<number>. <Name Name> on <topic>", the convention of the podcast's interview episodes.

Usage: python scripts/series_measures.py data/builds/<id> [export/<id>-web] [--names Chike,Jonardon]
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

INTERVIEW = re.compile(r"^\s*\d+\s*[.\-]\s+(?:[A-Z][\w.'’-]*\s+){1,3}(?:and\s+(?:[A-Z][\w.'’-]*\s+){1,3})?on\s")
WORD = re.compile(r"[^\W_]+")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("build", type=Path)
    parser.add_argument("export", type=Path, nargs="?")
    parser.add_argument("--names", default="", help="comma-separated name parts to trace through the entities")
    args = parser.parse_args()
    graph = json.loads((args.build / "graph.json").read_bytes())

    episodes = {e["id"]: e for e in graph["episodes"]}
    series = {i: e["facets"].get("sub_show") or "?" for i, e in episodes.items()}
    kind = {i: "interview" if INTERVIEW.match(e.get("title") or "") else "monologue" for i, e in episodes.items()}
    passage_episode = {p["id"]: p["episode_id"] for p in graph["passages"]}
    words = Counter()
    for p in graph["passages"]:
        words[p["episode_id"]] += len(WORD.findall(p["text"]))

    groups = defaultdict(set)
    for i in episodes:
        groups[series[i]].add(i)
        groups[f"{series[i]} {kind[i]}"].add(i)
        groups[f"all {kind[i]}"].add(i)
    groups["all"] = set(episodes)

    mentions = defaultdict(Counter)       # episode -> type -> mentions
    entity_episodes = defaultdict(set)
    nodes = {n["id"]: n for n in graph["nodes"]}
    for n in graph["nodes"]:
        for m in n["mentions"]:
            e = passage_episode.get(m["passage_id"])
            if e:
                mentions[e][n["type"]] += 1
                entity_episodes[e].add(n["id"])
    supported = defaultdict(int)
    for r in graph["relations"]:
        if r["decision"] != "supported":
            continue
        for e in {ev["episode_id"] for ev in r["evidence"] if ev.get("nli") == "supported"} or set():
            supported[e] += 1
    boiler = Counter(b["episode_id"] for b in graph["boilerplate"])

    concepts = {}
    if args.export:
        fp = json.loads((args.export / "data/fingerprints.json").read_bytes())
        concepts = {k: v["rule"] for k, v in fp["concepts"].items()}

    header = ["group", "episodes", "words", "mentions/1k", "Person/1k", "Concept/1k", "entities", "linked",
              "nil", "ambiguous", "relations/1k", "boilerplate/ep", "concepts placed", "unsure"]
    print("\t".join(header))
    for name in sorted(groups, key=lambda g: (g.startswith("all"), g)):
        eps = groups[name]
        w = sum(words[e] for e in eps) or 1
        m = Counter()
        for e in eps:
            m.update(mentions[e])
        ents = set().union(*(entity_episodes[e] for e in eps)) if eps else set()
        status = Counter(nodes[x]["link_status"] for x in ents)
        rules = Counter(concepts[x] for x in ents if x in concepts)
        placed = sum(rules.values())
        row = [name, len(eps), w, round(1000 * sum(m.values()) / w, 1), round(1000 * m["Person"] / w, 1),
               round(1000 * m["Concept"] / w, 1), len(ents),
               f"{status['linked'] / max(1, len(ents)):.0%}", f"{status['nil'] / max(1, len(ents)):.0%}",
               f"{status['ambiguous'] / max(1, len(ents)):.0%}",
               round(1000 * sum(supported[e] for e in eps) / w, 2), round(sum(boiler[e] for e in eps) / len(eps), 1),
               placed, f"{rules['unsure'] / max(1, placed):.0%}" if placed else "-"]
        print("\t".join(map(str, row)))

    print("\ninterview episodes:", sorted(episodes[e]["title"][:50] for e in episodes if kind[e] == "interview"))
    for part in filter(None, args.names.split(",")):
        found = [(n["label"], n["type"], n["link_status"], n["mention_count"], n.get("aliases", [])[:6])
                 for n in graph["nodes"] if part.casefold() in " ".join([n["label"], *n.get("aliases", [])]).casefold()]
        print(f"\n{part}: {len(found)} entities")
        for row in sorted(found, key=lambda r: -r[3])[:12]:
            print("  ", row)


if __name__ == "__main__":
    main()
