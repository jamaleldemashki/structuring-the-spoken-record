"""Compares orders of "discussed together" pairs that use how close the two names stand.

    python scripts/proximity_ranking_eval.py data/builds/<id> export/<id>-web [--json out.json]

Read-only. For every pair it counts the shared passages (c), those where the two are named in the
same or adjacent sentences (near), and the episodes. Each order is then judged on the real
neighbourhoods by proxies, not by a gold standard:

  relation hit@3   of the entities with a named relation (NLI-supported) to a partner they also
                   share passages with, the share whose top three partners hold one such partner;
                   a named relation is explicit evidence that the two belong together
  relation MRR     the mean reciprocal rank of the first such partner
  hubs in top 3    the share of top-three partners that are among the 50 most named entities
  one passage      the share of top-three partners that rest on a single shared passage
  near in top 3    the share of top-three partners named near each other at least once
  recurs@3         the order is computed from the even-numbered episodes only, and this is the
                   share of each entity's top three partners that are discussed together again in
                   the odd-numbered ones (and the other way round, averaged): whether an order
                   picks pairs that hold beyond the passages it was computed from

The relation proxy is partly circular: a named relation is proposed from a passage that names
both, and more often when they stand close. recurs@3 does not depend on the relation model.
None of these says that a pair is right; they show what an order favours.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from quality_report import app_file, sentence_index, which_sentence  # noqa: E402
from spoken_record.graph import association  # noqa: E402


def pair_rows(graph, edges, bounds, keep=lambda episode: True):
    at = defaultdict(lambda: defaultdict(set))
    passages_of = defaultdict(set)
    episode_of = {p["id"]: p["episode_id"] for p in graph["passages"]}
    for n in graph["nodes"]:
        for m in n["mentions"]:
            if keep(episode_of[m["passage_id"]]):
                at[n["id"]][m["passage_id"]].add(which_sentence(bounds[m["passage_id"]], m["start"]))
                passages_of[n["id"]].add(m["passage_id"])
    rows = []
    for e in edges:
        evidence = [pid for pid in e["evidence"] if keep(episode_of[pid])] if e["kind"] == "co_discussed" else []
        if not evidence:
            continue
        near = same = 0
        for pid in evidence:
            a, b = at[e["source"]].get(pid, ()), at[e["target"]].get(pid, ())
            d = min((abs(x - y) for x in a for y in b), default=math.inf)
            near += d <= 1
            same += d == 0
        rows.append({"source": e["source"], "target": e["target"], "c": len(evidence), "near": near, "same": same,
                     "episodes": len({episode_of[p] for p in evidence}),
                     "fu": len(passages_of[e["source"]]), "fv": len(passages_of[e["target"]]), "id": e["id"]})
    return rows


ORDERS = {
    "current: cosine x ln(1+c)": lambda r: (association(r["c"], r["fu"], r["fv"]),),
    "near first, then current": lambda r: (r["near"] > 0, association(r["c"], r["fu"], r["fv"])),
    "score of near passages, then current": lambda r: (association(r["near"], r["fu"], r["fv"]),
                                                       association(r["c"], r["fu"], r["fv"])),
    "score of episodes": lambda r: (association(r["episodes"], r["fu"], r["fv"]), r["c"]),
    "near first, then score of episodes": lambda r: (r["near"] > 0, association(r["episodes"], r["fu"], r["fv"]), r["c"]),
    "same sentence first, then current": lambda r: (r["same"] > 0, association(r["c"], r["fu"], r["fv"])),
    "same, then adjacent, then current": lambda r: (r["same"] > 0, r["near"] > 0, association(r["c"], r["fu"], r["fv"])),
    "score of same-sentence passages, then current": lambda r: (association(r["same"], r["fu"], r["fv"]),
                                                                association(r["c"], r["fu"], r["fv"])),
    "score of same + adjacent/2, then current": lambda r: (association(r["same"] + (r["near"] - r["same"]) / 2, r["fu"], r["fv"]),
                                                           association(r["c"], r["fu"], r["fv"])),
}


def evaluate(rows, edges, entities, key):
    related = defaultdict(set)
    for e in edges:
        if e["kind"] == "relation" and e.get("predicate") != "view_on":
            related[e["source"]].add(e["target"])
            related[e["target"]].add(e["source"])
    lists = defaultdict(list)
    for r in rows:
        lists[r["source"]].append((r["target"], r))
        lists[r["target"]].append((r["source"], r))
    hubs = {e["id"] for e in sorted(entities, key=lambda e: -e["mention_count"])[:50]}
    hit = mrr = judged = 0
    top_hubs = top_one = top_near = top_n = 0
    for entity, partners in lists.items():
        ranked = sorted(partners, key=lambda item: (tuple(-float(x) for x in key(item[1])), item[1]["id"]))
        top = ranked[:3]
        top_n += len(top)
        top_hubs += sum(p in hubs for p, _ in top)
        top_one += sum(r["c"] == 1 for _, r in top)
        top_near += sum(r["near"] > 0 for _, r in top)
        wanted = related.get(entity, set()) & {p for p, _ in partners}
        if wanted:
            judged += 1
            rank = next(i for i, (p, _) in enumerate(ranked, 1) if p in wanted)
            hit += rank <= 3
            mrr += 1 / rank
    return {"relation_hit_at_3": round(hit / judged, 4), "relation_mrr": round(mrr / judged, 4), "judged": judged,
            "hubs_in_top_3": round(top_hubs / top_n, 4), "one_passage_in_top_3": round(top_one / top_n, 4),
            "near_in_top_3": round(top_near / top_n, 4)}


def ranked_partners(rows, key):
    lists = defaultdict(list)
    for r in rows:
        lists[r["source"]].append((r["target"], r))
        lists[r["target"]].append((r["source"], r))
    return {entity: [p for p, _ in sorted(partners, key=lambda item: (tuple(-float(x) for x in key(item[1])), item[1]["id"]))]
            for entity, partners in lists.items()}


def recurrence(halves, key, k=3):
    """Share of the top k partners from one half of the episodes that are discussed together in
    the other half, averaged over both directions. Only entities named in both halves count."""
    results = []
    for train, test in (halves, halves[::-1]):
        again = defaultdict(set)
        for r in test:
            again[r["source"]].add(r["target"])
            again[r["target"]].add(r["source"])
        hits = total = 0
        for entity, partners in ranked_partners(train, key).items():
            if entity in again and len(partners) > k:
                hits += sum(p in again[entity] for p in partners[:k])
                total += k
        results.append(hits / total)
    return round(sum(results) / 2, 4)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("build", type=Path)
    parser.add_argument("export", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    graph = json.loads((args.build / "graph.json").read_bytes())
    edges = app_file(args.export, "edges.json")
    entities = app_file(args.export, "entities.json")
    bounds = sentence_index(graph)
    rows = pair_rows(graph, edges, bounds)
    number = {e: i for i, e in enumerate(sorted({p["episode_id"] for p in graph["passages"]}))}
    halves = (pair_rows(graph, edges, bounds, lambda e: number[e] % 2 == 0),
              pair_rows(graph, edges, bounds, lambda e: number[e] % 2 == 1))
    report = {name: {**evaluate(rows, edges, entities, key), "recurs_at_3": recurrence(halves, key)}
              for name, key in ORDERS.items()}
    print("| order | relation hit@3 | relation MRR | recurs@3 | hubs in top 3 | one passage in top 3 | near in top 3 |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for name, r in report.items():
        print(f"| {name} | {r['relation_hit_at_3']} | {r['relation_mrr']} | {r['recurs_at_3']} | {r['hubs_in_top_3']} | "
              f"{r['one_passage_in_top_3']} | {r['near_in_top_3']} |")
    print(f"\n{next(iter(report.values()))['judged']} entities judged, {len(rows)} pairs")
    if args.json:
        args.json.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
