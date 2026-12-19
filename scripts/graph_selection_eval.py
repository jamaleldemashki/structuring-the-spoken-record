"""Evaluates which "discussed together" links the map draws (ARCHITECTURE.md, "Which links are drawn").

Reads an app data folder and prints a Markdown report: the graph's profile, a comparison of pair
scores on the real neighbourhoods, the allowance functions at the real degrees, and the selection
rules on the whole graph and on the map's default scope. The chosen score is the pipeline's own
(`spoken_record.graph.association`); the selection rule is restated here in Python so it can be
compared with the alternatives (the app's version is web/src/lib/strength.ts, tested there).
Since 2026-12-17 the app orders pairs by sentence closeness before the score (ADR-0014); that
order is compared in scripts/proximity_ranking_eval.py, and this script keeps the score alone.

    PYTHONPATH=src .venv/bin/python scripts/graph_selection_eval.py web/public/data > notes/GRAPH_SELECTION_EVAL.md
"""

import argparse
import collections
import json
import math
import statistics as st
from pathlib import Path

from spoken_record.graph import association

MAP_SCOPE = 150  # the map's "Most discussed" (web/src/lib/state.svelte.ts, DETAIL_SIZE.main)
LEVELS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)


def pct(values, qs=(50, 90, 95, 99)):
    values = sorted(values)
    return ", ".join(f"p{q} {values[min(len(values) - 1, len(values) * q // 100)]}" for q in qs)


def budget(d: int, level: float) -> int:
    """ceil((d + 1)^level - 1): the app's allowance (strength.ts, `budget`)."""
    if d <= 0 or level <= 0:
        return 0
    if level >= 1:
        return d
    return min(d, math.ceil((d + 1) ** level - 1 - 1e-9))


BUDGETS = {
    "linear ceil(d·p)": lambda d, p: math.ceil(d * p - 1e-9),
    "fixed ceil(50·p)": lambda d, p: min(d, math.ceil(50 * p - 1e-9)),
    "gamma, α=0.5, d_ref=median": None,  # filled in with the real median
    "log ceil((d+1)^p − 1)": budget,
}


class Graph:
    def __init__(self, folder: Path, drop_episode: str | None = None):
        edges = json.loads((folder / "edges.json").read_text())
        self.entities = {n["id"]: n for n in json.loads((folder / "entities.json").read_text())}
        passages = json.loads((folder / "passages.json").read_text())
        self.episode_of = {p["id"]: p["episode_id"] for p in passages}
        keep = (lambda p: self.episode_of[p] != drop_episode) if drop_episode else (lambda p: True)
        self.passages = [p for p in passages if keep(p["id"])]
        self.relations = [e for e in edges if e["kind"] == "relation"]
        self.co = []
        for e in edges:
            if e["kind"] == "co_discussed":
                evidence = [p for p in e["evidence"] if keep(p)]
                if evidence:
                    self.co.append({**e, "evidence": evidence, "count": len(evidence)})
        ids = {x for e in self.co for x in (e["source"], e["target"])}
        self.freq = {i: len({o["passage_id"] for o in self.entities[i]["occurrences"] if keep(o["passage_id"])}) for i in ids}
        inside = collections.defaultdict(set)
        for e in self.co:
            for p in e["evidence"]:
                inside[p].update((e["source"], e["target"]))
        self.inside = inside
        n = len(self.passages)
        for e in self.co:
            c, fa, fb = e["count"], self.freq[e["source"]], self.freq[e["target"]]
            e["episodes"] = len({self.episode_of[p] for p in e["evidence"]})
            e["newman"] = sum(1 / (len(inside[p]) - 1) for p in e["evidence"])
            cos = c / math.sqrt(fa * fb)
            pmi = math.log(c * n / (fa * fb))
            e["m"] = {"raw count": c, "Newman weight (old order)": e["newman"], "cosine": cos, "Jaccard": c / (fa + fb - c),
                      "PMI": pmi, "NPMI": pmi / -math.log(c / n) if c < n else 1.0,
                      "cosine × ln(1+c) (chosen)": association(c, fa, fb), "cosine × √c": cos * math.sqrt(c),
                      "smoothed cosine × ln(1+c)": c / math.sqrt((fa + 1) * (fb + 1)) * math.log1p(c),
                      "log-likelihood G²": g2(c, fa, fb, n), "Newman-weighted cosine × ln(1+c)": e["newman"] / math.sqrt(fa * fb) * math.log1p(c)}
        self.neighbours = collections.defaultdict(list)
        for e in self.co:
            self.neighbours[e["source"]].append((e["target"], e))
            self.neighbours[e["target"]].append((e["source"], e))

    def ranked(self, u, method):
        return sorted(self.neighbours[u], key=lambda x: (-x[1]["m"][method], -x[1]["count"], -x[1]["newman"], x[0]))


def g2(c, fa, fb, n):
    """Dunning's log-likelihood ratio on the 2x2 table, signed by the direction of the association."""
    table = [[c, fa - c], [fb - c, n - fa - fb + c]]
    rows, cols = [fa, n - fa], [fb, n - fb]
    g = sum(table[i][j] * math.log(table[i][j] * n / (rows[i] * cols[j])) for i in range(2) for j in range(2) if table[i][j] > 0)
    return 2 * g if c * n > fa * fb else -2 * g


def profile(g: Graph):
    out = ["## Profile", ""]
    types = collections.Counter(n["type"] for n in g.entities.values())
    deg = collections.Counter()
    for e in g.co:
        deg[e["source"]] += 1
        deg[e["target"]] += 1
    d = list(deg.values())
    named = collections.defaultdict(set)
    for e in g.relations:
        named[e["source"]].add(e["target"])
        named[e["target"]].add(e["source"])
    counts = collections.Counter(e["count"] for e in g.co)
    pairs_rel = {frozenset((e["source"], e["target"])) for e in g.relations}
    pairs_co = {frozenset((e["source"], e["target"])) for e in g.co}
    per_passage = [len(g.inside[p["id"]]) for p in g.passages]
    highest = ", ".join(g.entities[i]["label"] + f" {deg[i]}" for i in sorted(deg, key=lambda i: -deg[i])[:6])
    out += [f"- {len(g.entities)} entities ({', '.join(f'{t} {n}' for t, n in types.most_common())}), {len(g.passages)} passages, "
            f"{len({p['episode_id'] for p in g.passages})} episodes.",
            f"- Discussed together: {len(g.co)} pairs among {len(d)} entities. Partners per entity: mean {st.mean(d):.1f}, median {st.median(d)}, {pct(d)}, max {max(d)}.",
            f"- Highest: {highest}.",
            f"- Shared passages: 1 in {counts[1]} pairs ({100 * counts[1] / len(g.co):.0f}%), 2 in {counts[2]}, 3 to 9 in "
            f"{sum(v for k, v in counts.items() if 3 <= k < 10)}, 10 or more in {sum(v for k, v in counts.items() if k >= 10)}; max {max(counts)}.",
            f"- Passages per entity: {pct(list(g.freq.values()))}, max {max(g.freq.values())}.",
            f"- Pairs in one episode only: {sum(e['episodes'] == 1 for e in g.co)} ({100 * sum(e['episodes'] == 1 for e in g.co) / len(g.co):.0f}%).",
            f"- Entities able to be discussed together per passage: median {st.median(per_passage)}, {pct(per_passage)}, max {max(per_passage)}.",
            f"- Named relations: {len(g.relations)} ({', '.join(f'{p} {n}' for p, n in collections.Counter(e['predicate'] for e in g.relations).most_common())}); "
            f"{len(pairs_rel)} pairs, {len(pairs_rel & pairs_co)} of them also discussed together. Named partners per entity: max "
            f"{', '.join(str(len(v)) for v in sorted(named.values(), key=len, reverse=True)[:5])}.", ""]
    return out, deg


def scores(g: Graph, full: Graph | None = None):
    methods = list(g.co[0]["m"])
    big = [u for u in g.neighbours if len(g.neighbours[u]) >= 10]
    hubs = set(sorted(g.freq, key=lambda i: -g.freq[i])[:10])
    out = ["## Pair scores on the real neighbourhoods", "",
           f"Over the {len(big)} entities with 10 or more partners, their five strongest partners by each score. "
           "Hub in top 3: share of entities with one of the 10 most frequent entities among their three strongest. "
           "Tie at 5: the fifth and sixth have the same score. Same top 5: overlap with the chosen score.", "",
           "| score | mean shared passages | single passage | hub in top 3 | tie at 5 | same top 5 |", "|---|---|---|---|---|---|"]
    chosen = {u: {x[0] for x in g.ranked(u, "cosine × ln(1+c) (chosen)")[:5]} for u in big}
    for m in methods:
        tops = {u: g.ranked(u, m)[:6] for u in big}
        c = [x[1]["count"] for t in tops.values() for x in t[:5]]
        hub = sum(any(x[0] in hubs for x in t[:3]) for t in tops.values()) / len(big)
        tie = sum(len(t) > 5 and t[4][1]["m"][m] == t[5][1]["m"][m] for t in tops.values()) / len(big)
        same = st.mean(len({x[0] for x in t[:5]} & chosen[u]) / 5 for u, t in tops.items())
        out.append(f"| {m} | {st.mean(c):.2f} | {100 * sum(x == 1 for x in c) / len(c):.0f}% | {100 * hub:.0f}% | {100 * tie:.0f}% | {100 * same:.0f}% |")
    out += ["", "### Five strongest partners, for entities at the degree percentiles", ""]
    deg = {u: len(v) for u, v in g.neighbours.items()}
    ds = sorted(deg.values())
    targets = [ds[len(ds) // 2], ds[len(ds) * 9 // 10], ds[len(ds) * 99 // 100], ds[-2]]
    seen = set()
    for t in targets:
        for typ in ("Person", "Concept"):
            cand = [u for u in deg if g.entities[u]["type"] == typ and u not in seen]
            if not cand:
                continue
            u = min(cand, key=lambda u: (abs(deg[u] - t), u))
            seen.add(u)
            name = g.entities[u]["label"]
            out.append(f"**{name}** ({typ}, {deg[u]} partners, {g.freq[u]} passages)")
            for m in ("raw count", "Newman weight (old order)", "cosine", "cosine × ln(1+c) (chosen)"):
                out.append(f"- {m}: " + "; ".join(g.entities[x[0]]["label"] + f" ({x[1]['count']}/{g.freq[x[0]]})" for x in g.ranked(u, m)[:6]))
            out.append("")
    out.append("(shared passages / passages of the partner)")
    out.append("")
    return out


def stability(folder: Path, g: Graph):
    methods = list(g.co[0]["m"])
    big = [u for u in g.neighbours if len(g.neighbours[u]) >= 20]
    agree = collections.defaultdict(list)
    for ep in sorted({p["episode_id"] for p in g.passages}):
        h = Graph(folder, drop_episode=ep)
        for m in methods:
            for u in big:
                if u not in h.neighbours:
                    continue
                alive = {x[0] for x in h.neighbours[u]}
                full = [x[0] for x in g.ranked(u, m) if x[0] in alive][:5]
                if len(full) == 5:
                    agree[m].append(len(set(full) & {x[0] for x in h.ranked(u, m)[:5]}) / 5)
    return ["## Stability", "", "Leaving out one episode at a time: how much of the five strongest partners stays (entities with 20+ partners).", "",
            "| score | same top 5 |", "|---|---|", *(f"| {m} | {100 * st.mean(v):.1f}% |" for m, v in agree.items()), ""]


def budgets(deg):
    median = st.median(deg.values())
    fns = dict(BUDGETS)
    fns["gamma, α=0.5, d_ref=median"] = lambda d, p: math.ceil(d * p ** (1 + 0.5 * math.log(1 + d / median)) - 1e-9) if p > 0 else 0
    ds = sorted(deg.values())
    rows = sorted({ds[len(ds) // 2], ds[len(ds) * 9 // 10], ds[len(ds) * 95 // 100], ds[len(ds) * 99 // 100], ds[-2], ds[-1], 3})
    out = ["## Allowance functions", "", f"Links shown per level for the degrees at the median, p90, p95, p99 and the two highest (median {median}).", ""]
    for name, fn in fns.items():
        ok = all(fn(d, 1) == d and fn(d, 0) == 0 and all(fn(d, a) <= fn(d, b) for a, b in zip(LEVELS, LEVELS[1:])) for d in range(1, max(ds) + 1))
        out += [f"**{name}**: {'bounded, monotone, exact at both ends' if ok else 'fails a boundary: does not reach every link at level 1'}", "",
                "| d | " + " | ".join(f"{p:.1f}" for p in LEVELS) + " |", "|---|" + "---|" * len(LEVELS)]
        out += [f"| {d} | " + " | ".join(str(fn(d, p)) for p in LEVELS) + " |" for d in rows]
        out.append("")
    return out


def select(g: Graph, links, level, rule, method="cosine × ln(1+c) (chosen)", allowance=budget):
    named = {frozenset((e["source"], e["target"])) for e in g.relations}
    cand = [e for e in links if frozenset((e["source"], e["target"])) not in named]
    lists = collections.defaultdict(list)
    for e in cand:
        lists[e["source"]].append(e)
        lists[e["target"]].append(e)
    rank = {u: {e["id"]: i for i, e in enumerate(sorted(es, key=lambda e: (-e["m"][method], -e["count"], -e["newman"], e["id"])))} for u, es in lists.items()}
    within = lambda u, e: rank[u][e["id"]] < allowance(len(rank[u]), level)  # noqa: E731
    if rule == "either end":
        return [e for e in cand if within(e["source"], e) or within(e["target"], e)]
    return [e for e in cand if within(e["source"], e) and within(e["target"], e)]


def old_select(g: Graph, links, share):
    """The rule before: a linear quota per item, links by Newman weight, drawn only while both ends have room."""
    part = collections.defaultdict(set)
    for e in links + g.relations:
        part[e["source"]].add(e["target"])
        part[e["target"]].add(e["source"])
    room = {u: max(1, math.ceil(share * len(s) - 1e-9)) for u, s in part.items()}
    drawn, out = set(), []
    for r in g.relations:
        k = frozenset((r["source"], r["target"]))
        if k not in drawn and r["source"] in room and r["target"] in room:
            drawn.add(k)
            room[r["source"]] -= 1
            room[r["target"]] -= 1
    for e in sorted(links, key=lambda e: (-e["newman"], -(len(part[e["source"]]) + len(part[e["target"]])), e["id"])):
        k = frozenset((e["source"], e["target"]))
        if k in drawn or (room[e["source"]] > 0 and room[e["target"]] > 0):
            out.append(e)
            if k not in drawn:
                drawn.add(k)
                room[e["source"]] -= 1
                room[e["target"]] -= 1
    return out


def selection(g: Graph):
    out = ["## Selection rules", ""]
    named = {frozenset((e["source"], e["target"])) for e in g.relations}
    pool = [e for e in g.co if frozenset((e["source"], e["target"])) not in named]
    ids = {x for e in pool for x in (e["source"], e["target"])}
    # Each rule against its own candidates: the old rule also drew the pairs that have a named relation
    # a second time; the new rules draw those as the relation only.
    rules = {"old rule (linear quota, Newman order, both ends need room)": (lambda lv: old_select(g, g.co, lv), g.co),
             "mutual: among the K strongest of both ends": (lambda lv: select(g, pool, lv, "both ends"), pool),
             "either end (chosen)": (lambda lv: select(g, pool, lv, "either end"), pool)}
    out += ["Whole graph, all entities. Of all and evidence: share of the rule's candidates and of their shared passages. "
            "Lost: links drawn at one level and not at the next higher one (should be 0).", ""]
    for name, (fn, candidates) in rules.items():
        total = sum(e["count"] for e in candidates)
        out += [f"**{name}**", "", "| level | links | of all | evidence | most on one entity | entities without a link |", "|---|---|---|---|---|---|"]
        before, lost = None, 0
        for lv in LEVELS:
            s = fn(lv)
            sid = {e["id"] for e in s}
            per = collections.Counter(x for e in s for x in (e["source"], e["target"]))
            if before is not None:
                lost += len(before - sid)
            before = sid
            out.append(f"| {lv:.1f} | {len(s)} | {100 * len(s) / len(candidates):.1f}% | {100 * sum(e['count'] for e in s) / total:.1f}% | "
                       f"{max(per.values())} | {sum(per[u] == 0 for u in ids)} |")
        out += ["", f"Lost when the level rises: {lost}.", ""]
    linked = {x for e in g.co + g.relations for x in (e["source"], e["target"])}
    top = set(sorted(linked, key=lambda i: (-g.freq.get(i, 0), i))[:MAP_SCOPE])
    inside = [e for e in g.co if e["source"] in top and e["target"] in top]
    rel = [e for e in g.relations if e["source"] in top and e["target"] in top]
    out += [f"### The map's default scope ({MAP_SCOPE} most discussed)", "",
            f"{len(inside)} pairs discussed together inside it and {len(rel)} named relations, which are always drawn.", "",
            "| choice | level | discussed together | entities without a link | most lines on one entity |", "|---|---|---|---|---|"]

    def row(name, lv, chosen):
        s = [e for e in chosen if e["source"] in top and e["target"] in top]
        per = collections.Counter(x for e in s + rel for x in (e["source"], e["target"]))
        return f"| {name} | {lv} | {len(s)} | {sum(per[u] == 0 for u in top)} | {max(per.values())} |"
    out.append(row("old rule, on the whole graph, then cut", "10%", old_select(g, g.co, 0.1)))
    for lv in (0.3, 0.4, 0.5):
        out.append(row("either end, on the whole graph, then cut", lv, select(g, pool, lv, "either end")))
    for lv in (0.3, 0.4, 0.5):
        out.append(row("either end, inside the scope (chosen)", lv, select(g, [e for e in pool if e["source"] in top and e["target"] in top], lv, "either end")))
    out.append("")
    return out


VIEW_PREDICATE, VIEW_LEVEL = "view_on", 0.1  # strength.ts


def co_level(level):
    return max(0.0, (level - VIEW_LEVEL) / (1 - VIEW_LEVEL))


def tiers(g: Graph):
    """The slider's tiers: step 0 specific relations, step 1 adds views, later steps discussed together."""
    linked = {x for e in g.co + g.relations for x in (e["source"], e["target"])}
    top = set(sorted(linked, key=lambda i: (-g.freq.get(i, 0), i))[:MAP_SCOPE])
    rel = [e for e in g.relations if e["source"] in top and e["target"] in top]
    named = {frozenset((e["source"], e["target"])) for e in g.relations}
    pool = [e for e in g.co if e["source"] in top and e["target"] in top and frozenset((e["source"], e["target"])) not in named]
    out = [f"## Tiers on the map's default scope ({MAP_SCOPE} most discussed)", "",
           "Step 0 draws the specific named relations, step 1 adds `view_on`, steps 2 to 10 add discussed together "
           "with t = (level − 0.1) / 0.9 in the allowance.", "",
           "| step | specific | views | discussed together | entities without a link | most lines on one entity |", "|---|---|---|---|---|---|"]
    for step in range(11):
        level = step / 10
        r = [e for e in rel if level >= VIEW_LEVEL - 1e-9 or e["predicate"] != VIEW_PREDICATE]
        c = select(g, pool, co_level(level), "either end") if level > VIEW_LEVEL + 1e-9 else []
        per = collections.Counter(x for e in r + c for x in (e["source"], e["target"]))
        out.append(f"| {step} | {sum(e['predicate'] != VIEW_PREDICATE for e in r)} | {sum(e['predicate'] == VIEW_PREDICATE for e in r)} | "
                   f"{len(c)} | {sum(per[u] == 0 for u in top)} | {max(per.values()) if per else 0} |")
    spec, view = collections.defaultdict(set), collections.defaultdict(set)
    for e in g.relations:
        d = view if e["predicate"] == VIEW_PREDICATE else spec
        d[e["source"]].add(e["target"])
        d[e["target"]].add(e["source"])
    only_view = [u for u in view if not spec[u]]
    types = collections.Counter(g.entities[u]["type"] for u in only_view)
    out += ["", f"{len(only_view)} of {len(set(spec) | set(view))} entities with named relations have only views "
            f"({', '.join(f'{t} {n}' for t, n in types.most_common(3))}): they show no line at step 0.", "",
            "A selected entity, partners shown per step (specific / + views / + discussed together):", "",
            "| entity | step 0 | step 1 | step 2 | step 4 | step 10 |", "|---|---|---|---|---|---|"]
    allp = collections.defaultdict(set)
    for e in g.co + g.relations:
        allp[e["source"]].add(e["target"])
        allp[e["target"]].add(e["source"])
    for u in sorted(allp, key=lambda u: -len(allp[u]))[:6]:
        s0 = len(spec[u])
        s1 = len(spec[u] | view[u])
        rest = len(allp[u]) - s1
        cells = [s0, s1, *(s1 + budget(rest, co_level(st_ / 10)) for st_ in (2, 4, 10))]
        out.append(f"| {g.entities[u]['label']} | " + " | ".join(map(str, cells)) + " |")
    out.append("")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("data", type=Path, help="app data folder, for example web/public/data")
    parser.add_argument("--no-stability", action="store_true", help="skip leaving out each episode (the slowest part)")
    args = parser.parse_args()
    g = Graph(args.data)
    head, deg = profile(g)
    summary = json.loads((args.data / "summary.json").read_text()) if (args.data / "summary.json").exists() else {}
    lines = ["# Which links are drawn: evaluation", "", f"Data: `{args.data}` ({summary.get('co_discussed_edges', len(g.co))} pairs).", "", *head, *scores(g)]
    if not args.no_stability:
        lines += stability(args.data, g)
    lines += [*budgets(deg), *selection(g), *tiers(g)]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
