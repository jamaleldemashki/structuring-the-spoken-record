"""Compares which "discussed together" pairs the map may draw (qualification policies) and how the
eligible ones are ordered (ranking orders), on a real export. Read-only.

    python scripts/context_policy_eval.py export/<id>-web [--json out.json] [--examples out.md]

Everything is computed from the app data alone (edges.json with its sentence gaps, entities.json,
passages.json), so the numbers describe what the app can see. Each policy is a rule over the
evidence of one pair; none of them deletes anything, they only say which pairs are eligible.

  population      how many pairs each policy keeps, by closeness and by repeated support
  structure       degree, isolated topics, components and density over one fixed node population
                  (every topic with at least one stored link), for contextual links alone, named
                  relations alone and both together
  classes         for the pairs of each evidence class found in one half of the episodes, the share
                  that is named together again in the other half, against what the two topics'
                  frequencies alone would give (lift); this checks the classes, not a gold standard
  orders          ranking orders within the eligible pairs of the chosen policy, judged by proxies:
                  recurrence of the top three in the other half (observed, expected from frequency,
                  lift), hubs among the top three, named relations among the top three
  paths           whether a chain of links joins representative pairs of topics, and how long it is

None of these says that a pair is right or meaningful. They show what each rule keeps and favours.
"""

import argparse
import json
import math
import random
import statistics
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from quality_report import app_file  # noqa: E402
from spoken_record.contextual import ContextualPolicy, qualify, summarize  # noqa: E402
from spoken_record.graph import FAR, association, sentence_of  # noqa: E402
from spoken_record.passages import sentence_boundaries  # noqa: E402

# A sentence that names this many topics or more is read as a list ("Plato, Aristotle, the Stoics
# and the Epicureans"): naming two in it is weaker than naming two in a sentence about them.
LIST_NAMES = 5


class Data:
    def __init__(self, export: Path):
        self.edges = app_file(export, "edges.json")
        self.entities = app_file(export, "entities.json")
        self.passages = app_file(export, "passages.json")
        self.entity = {e["id"]: e for e in self.entities}
        self.episode_of = {p["id"]: p["episode_id"] for p in self.passages}
        self.index_of = {p["id"]: p["index"] for p in self.passages}
        self.co = [e for e in self.edges if e["kind"] == "co_discussed"]
        self.named = [e for e in self.edges if e["kind"] == "relation"]
        self.nodes = sorted({x for e in self.edges for x in (e["source"], e["target"])})
        self.gaps = all("gaps" in e for e in self.co)
        number = {e: i for i, e in enumerate(sorted({p["episode_id"] for p in self.passages}))}
        self.half = {p["id"]: number[p["episode_id"]] % 2 for p in self.passages}
        partners = {x for e in self.co for x in (e["source"], e["target"])}
        self.passages_of = {e["id"]: {o["passage_id"] for o in e["occurrences"]} for e in self.entities}
        # Per passage and sentence the topics that can be discussed together, to find lists.
        bounds = {p["id"]: sentence_boundaries(p.get("text", ""), "en") for p in self.passages}
        self.sentence_names = defaultdict(lambda: defaultdict(set))
        self.sentences_of = defaultdict(lambda: defaultdict(set))
        for e in self.entities:
            if e["id"] not in partners:
                continue
            for o in e["occurrences"]:
                b = bounds[o["passage_id"]]
                s = sentence_of(b, o["start"]) if b else -1
                self.sentence_names[o["passage_id"]][s].add(e["id"])
                self.sentences_of[e["id"]][o["passage_id"]].add(s)
        self.crowd = {pid: len(set().union(*by.values())) for pid, by in self.sentence_names.items()}

    def in_list_only(self, edge: dict, pid: str) -> bool:
        """The two are named in one sentence of this passage only in sentences that list many topics."""
        shared = self.sentences_of[edge["source"]][pid] & self.sentences_of[edge["target"]][pid]
        return bool(shared) and min(len(self.sentence_names[pid][s]) for s in shared) >= LIST_NAMES

    def pair(self, edge: dict, keep=None) -> dict | None:
        """The evidence of a pair inside the passages ``keep`` lets through, summarized."""
        keep = keep or (lambda pid: True)
        pieces = [(pid, edge["gaps"][i] if "gaps" in edge else None) for i, pid in enumerate(edge["evidence"]) if keep(pid)]
        if not pieces:
            return None
        s = summarize([p for p, _ in pieces], [g for _, g in pieces] if "gaps" in edge else None, self.episode_of)
        s["discussions"] = discussions([p for p, _ in pieces], self.episode_of, self.index_of)
        # Closeness that does not come from a list of names (policy F1).
        unlisted = [g if not (g == 0 and self.in_list_only(edge, p)) else FAR for p, g in pieces if g is not None]
        s["gap_unlisted"] = min(unlisted) if unlisted else None
        s["weight"] = sum(1 / (self.crowd.get(p, 2) - 1) for p, _ in pieces if self.crowd.get(p, 0) > 1)
        s["id"], s["source"], s["target"] = edge["id"], edge["source"], edge["target"]
        s["gaps_by_passage"] = pieces
        return s


def discussions(passages: list[str], episode_of: dict[str, str], index_of: dict[str, int]) -> int:
    """How many separate stretches of talk the passages form: passages that follow each other in one
    episode are one stretch (policy B2)."""
    by_episode = defaultdict(list)
    for pid in set(passages):
        by_episode[episode_of[pid]].append(index_of[pid])
    return sum(1 + sum(b - a > 1 for a, b in zip(sorted(i), sorted(i)[1:])) for i in by_episode.values())


B = ContextualPolicy(near_gap=1, repeated_passages=2)
POLICIES = {
    "A: every stored pair": lambda s: True,
    "B: near, or 2+ passages": lambda s: qualify(s, B) != "weak",
    "B2: near, or 2+ separate discussions": lambda s: s["gap"] is None or s["gap"] <= 1 or s["discussions"] >= 2,
    "C: near, or 2+ episodes": lambda s: s["gap"] is None or s["gap"] <= 1 or s["episodes"] >= 2,
    "D: near only": lambda s: s["gap"] is None or s["gap"] <= 1,
    "E: one sentence only": lambda s: s["gap"] is None or s["gap"] == 0,
    "F1: B, closeness from lists of names not counted": lambda s: s["gap_unlisted"] is None or s["gap_unlisted"] <= 1 or s["count"] >= 2,
}


def local_adaptive(rows: list[dict], score) -> set[str]:
    """Policy F2: B, and a topic without any B pair keeps its one strongest other pair."""
    kept = {r["id"] for r in rows if POLICIES["B: near, or 2+ passages"](r)}
    has = defaultdict(bool)
    for r in rows:
        if r["id"] in kept:
            has[r["source"]] = has[r["target"]] = True
    best = {}
    for r in rows:
        for end in (r["source"], r["target"]):
            if not has[end] and (end not in best or score(r) > score(best[end])):
                best[end] = r
    return kept | {r["id"] for r in best.values()}


def frequency(data: Data, keep=None) -> dict[str, int]:
    keep = keep or (lambda pid: True)
    return {cid: sum(map(keep, pids)) for cid, pids in data.passages_of.items()}


def describe(rows: list[dict]) -> dict:
    n = len(rows)
    count = Counter(min(r["count"], 6) for r in rows)
    episodes = Counter(min(r["episodes"], 6) for r in rows)
    same = Counter(min(r["same"], 6) for r in rows)
    return {"pairs": n, "same_sentence": sum(r["gap"] == 0 for r in rows), "adjacent": sum(r["gap"] == 1 for r in rows),
            "further": sum(r["gap"] == FAR for r in rows), "gaps_unknown": sum(r["gap"] is None for r in rows),
            "one_passage": sum(r["count"] == 1 for r in rows), "several_passages": sum(r["count"] >= 2 for r in rows),
            "several_episodes": sum(r["episodes"] >= 2 for r in rows),
            "passages_distribution": {("6+" if k == 6 else str(k)): v for k, v in sorted(count.items())},
            "episodes_distribution": {("6+" if k == 6 else str(k)): v for k, v in sorted(episodes.items())},
            "same_sentence_passages_distribution": {("6+" if k == 6 else str(k)): v for k, v in sorted(same.items())}}


def components(nodes: list[str], links: list[tuple[str, str]]) -> list[int]:
    parent = {n: n for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in links:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    sizes = Counter(find(n) for n in nodes)
    return sorted(sizes.values(), reverse=True)


def structure(data: Data, links: list[tuple[str, str]]) -> dict:
    """Measures over the fixed node population (every topic with a stored link), so policies compare."""
    nodes = data.nodes
    pairs = {tuple(sorted(link)) for link in links}
    degree = Counter()
    for a, b in pairs:
        degree[a] += 1
        degree[b] += 1
    degrees = [degree[n] for n in nodes]
    connected = [n for n in nodes if degree[n]]
    sizes = [s for s in components(nodes, list(pairs)) if s > 1]
    concepts = [n for n in nodes if data.entity[n]["type"] == "Concept"]
    by_type = Counter(tuple(sorted((data.entity[a]["type"], data.entity[b]["type"]))) for a, b in pairs)
    return {"nodes": len(nodes), "links": len(pairs), "connected": len(connected), "isolated": len(nodes) - len(connected),
            "isolated_concepts": sum(not degree[n] for n in concepts), "concepts": len(concepts),
            "mean_degree": round(sum(degrees) / len(nodes), 2), "median_degree": statistics.median(degrees),
            "median_degree_connected": statistics.median([degree[n] for n in connected]) if connected else 0,
            "max_degree": max(degrees), "degree_quantiles": [sorted(degrees)[int(q * (len(degrees) - 1))] for q in (0.5, 0.9, 0.99)],
            "components": len(sizes), "largest_component": sizes[0] if sizes else 0,
            "density": round(2 * len(pairs) / (len(nodes) * (len(nodes) - 1)), 6),
            "by_type": {f"{a}-{b}": v for (a, b), v in by_type.most_common(8)}}


def expected_recurrence(fu: int, fv: int, passages: int) -> float:
    """The chance that two topics named in fu and fv of the passages share one of them by chance
    (independent placement, Poisson approximation of the shared count)."""
    return 1 - math.exp(-fu * fv / passages) if passages else 0.0


STRATA = (0.01, 0.03, 0.1, 0.3)


def stratum(p: float) -> str:
    low = max([0, *[x for x in STRATA if x <= p]])
    high = min([1, *[x for x in STRATA if x > p]])
    return f"{low:.0%} to {high:.0%}"


def class_recurrence(data: Data, policy: ContextualPolicy) -> dict:
    """Per evidence class found in one half of the episodes: how many pairs, the share named together
    again in the other half, the share chance would give, their ratio (lift) and the excess over
    chance as a share of what chance leaves (observed - expected) / (1 - expected). The two read
    differently when chance is high, so both are given, and the same within bands of chance
    (``strata``), where frequent and rare topics are not mixed. Close pairs named in one sentence
    only in lists of names are counted apart as well. Both directions summed."""
    out = defaultdict(lambda: [0, 0, 0.0])
    strata = defaultdict(lambda: [0, 0, 0.0])
    for train_half in (0, 1):
        train = lambda pid, h=train_half: data.half[pid] == h  # noqa: E731
        test = lambda pid, h=train_half: data.half[pid] != h  # noqa: E731
        f_test = frequency(data, test)
        n_test = sum(map(test, data.episode_of))
        again = {e["id"] for e in data.co if any(map(test, e["evidence"]))}
        for e in data.co:
            s = data.pair(e, train)
            if s is None:
                continue
            kind = qualify(s, policy)
            listed = kind == "close" and s["gap_unlisted"] != 0
            chance = expected_recurrence(f_test[e["source"]], f_test[e["target"]], n_test)
            for name in (kind, "all", *(["close, in lists only"] if listed else []), *(["close, not only in lists"] if kind == "close" and not listed else []),
                         *([f"repeated, {'one stretch of talk' if s['discussions'] == 1 else 'one episode, separate stretches' if s['episodes'] == 1 else 'several episodes'}"]
                           if kind == "repeated" else [])):
                row = out[name]
                row[0] += 1
                row[1] += e["id"] in again
                row[2] += chance
            row = strata[(stratum(chance), kind)]
            row[0] += 1
            row[1] += e["id"] in again
            row[2] += chance

    def judged(n, hits, exp):
        return {"pairs": n, "again": round(hits / n, 4), "expected": round(exp / n, 4), "lift": round(hits / exp, 2),
                "excess": round((hits / n - exp / n) / (1 - exp / n), 4)}
    return {"classes": {name: judged(*row) for name, row in sorted(out.items())},
            "strata": {f"{band} | {kind}": judged(*row) for (band, kind), row in sorted(strata.items())}}


def weighted_count(s: dict, decay: float, per_episode: bool = False) -> float:
    """Shared passages, each counted by how close the two names stand in it: 1 in one sentence,
    decay in adjacent sentences, decay squared further apart. Per episode only its closest passage."""
    if s["gap"] is None:
        return s["count"]
    if not per_episode:
        return sum(decay ** (FAR if g is None else g) for _, g in s["gaps_by_passage"])
    best = {}
    for pid, g in s["gaps_by_passage"]:
        e = s["episode_of"](pid)
        best[e] = max(best.get(e, 0), decay ** (FAR if g is None else g))
    return sum(best.values())


def orders(data: Data):
    ep = data.episode_of.get
    return {
        "score only (before ADR-0014)": lambda s, fu, fv: (association(s["count"], fu, fv), s["count"], s["weight"]),
        "closest sentence first, then score (current)": lambda s, fu, fv: (-(s["gap"] if s["gap"] is not None else FAR),
                                                                          association(s["count"], fu, fv), s["count"], s["weight"]),
        "near first, then score": lambda s, fu, fv: (s["gap"] is None or s["gap"] <= 1, association(s["count"], fu, fv), s["count"], s["weight"]),
        "near first, then proximity-weighted score, decay 1/4": lambda s, fu, fv: (s["gap"] is None or s["gap"] <= 1,
                                                                                 association(weighted_count(s, 0.25), fu, fv), s["count"], s["weight"]),
        "proximity-weighted score, decay 1/2": lambda s, fu, fv: (association(weighted_count(s, 0.5), fu, fv), s["count"], s["weight"]),
        "proximity-weighted score, decay 1/4": lambda s, fu, fv: (association(weighted_count(s, 0.25), fu, fv), s["count"], s["weight"]),
        "proximity-weighted score, decay 1/2, closest passage per episode":
            lambda s, fu, fv: (association(weighted_count({**s, "episode_of": ep}, 0.5, True), fu, fv), s["count"], s["weight"]),
    }


def ranked(rows: list[dict], key, freq: dict[str, int]) -> dict[str, list[tuple[str, dict]]]:
    lists = defaultdict(list)
    for r in rows:
        k = key(r, freq[r["source"]], freq[r["target"]])
        lists[r["source"]].append((k, r["id"], r["target"], r))
        lists[r["target"]].append((k, r["id"], r["source"], r))
    out = {}
    for entity, items in lists.items():
        items.sort(key=lambda item: (tuple(-x for x in item[0]), item[1]))
        out[entity] = [(p, r) for _, _, p, r in items]
    return out


def judge_order(data: Data, eligible, key, k: int = 3) -> dict:
    """Recurrence of the top k (both halves), hubs and named relations among the top k (whole archive)."""
    hubs = {e["id"] for e in sorted(data.entities, key=lambda e: -e["mention_count"])[:50]}
    related = defaultdict(set)
    for e in data.named:
        if e.get("predicate") != "view_on":
            related[e["source"]].add(e["target"])
            related[e["target"]].add(e["source"])
    rows = [s for e in data.co if (s := data.pair(e)) and eligible(s)]
    lists = ranked(rows, key, frequency(data))
    top_n = top_hubs = top_one = top_near = hit = judged = 0
    mrr = 0.0
    for entity, partners in lists.items():
        top = partners[:k]
        top_n += len(top)
        top_hubs += sum(p in hubs for p, _ in top)
        top_one += sum(r["count"] == 1 for _, r in top)
        top_near += sum(r["gap"] is not None and r["gap"] <= 1 for _, r in top)
        wanted = related.get(entity, set()) & {p for p, _ in partners}
        if wanted:
            judged += 1
            rank = next(i for i, (p, _) in enumerate(partners, 1) if p in wanted)
            hit += rank <= k
            mrr += 1 / rank
    # An inversion: a partner from one passage among the top k while a partner that is near and named
    # together in at least three episodes is not.
    inversions = sum(any(r["count"] == 1 for _, r in partners[:k]) and any(r["episodes"] >= 3 and r["gap"] is not None and r["gap"] <= 1
                                                                         for _, r in partners[k:]) for partners in lists.values())
    hits = total = 0
    expected = 0.0
    rare_hits = rare_total = 0
    rare_expected = 0.0
    for train_half in (0, 1):
        train = lambda pid, h=train_half: data.half[pid] == h  # noqa: E731
        test = lambda pid, h=train_half: data.half[pid] != h  # noqa: E731
        f_train, f_test = frequency(data, train), frequency(data, test)
        n_test = sum(map(test, data.episode_of))
        half_rows = [s for e in data.co if (s := data.pair(e, train)) and eligible(s)]
        again = defaultdict(set)
        for e in data.co:
            if any(map(test, e["evidence"])):
                again[e["source"]].add(e["target"])
                again[e["target"]].add(e["source"])
        for entity, partners in ranked(half_rows, key, f_train).items():
            if f_test.get(entity) and len(partners) > k:
                for p, _ in partners[:k]:
                    chance = expected_recurrence(f_test[entity], f_test[p], n_test)
                    hits += p in again[entity]
                    expected += chance
                    total += 1
                    if p not in hubs:
                        rare_hits += p in again[entity]
                        rare_expected += chance
                        rare_total += 1
    return {"recurs_at_3": round(hits / total, 4), "expected_at_3": round(expected / total, 4),
            "lift_at_3": round(hits / expected, 3), "excess_at_3": round((hits - expected) / (total - expected), 4),
            "recurs_at_3_without_hubs": round(rare_hits / rare_total, 4), "expected_without_hubs": round(rare_expected / rare_total, 4),
            "inversions": inversions, "entities": len(lists), "hubs_in_top_3": round(top_hubs / top_n, 4),
            "one_passage_in_top_3": round(top_one / top_n, 4), "near_in_top_3": round(top_near / top_n, 4),
            "relation_hit_at_3": round(hit / judged, 4), "relation_mrr": round(mrr / judged, 4), "judged": judged}


def paths(data: Data, eligible_ids: set[str], seed: int = 0) -> dict:
    """Breadth-first chains over named relations and the eligible contextual links, between pairs
    among the 30 most named topics and random pairs of the 150 most named and of the next 850."""
    adj = defaultdict(set)
    for e in data.named:
        adj[e["source"]].add(e["target"])
        adj[e["target"]].add(e["source"])
    for e in data.co:
        if e["id"] in eligible_ids:
            adj[e["source"]].add(e["target"])
            adj[e["target"]].add(e["source"])
    top = sorted(data.nodes, key=lambda n: (-data.entity[n]["mention_count"], n))
    rng = random.Random(seed)
    groups = {"top 30, every pair": [(a, b) for i, a in enumerate(top[:30]) for b in top[i + 1:30]],
              "top 150, 200 random pairs": [tuple(rng.sample(top[:150], 2)) for _ in range(200)],
              "ranks 151 to 1000, 200 random pairs": [tuple(rng.sample(top[150:1000], 2)) for _ in range(200)]}
    out = {}
    for name, pairs in groups.items():
        by_source = defaultdict(set)
        for a, b in pairs:
            by_source[a].add(b)
        lengths = []
        for a, targets in by_source.items():
            dist = {a: 0}
            queue = deque([a])
            left = set(targets)
            while queue and left:
                u = queue.popleft()
                for v in adj[u]:
                    if v not in dist:
                        dist[v] = dist[u] + 1
                        left.discard(v)
                        queue.append(v)
            lengths += [dist.get(b) for b in targets]
        found = [x for x in lengths if x is not None]
        out[name] = {"pairs": len(lengths), "joined": len(found), "mean_hops": round(sum(found) / len(found), 2) if found else None,
                     "hops": dict(sorted(Counter(found).items()))}
    return out


def evaluate(data: Data) -> dict:
    t0 = time.time()
    rows = [s for e in data.co if (s := data.pair(e))]
    score = lambda r: (association(r["count"], len(data.passages_of[r["source"]]), len(data.passages_of[r["target"]])), r["id"])  # noqa: E731
    report = {"export": {"pairs": len(rows), "named": len(data.named), "nodes": len(data.nodes), "gaps": data.gaps,
                         "list_sentence_names": LIST_NAMES}, "policies": {}}
    named_links = [(e["source"], e["target"]) for e in data.named]
    report["named_alone"] = structure(data, named_links)
    eligible_sets = {name: {r["id"] for r in rows if rule(r)} for name, rule in POLICIES.items()}
    eligible_sets["F2: B, and a topic without any keeps its strongest other pair"] = local_adaptive(rows, score)
    by_id = {r["id"]: r for r in rows}
    baseline_top = ranked(rows, orders(data)["closest sentence first, then score (current)"], frequency(data))
    for name, ids in eligible_sets.items():
        kept = [by_id[i] for i in sorted(ids)]
        links = [(r["source"], r["target"]) for r in kept]
        lost_all = [n for n, partners in baseline_top.items() if not any(r["id"] in ids for _, r in partners)]
        preserved = {k: round(sum(r["id"] in ids for partners in baseline_top.values() for _, r in partners[:k])
                                / sum(len(partners[:k]) for partners in baseline_top.values()), 4) for k in (3, 10)}
        report["policies"][name] = {
            **describe(kept), "excluded": len(rows) - len(kept), "reduction": round(1 - len(kept) / len(rows), 4),
            "contextual_alone": structure(data, links), "combined": structure(data, links + named_links),
            "topics_losing_every_contextual_partner": len(lost_all),
            "of_them_concepts": sum(data.entity[n]["type"] == "Concept" for n in lost_all),
            "of_them_without_named_relation": len(set(lost_all) - {x for link in named_links for x in link}),
            "their_mentions": dict(sorted(Counter(min(data.entity[n]["mention_count"], 5) for n in lost_all).items())),
            "their_episodes": dict(sorted(Counter(min(len(data.entity[n]["episode_ids"]), 3) for n in lost_all).items())),
            "current_top_preserved": preserved}
    report["classes"] = {"B": class_recurrence(data, B)}
    chosen = ContextualPolicy()
    report["chosen_policy"] = chosen.model_dump()
    report["orders"] = {}
    for population, rule in (("eligible under the chosen policy", lambda s: qualify(s, chosen) != "weak"),
                             ("every stored pair", lambda s: True)):
        report["orders"][population] = {name: judge_order(data, rule, key) for name, key in orders(data).items()}
    report["paths"] = {name: paths(data, ids) for name, ids in eligible_sets.items()
                       if name[0] in "ABD" or name.startswith("B2")}
    report["seconds"] = round(time.time() - t0, 1)
    return report


EXAMPLES = ("Aristotle", "Plato", "Thomas Aquinas", "Christian Augustine", "al-Avicenna", "William of Ockham", "free will",
            "knowledge", "metaphysics", "reason", "virtue", "truth", "soul", "faith")


def snippet(data: Data, edge: dict, pid: str, width: int = 70) -> str:
    """The words around the two names in one passage, each name in **bold**."""
    text = next(p for p in data.passages if p["id"] == pid).get("text", "")
    spans = {cid: [(o["start"], o["end"]) for o in data.entity[cid]["occurrences"] if o["passage_id"] == pid]
             for cid in (edge["source"], edge["target"])}
    first, other = min(((a, b) for a in spans[edge["source"]] for b in spans[edge["target"]]), key=lambda ab: abs(ab[0][0] - ab[1][0]))
    pieces = []
    for a, b in sorted({first, other}):
        pieces.append(text[max(0, a - width):a] + "**" + text[a:b] + "**" + text[b:b + width])
    return " ... ".join(" ".join(piece.split()) for piece in pieces)


def examples(data: Data, policy: ContextualPolicy) -> str:
    """For named topics and a few less discussed ones: the strongest partners with every pair and with
    the eligible ones (the current order), what the rule removes, and passages of removed pairs."""
    key = orders(data)["closest sentence first, then score (current)"]
    rows = [s for e in data.co if (s := data.pair(e))]
    freq = frequency(data)
    before = ranked(rows, key, freq)
    after = ranked([r for r in rows if qualify(r, policy) != "weak"], key, freq)
    by_label = defaultdict(list)
    for e in data.entities:
        by_label[e["label"]].append(e)
    chosen = [max(by_label[name], key=lambda e: e["mention_count"]) for name in EXAMPLES if by_label.get(name)]
    # Less discussed topics, by a rule: the person and the concept at the 90th and 75th percentile
    # of mentions among those with "discussed together" pairs.
    for kind in ("Person", "Concept"):
        pool = sorted((e for e in data.entities if e["type"] == kind and e["id"] in before), key=lambda e: (e["mention_count"], e["id"]))
        chosen += [pool[int(q * (len(pool) - 1))] for q in (0.9, 0.75)]
    edge_of = {e["id"]: e for e in data.co}
    label = lambda cid: data.entity[cid]["label"]  # noqa: E731
    describe_pair = lambda r: f"{r['count']} p, {r['episodes']} ep, closest {'?' if r['gap'] is None else r['gap']}"  # noqa: E731
    lines = ["# Representative pairs before and after the rule", "",
             "Generated by `scripts/context_policy_eval.py --examples`. Order: closest sentence first, then score",
             "(unchanged). 'p' passages, 'ep' episodes, 'closest' the sentence gap (0 one sentence, 1 adjacent, 2 further).", ""]
    for e in chosen:
        old, new = before.get(e["id"], []), after.get(e["id"], [])
        removed = [r for _, r in old if qualify(r, policy) == "weak"]
        lines += [f"## {e['label']} ({e['type']}, {e['mention_count']} mentions, {len(e['episode_ids'])} episodes)", "",
                  f"Partners: {len(old)} stored, {len(new)} eligible, {len(removed)} weak left out.", "",
                  "| rank | every pair (before) | eligible pairs (after) |", "|---:|---|---|"]
        for i in range(5):
            cell = lambda lst: f"{label(lst[i][0])} ({describe_pair(lst[i][1])})" if i < len(lst) else ""  # noqa: E731
            lines.append(f"| {i + 1} | {cell(old)} | {cell(new)} |")
        top10_old, top10_new = {p for p, _ in old[:10]}, {p for p, _ in new[:10]}
        promoted = [label(p) for p, _ in new[:10] if p not in top10_old]
        lines += ["", f"Top 10 changed: {len(top10_old - top10_new)} left, newly in: {', '.join(promoted) or 'none'}."]
        if removed:
            strongest = sorted(removed, key=lambda r: (-association(r["count"], freq[r["source"]], freq[r["target"]]), r["id"]))[:3]
            lines += ["", "Strongest weak pairs left out (by score):", ""]
            for r in strongest:
                other = r["target"] if r["source"] == e["id"] else r["source"]
                pid = r["gaps_by_passage"][0][0]
                lines.append(f"- {label(other)} ({data.entity[other]['mention_count']} mentions): {snippet(data, edge_of[r['id']], pid)}")
        lines.append("")
    return "\n".join(lines)


def table(report: dict) -> str:
    lines = ["| policy | eligible | excluded | reduction | one passage | 2+ episodes | contextual: connected | isolated | isolated concepts | "
             "components | largest | mean degree | combined: isolated | topics losing every partner | current top 3 kept |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, p in report["policies"].items():
        c, b = p["contextual_alone"], p["combined"]
        lines.append(f"| {name} | {p['pairs']} | {p['excluded']} | {p['reduction']:.1%} | {p['one_passage']} | {p['several_episodes']} | "
                     f"{c['connected']} | {c['isolated']} | {c['isolated_concepts']} | {c['components']} | {c['largest_component']} | "
                     f"{c['mean_degree']} | {b['isolated']} | {p['topics_losing_every_contextual_partner']} | "
                     f"{p['current_top_preserved']['3']:.1%} |".replace("'3'", "3"))
    lines += ["", "| class (in one half) | pairs | named together again | expected from frequency | lift | excess |", "|---|---:|---:|---:|---:|---:|"]
    for name, row in report["classes"]["B"]["classes"].items():
        lines.append(f"| {name} | {row['pairs']} | {row['again']:.1%} | {row['expected']:.1%} | {row['lift']} | {row['excess']} |")
    lines += ["", "| chance band and class | pairs | again | expected | lift | excess |", "|---|---:|---:|---:|---:|---:|"]
    for name, row in report["classes"]["B"]["strata"].items():
        lines.append(f"| {name} | {row['pairs']} | {row['again']:.1%} | {row['expected']:.1%} | {row['lift']} | {row['excess']} |")
    for population, rows in report["orders"].items():
        lines += ["", f"Orders, {population}:", "",
                  "| order | recurs@3 | expected | lift | excess | recurs@3 without hubs | expected | inversions | hubs in top 3 | one passage in top 3 | near in top 3 | relation hit@3 | MRR |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for name, r in rows.items():
            lines.append(f"| {name} | {r['recurs_at_3']} | {r['expected_at_3']} | {r['lift_at_3']} | {r['excess_at_3']} | {r['recurs_at_3_without_hubs']} | "
                         f"{r['expected_without_hubs']} | {r['inversions']} | {r['hubs_in_top_3']} | "
                         f"{r['one_passage_in_top_3']} | {r['near_in_top_3']} | {r['relation_hit_at_3']} | {r['relation_mrr']} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("export", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--examples", type=Path, help="write representative pairs before and after as Markdown")
    args = parser.parse_args()
    data = Data(args.export)
    if args.examples:
        args.examples.write_text(examples(data, ContextualPolicy()) + "\n")
    report = evaluate(data)
    for p in report["policies"].values():
        p["current_top_preserved"] = {str(k): v for k, v in p["current_top_preserved"].items()}
    print(table(report))
    print(f"\n{report['seconds']} s")
    if args.json:
        args.json.write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
