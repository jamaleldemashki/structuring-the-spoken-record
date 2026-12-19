"""Betweenness centrality for the atlas's comparison with its bridges.

The atlas chooses bridges by participation (views/atlas.py); betweenness is only reported next to
them, for comparison. Exact weighted betweenness is the most expensive computation of the views:
Brandes' algorithm runs one Dijkstra search from every node, O(n m + n^2 log n), and the atlas
needs it for three link weightings. It has three modes (AtlasConfig.betweenness):

    exact    Brandes' algorithm exactly as networkx 3 computes it (``betweenness_centrality`` with
             ``normalized=True, endpoints=False``): the same searches, the same tie rule, the same
             additions in the same order, so the values are equal to networkx's to the last bit
             (tests/test_views_centrality.py). The searches can run in several processes; their
             contributions are still added in the order of the sources. A result is kept in the model
             cache under a digest of the weighted graph, so an unchanged graph is not searched again.
    sampled  networkx's estimate from ``betweenness_samples`` sources drawn with ``betweenness_seed``.
    off      not computed; the atlas reports no betweenness and the app leaves the comparison out.

The number of processes is not a setting of the result: ``SPOKEN_RECORD_WORKERS`` (default: half the
cores, at most 4) only changes how long it takes.
"""

from __future__ import annotations

import json
import os
from heapq import heappop, heappush
from itertools import count

import numpy as np

# Names the computation in cache keys and in the atlas output. Change it with the algorithm.
EXACT = "brandes-networkx3/1"


def inverse(u, v, d) -> float:
    """Length of a link: the inverse of its weight, so strong links are short."""
    return 1 / d["weight"]


def workers() -> int:
    value = os.environ.get("SPOKEN_RECORD_WORKERS")
    if value:
        return max(1, int(value))
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def adjacency(g, length=inverse) -> tuple[list, list[list[tuple[int, float]]]]:
    """Nodes in the graph's order and, per node, its neighbours with link lengths, in the order
    networkx visits them."""
    order = list(g)
    index = {v: i for i, v in enumerate(order)}
    return order, [[(index[w], length(v, w, d)) for w, d in g[v].items()] for v in order]


def digest(order: list, adj: list) -> str:
    from spoken_record.adapters.base import sha256
    return sha256(json.dumps([order, adj], separators=(",", ":")).encode("utf-8"))


def contributions(s: int, adj: list) -> np.ndarray:
    """What the shortest paths from ``s`` add to each node's betweenness (Brandes' dependency).

    The steps and their order are those of networkx's ``_single_source_dijkstra_path_basic`` and
    ``_accumulate_basic``, with nodes as list positions instead of dictionary keys.
    """
    n = len(adj)
    S, P = [], [[] for _ in range(n)]
    sigma = [0.0] * n
    D = {}
    sigma[s] = 1.0
    seen = {s: 0}
    c = count()
    Q = [(0, next(c), s, s)]
    while Q:
        dist, _, pred, v = heappop(Q)
        if v in D:
            continue
        sigma[v] += sigma[pred]
        S.append(v)
        D[v] = dist
        for w, length in adj[v]:
            vw = dist + length
            if w not in D and (w not in seen or vw < seen[w]):
                seen[w] = vw
                heappush(Q, (vw, next(c), v, w))
                sigma[w] = 0.0
                P[w] = [v]
            elif vw == seen[w]:
                sigma[w] += sigma[v]
                P[w].append(v)
    delta = [0] * n
    out = np.zeros(n)
    while S:
        w = S.pop()
        coeff = (1 + delta[w]) / sigma[w]
        for v in P[w]:
            delta[v] += sigma[v] * coeff
        if w != s:
            out[w] = delta[w]
    return out


_ADJ: list = []


def _start(adj) -> None:
    global _ADJ
    _ADJ = adj


def _chunk(sources: range) -> np.ndarray:
    return np.array([contributions(s, _ADJ) for s in sources]).reshape(len(sources), len(_ADJ))


def exact(order: list, adj: list, processes: int = 1) -> dict:
    """Normalised betweenness of every node, as ``nx.betweenness_centrality(g, weight=...)``."""
    n = len(adj)
    total = np.zeros(n)
    step = 32
    chunks = [range(i, min(n, i + step)) for i in range(0, n, step)]
    done = 0
    if processes > 1 and n > 2 * step:
        import multiprocessing
        import sys
        from concurrent.futures import ProcessPoolExecutor
        from concurrent.futures.process import BrokenProcessPool
        try:
            with ProcessPoolExecutor(processes, mp_context=multiprocessing.get_context("spawn"),
                                     initializer=_start, initargs=(adj,)) as pool:
                for rows in pool.map(_chunk, chunks):
                    for row in rows:      # in the order of the sources, as networkx adds them
                        total += row
                    done += 1
        except BrokenProcessPool:
            # A worker could not start (for example a script without a main guard). The rest is
            # computed here; the additions keep their order, so the result is the same.
            print("betweenness: worker processes failed, continuing in one process", file=sys.stderr)
    _start(adj)
    for chunk in chunks[done:]:
        for row in _chunk(chunk):
            total += row
    values = total.tolist()
    N = n - 1                             # networkx _rescale, normalized, endpoints=False, k=None
    if N >= 2:
        scale = 1 / (N * (N - 1))
        if scale != 1:
            values = [x * scale for x in values]
    return dict(zip(order, values, strict=True))


def betweenness(g, mode: str, samples: int, seed: int, memo=None) -> dict | None:
    """Betweenness of every node of ``g`` with links as long as the inverse of their weight, by mode."""
    if mode == "off":
        return None
    if mode == "sampled":
        import networkx as nx
        return nx.betweenness_centrality(g, k=min(samples, len(g)), seed=seed, weight=inverse)
    order, adj = adjacency(g)
    key = memo.key("betweenness", EXACT, digest(order, adj)) if memo is not None else None
    if key is not None:
        found = memo.get(key)
        if found is not None:
            return dict(zip(order, found, strict=True))
    result = exact(order, adj, workers())
    if key is not None:
        memo.put(key, [result[v] for v in order])
    return result


def describe(mode: str, samples: int, seed: int) -> dict:
    """What the atlas reports about how its betweenness was computed."""
    if mode == "exact":
        return {"method": "exact", "algorithm": EXACT}
    if mode == "sampled":
        import networkx as nx
        return {"method": "sampled", "algorithm": f"networkx {nx.__version__} betweenness_centrality(k)",
                "samples": samples, "seed": seed}
    return {"method": "off"}
