"""Atlas: a terrain of concepts, with thinkers, schools and works among them, and its bridges.

Terrain. Concepts named in enough passages are placed by how alike they are, a weighted sum of
    name       cosine of their names (MPNet);
    context    cosine of what is said around them, with each passage's episode average taken
               away so that two concepts are not alike only because they share episodes;
    together   cosine of their PPMI rows: how they are named together, plus relations stated
               between them;
and laid out with t-SNE on 1 - likeness (fixed seed). Regions are Louvain communities of the
nearest-neighbour graph, at the finest resolution that gives no more than the maximum number of
regions; small communities join the region most of their neighbours are in. A region is named by
an area of philosophy (areas.py) when that area clearly leads among its concepts, otherwise by its
two concepts with most passages.

Other topics are placed afterwards at the weighted middle of the concepts named in their passages
(shared passages x how rare the concept is). Their place means "discussed with these ideas", not
"close in meaning".

Bridges. Links are the passages two topics share and the relations stated between them. A bridge
spreads its links over several territories more than others with about as many passages: the
participation coefficient (shrunk towards one territory), minus what a quadratic fit on
log(passages) predicts. A topic is a bridge when it is among the top in at least half of the
configurations (three link weightings x four territory definitions). Betweenness is reported only
for comparison: in this corpus it mostly follows how often a topic is mentioned.
"""

import math
from collections import Counter, defaultdict

import numpy as np

from spoken_record.views.centrality import betweenness, describe
from spoken_record.views.common import Archive, Unavailable, rounded, unit
from spoken_record.views_models import AtlasConfig

KIND = {"Person": "p", "School": "s", "Work": "w", "Concept": "c"}


def ranks(values) -> np.ndarray:
    order = np.argsort(values, kind="stable")
    out = np.empty(len(values))
    out[order] = np.arange(len(values))
    return out


def spearman(x, y) -> float:
    a, b = ranks(np.asarray(x)), ranks(np.asarray(y))
    return float(np.corrcoef(a, b)[0, 1]) if len(a) > 2 else 0.0


def likeness(archive: Archive, concepts: list[str], names: dict, passage_vectors: dict, config: AtlasConfig):
    index = {t: i for i, t in enumerate(concepts)}
    name = unit(np.array([names[t] for t in concepts]))
    by_episode = defaultdict(list)
    for p in archive.passages:
        by_episode[p["episode_id"]].append(passage_vectors[p["id"]])
    episode_mean = {k: np.mean(v, 0) for k, v in by_episode.items()}
    context = unit(np.array([np.mean([passage_vectors[p] - episode_mean[archive.passage[p]["episode_id"]]
                                      for p in archive.passages_of[t]], 0) for t in concepts]))
    counts = np.zeros((len(concepts), len(concepts)))
    for p in archive.passages:
        here = [index[t] for t in archive.topics_in.get(p["id"], ()) if t in index]
        for a in here:
            for b in here:
                if a != b:
                    counts[a, b] += 1
    for g in archive.relations:
        if g["source"] in index and g["target"] in index:
            a, b = index[g["source"]], index[g["target"]]
            counts[a, b] += config.stated_relation_weight
            counts[b, a] += config.stated_relation_weight
    with np.errstate(divide="ignore", invalid="ignore"):
        pmi = np.log((counts * counts.sum()) / (counts.sum(1, keepdims=True) @ counts.sum(0, keepdims=True)))
    pmi[~np.isfinite(pmi)] = 0
    together = unit(np.maximum(pmi, 0))
    parts = {"name": name @ name.T, "context": context @ context.T, "together": together @ together.T}
    total = sum(config.weights[k] * parts[k] for k in parts) / sum(config.weights.values())
    return total, parts, counts


def preservation(D, Y, k: int) -> dict:
    """How well the map keeps neighbourhoods (Venna and Kaski 2001), from the likeness distances
    ``D`` and the map positions ``Y``. Trustworthiness is low when the map puts concepts together
    that are not alike; continuity is low when it tears alike ones apart. Both are 1 for a perfect
    map and about 0.5 for a random one. ``by_chance`` is the share of the k nearest a random map
    would keep."""
    n = len(D)
    if n <= 2 * k + 2:
        return {"k": k, "trustworthiness": None, "continuity": None, "by_chance": None}
    on_map = ((Y[:, None] - Y[None]) ** 2).sum(-1)

    def rank_matrix(dist):
        d = dist.astype(float).copy()
        np.fill_diagonal(d, np.inf)
        order = np.argsort(d, axis=1, kind="stable")
        rank = np.empty_like(order)
        rank[np.arange(n)[:, None], order] = np.arange(n)[None, :] + 1
        return order[:, :k], rank

    near_d, rank_d = rank_matrix(D)
    near_y, rank_y = rank_matrix(on_map)
    scale = 2 / (n * k * (2 * n - 3 * k - 1))

    def penalty(near_in_one, rank_in_other):
        total = 0.0
        for i in range(n):
            r = rank_in_other[i, near_in_one[i]]
            total += float(np.clip(r - k, 0, None).sum())
        return 1 - scale * total

    return {"k": k, "trustworthiness": rounded(penalty(near_y, rank_d), 3), "continuity": rounded(penalty(near_d, rank_y), 3),
            "by_chance": rounded(k / (n - 1), 3)}


def louvain(graph, resolution: float, seed: int):
    import networkx as nx
    return nx.community.louvain_communities(graph, weight="weight", resolution=resolution, seed=seed)


def atlas(archive: Archive, config: AtlasConfig, area: dict, area_labels: dict, names: dict,
          passage_vectors: dict, placed: dict, schools: set, memo=None) -> dict:
    import networkx as nx
    from sklearn.manifold import TSNE

    concepts = [e["id"] for e in archive.of_type("Concept") if len(archive.passages_of[e["id"]]) >= config.min_passages]
    n = len(concepts)
    # The map is judged by how many of each concept's k nearest it keeps (preservation), which needs
    # more than 2k + 2 concepts; with fewer there is no map to judge, and t-SNE has no valid perplexity.
    if n <= 2 * config.neighbours + 2:
        raise Unavailable(f"too few concepts for a map: {n} are named in at least {config.min_passages} passages",
                          concepts=2 * config.neighbours + 3, found=n)
    at = {t: i for i, t in enumerate(concepts)}
    S, parts, counts = likeness(archive, concepts, names, passage_vectors, config)
    D = np.clip(1 - S, 0, None)
    np.fill_diagonal(D, 0)
    D = (D + D.T) / 2
    Y = TSNE(2, metric="precomputed", init="random", perplexity=min(config.perplexity, (n - 1) / 3),
             random_state=config.seed).fit_transform(D)
    Y = (Y - Y.min(0)) / (Y.max(0) - Y.min(0)).max() * 1000

    near = [[int(j) for j in np.argsort(-S[i], kind="stable") if j != i][:config.neighbours] for i in range(n)]
    d2 = ((Y[:, None] - Y[None]) ** 2).sum(-1)
    np.fill_diagonal(d2, np.inf)
    near_on_map = [list(np.argsort(d2[i], kind="stable")[:config.neighbours]) for i in range(n)]
    kept = [len(set(near[i]) & set(near_on_map[i])) / config.neighbours for i in range(n)]

    graph = nx.Graph()
    graph.add_nodes_from(range(n))
    for i in range(n):
        for j in near[i][:config.graph_neighbours]:
            graph.add_edge(i, j, weight=float(S[i, j]))
    chosen = None
    for resolution in config.resolutions:
        big = [c for c in louvain(graph, resolution, config.community_seed) if len(c) >= config.min_region]
        if len(big) <= config.max_regions:
            chosen = (resolution, sorted(big, key=lambda c: (-len(c), min(c))))
    if chosen is None:
        raise Unavailable(f"no community resolution gives at most {config.max_regions} regions of at least "
                          f"{config.min_region} concepts", resolutions=list(config.resolutions))
    region = {i: r for r, members in enumerate(chosen[1]) for i in members}
    for i in range(n):
        if i not in region:
            votes = Counter(region[j] for j in near[i] if j in region)
            region[i] = min(votes.items(), key=lambda x: (-x[1], x[0]))[0] if votes else 0

    def label(t):
        return archive.entity[t]["label"]

    regions = []
    for r in range(len(chosen[1])):
        members = [i for i in range(n) if region[i] == r]
        mix = Counter(area[concepts[i]] for i in members if area.get(concepts[i]))
        total = sum(mix.values()) or 1
        top = mix.most_common(2)
        landmarks = sorted(members, key=lambda i: (-len(archive.passages_of[concepts[i]]), concepts[i]))
        leads = bool(top) and top[0][1] / total >= config.area_lead_share and (len(top) < 2 or top[0][1] >= config.area_lead_ratio * top[1][1])
        regions.append({"name": area_labels[top[0][0]] if leads else " · ".join(label(concepts[i]) for i in landmarks[:2]),
                        "landmarks": [concepts[i] for i in landmarks[:4]], "size": len(members),
                        "areas": {a: round(c / total, 2) for a, c in mix.most_common()},
                        "x": rounded(np.median(Y[members, 0]), 1), "y": rounded(np.median(Y[members, 1]), 1),
                        "cohesion": rounded(np.mean([S[i, j] for i in members for j in members if i != j]) if len(members) > 1 else 1)})
    seen = Counter(r["name"] for r in regions)
    for r in regions:
        if seen[r["name"]] > 1:
            r["name"] = f"{r['name']}: {label(r['landmarks'][0])}"

    nodes = []
    for i, t in enumerate(concepts):
        votes = Counter(region[j] for j in near[i])
        nodes.append({"id": t, "kind": "c", "x": rounded(Y[i, 0], 1), "y": rounded(Y[i, 1], 1),
                      "passages": len(archive.passages_of[t]), "region": region[i],
                      "membership": {str(k): round(v / config.neighbours, 1) for k, v in sorted(votes.items())},
                      "area": area.get(t), "kept": kept[i],
                      "near": [[concepts[j], rounded(S[i, j]), rounded(parts["name"][i, j], 2), rounded(parts["context"][i, j], 2),
                                int(counts[i, j])] for j in near[i][:config.graph_neighbours]]})

    # Everyone else at the weighted middle of the concepts named in their passages.
    rarity = {t: math.log(len(archive.passages) / len(archive.passages_of[t])) for t in concepts}
    others, unplaced = [], 0
    for e in archive.of_type(*config.placed_types):
        if len(archive.passages_of[e["id"]]) < config.min_passages:
            continue
        w = Counter()
        for p in archive.passages_of[e["id"]]:
            for t in archive.topics_in.get(p, ()):
                if t in at:
                    w[t] += rarity[t]
        top = sorted(w.items(), key=lambda x: (-x[1], x[0]))[:config.anchors]
        if not top:
            unplaced += 1
            continue
        tw = sum(v for _, v in top)
        r = Counter()
        for t, v in top:
            r[region[at[t]]] += v
        others.append({"id": e["id"], "kind": KIND[e["type"]], "x": sum(Y[at[t], 0] * v for t, v in top) / tw,
                       "y": sum(Y[at[t], 1] * v for t, v in top) / tw, "passages": len(archive.passages_of[e["id"]]),
                       "region": min(r.items(), key=lambda x: (-x[1], x[0]))[0],
                       "membership": {str(k): round(v / tw, 1) for k, v in sorted(r.items())},
                       "anchors": [[t, round(v / tw, 2)] for t, v in top[:5]]})
    # Nudged apart, so that no two marks sit on each other.
    fixed = np.array([[d["x"], d["y"]] for d in nodes])
    moving = np.array([[o["x"], o["y"]] for o in others]).reshape(-1, 2)
    moving += np.random.default_rng(config.seed).normal(0, 2, moving.shape)
    # Only marks within the spacing push each other. A k-d tree finds them (a slightly wider ball, so
    # rounding never loses one); the same test then keeps exactly the marks the full comparison kept,
    # in the same order, so the positions are the same to the last bit.
    from scipy.spatial import cKDTree
    reach = config.spacing * (1 + 1e-9) + 1e-9
    for _ in range(config.spacing_rounds):
        everything = np.vstack([fixed, moving])
        tree = cKDTree(everything)
        for a in range(len(moving)):
            near = np.array(sorted(tree.query_ball_point(moving[a], reach)), dtype=np.int64)
            d = everything[near] - moving[a]
            dist = np.sqrt((d ** 2).sum(1))
            close = (dist < config.spacing) & (near != len(fixed) + a)
            if close.any():
                moving[a] -= (d[close] / np.maximum(dist[close, None], 0.5) * (config.spacing - dist[close, None]) * 0.3).sum(0)
    for o, (x, y) in zip(others, moving, strict=True):
        o["x"], o["y"] = rounded(x, 1), rounded(y, 1)
    nodes += others

    for d in nodes:
        periods, near_schools = set(), Counter()
        for p in archive.passages_of[d["id"]]:
            if p in placed:
                periods.update(placed[p]["weight"])
            for t in archive.topics_in.get(p, ()):
                if t in schools and t != d["id"]:
                    near_schools[t] += 1
        d["periods"] = sorted(periods)
        d["schools"] = [s for s, _ in sorted(near_schools.items(), key=lambda x: (-x[1], x[0]))[:6]]
        d["evidence"] = archive.passages_of[d["id"]][:config.passages_per_mark]

    anchors = {o["id"]: o["anchors"] for o in others}
    data = {"nodes": nodes, "regions": regions, "area_labels": area_labels, "unplaced": unplaced,
            "resolution": chosen[0], "kept": rounded(np.mean(kept), 2), "neighbours": config.neighbours,
            "preservation": preservation(D, Y, config.neighbours),
            "connect": config.connect.model_dump()}
    data.update(bridges(archive, config, nodes, concepts, region, graph, anchors, Y, memo))
    return data


WEIGHTINGS = {
    "count x ppmi": lambda d: d["n"] * max(0.1, d["pmi"]) + 2 * len(d["stated"]),
    "count": lambda d: d["n"] + 2 * len(d["stated"]),
    "ppmi": lambda d: max(0.0, d["pmi"]) + (1.0 if d["stated"] else 0.0),
}


def bridges(archive: Archive, config: AtlasConfig, nodes: list, concepts: list, region: dict, graph, anchors: dict, Y,
            memo=None) -> dict:
    """Bridges by participation, and betweenness beside them for comparison (views/centrality.py).
    ``memo`` (the model cache, optional) keeps exact betweenness for graphs that have not changed."""
    import networkx as nx

    ids = [d["id"] for d in nodes]
    inside, index = set(ids), {t: i for i, t in enumerate(ids)}
    size = {t: len(archive.passages_of[t]) for t in ids}
    links = {}
    for p in archive.passages:
        here = sorted(archive.topics_in.get(p["id"], set()) & inside)
        for i, a in enumerate(here):
            for b in here[i + 1:]:
                d = links.setdefault((a, b), {"n": 0, "stated": [], "evidence": [], "episodes": set()})
                d["n"] += 1
                d["evidence"].append(p["id"])
                d["episodes"].add(p["episode_id"])
    for (a, b), d in links.items():
        d["pmi"] = math.log(d["n"] * len(archive.passages) / (size[a] * size[b]))
    for g in archive.relations:
        if g["source"] in inside and g["target"] in inside:
            d = links.setdefault(tuple(sorted((g["source"], g["target"]))), {"n": 0, "pmi": 0.0, "stated": [], "evidence": [], "episodes": set()})
            d["stated"].append([g["source"], g["predicate"], g["evidence"][:config.evidence_per_link]])

    def weighted(name):
        g_ = nx.Graph()
        g_.add_nodes_from(ids)
        for (a, b), d in sorted(links.items()):
            w = WEIGHTINGS[name](d)
            if w > 0:
                g_.add_edge(a, b, weight=w)
        return g_

    def territories(by_concept):
        out = {concepts[i]: by_concept[i] for i in range(len(concepts))}
        for t, an in anchors.items():
            v = Counter()
            for c, w in an:
                v[out[c]] += w
            out[t] = min(v.items(), key=lambda x: (-x[1], x[0]))[0]
        return out

    definitions = {"atlas regions": territories(region)}
    for resolution in config.alternative_resolutions:
        cs = louvain(graph, resolution, config.community_seed)
        definitions[f"Louvain {resolution}"] = territories({i: k for k, c in enumerate(cs) for i in c})

    candidates = [t for t in ids if size[t] >= config.bridge_min_passages]
    # Participation is compared with a quadratic fit over the topics' sizes, which needs three of them.
    if len(candidates) < 3:
        raise Unavailable(f"too few topics for bridges: {len(candidates)} are named in at least "
                          f"{config.bridge_min_passages} passages", topics=3, found=len(candidates))
    logs = np.log([size[t] for t in candidates])

    def participation(g_, territory):
        alpha = config.shrinkage * float(np.median([d["weight"] for *_, d in g_.edges(data=True)]))
        out, sides = {}, {}
        for t in g_:
            total = Counter()
            for o, dd in g_[t].items():
                total[territory[o]] += dd["weight"]
            sides[t] = sorted(total.items(), key=lambda x: (-x[1], x[0]))
            if total:
                total[sides[t][0][0]] += alpha
            s = sum(total.values())
            out[t] = 1 - sum((v / s) ** 2 for v in total.values()) if s else 0.0
        return out, sides

    def beyond(P):
        coef = np.polyfit(logs, [P[t] for t in candidates], 2)
        return {t: P[t] - float(np.polyval(coef, math.log(size[t]))) for t in ids}

    evaluation, tops, results = [], {}, {}
    for name in WEIGHTINGS:
        g_ = weighted(name)
        between = betweenness(g_, config.betweenness, config.betweenness_samples, config.betweenness_seed, memo)
        for tname, territory in definitions.items():
            P, sides = participation(g_, territory)
            B = beyond(P)
            tops[(name, tname)] = sorted(candidates, key=lambda t: (-B[t], t))[:config.bridge_top]
            results[(name, tname)] = (P, B, sides, between)
            evaluation.append({"weighting": name, "territories": tname, "count": len(set(territory.values())),
                               "rho_betweenness": round(spearman(logs, [between[t] for t in candidates]), 2) if between else None,
                               "rho_participation": round(spearman(logs, [P[t] for t in candidates]), 2),
                               "rho_beyond": round(spearman(logs, [B[t] for t in candidates]), 2)})
    stable = Counter(t for top in tops.values() for t in top)
    configurations = len(tops)

    def jaccard(a, b):
        return len(set(a) & set(b)) / len(set(a) | set(b))

    lists = list(tops.values())
    default = ("count x ppmi", "atlas regions")
    P, B, sides, between = results[default]
    between_top = sorted(candidates, key=lambda t: (-between[t], t))[:config.bridge_top] if between else None
    between_rank = {t: i + 1 for i, t in enumerate(sorted(ids, key=lambda t: (-between[t], t)))} if between else {}
    g_ = weighted(default[0])
    mean_pmi = {t: float(np.mean([links[tuple(sorted((t, o)))]["pmi"] for o in g_[t]])) if g_[t] else 0.0 for t in ids}
    concept_pmi = [mean_pmi[t] for t in candidates if archive.entity[t]["type"] == "Concept"]
    low = np.quantile(concept_pmi, 0.25) if concept_pmi else -np.inf
    # Broad terms are named with almost everything and link little in particular.
    broad = {t for t in ids if (archive.entity[t]["type"] == "School" and not archive.entity[t].get("qid"))
             or (archive.entity[t]["type"] == "Concept" and mean_pmi[t] <= low)}
    chosen = [t for t, c in sorted(stable.items(), key=lambda x: (-x[1], x[0])) if c >= configurations / 2]

    territory = definitions["atlas regions"]
    double = 2 * sum(d["weight"] for *_, d in g_.edges(data=True))
    strength, across = Counter(), Counter()
    for t in ids:
        strength[territory[t]] += sum(d["weight"] for d in g_[t].values())
    for a, b, d in g_.edges(data=True):
        if territory[a] != territory[b]:
            across[tuple(sorted((territory[a], territory[b])))] += d["weight"]
    regions = sorted(set(region.values()))
    link_ratio = {f"{a}|{b}": round(across[(a, b)] / (strength[a] * strength[b] / double), 2)
                  for a in regions for b in regions if a < b and strength[a] and strength[b]}

    for d in nodes:
        t = d["id"]
        d.update({"stability": stable.get(t, 0), "participation": round(P[t], 2), "beyond": round(B[t], 2),
                  "betweenness_rank": between_rank.get(t), "broad": t in broad, "degree": g_.degree(t),
                  "sides": [[k, round(v, 1)] for k, v in sides[t][:3]]})
    edges = [[index[a], index[b], d["n"], round(d["pmi"], 2), len(d["episodes"]), d["evidence"][:config.evidence_per_link], d["stated"]]
             for (a, b), d in sorted(links.items())]

    subregions = []
    for r in regions:
        members = [i for i in range(len(concepts)) if region[i] == r]
        for c in louvain(graph.subgraph(members), 1.0, config.community_seed):
            if len(c) < config.min_subregion:
                continue
            lead = sorted(c, key=lambda i: (-len(archive.passages_of[concepts[i]]), concepts[i]))
            subregions.append({"region": r, "name": archive.entity[concepts[lead[0]]]["label"],
                               "x": rounded(np.median(Y[list(c), 0]), 1), "y": rounded(np.median(Y[list(c), 1]), 1),
                               "size": len(c), "members": [concepts[i] for i in lead[:6]]})
    groups = [{"id": t, "members": [t] + sorted(o for o in g_[t] if links[tuple(sorted((t, o)))]["n"] >= 2)}
              for t in ids if archive.entity[t]["type"] == "School" and archive.entity[t].get("qid") and size[t] >= config.bridge_min_passages]
    return {"edges": edges, "bridges": chosen, "configurations": configurations, "top": config.bridge_top,
            "min_passages": config.bridge_min_passages, "link_ratio": link_ratio, "evaluation": evaluation,
            "overlap_configurations": round(float(np.mean([jaccard(a, b) for i, a in enumerate(lists) for b in lists[i + 1:]])), 2),
            "overlap_betweenness": round(float(np.mean([jaccard(v, between_top) for v in lists])), 2) if between_top else None,
            "betweenness": describe(config.betweenness, config.betweenness_samples, config.betweenness_seed),
            "subregions": subregions, "groups": groups}
