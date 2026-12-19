"""Exact betweenness of the atlas equals networkx's to the last bit, in one process or several."""

import random

import networkx as nx
import pytest

from spoken_record.views import centrality


def graph(seed: int, n: int = 70, p: float = 0.08, weights=(1, 2, 3, 4, 6)):
    """A random graph whose small whole-number weights give many shortest paths of equal length."""
    rng = random.Random(seed)
    g = nx.Graph()
    g.add_nodes_from(f"n{i:03d}" for i in rng.sample(range(n), n))
    nodes = list(g)
    for i, a in enumerate(nodes):
        for b in nodes[i + 1:]:
            if rng.random() < p:
                g.add_edge(a, b, weight=rng.choice(weights))
    g.add_node("alone")
    return g


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_exact_equals_networkx_bit_for_bit(seed):
    g = graph(seed)
    want = nx.betweenness_centrality(g, weight=lambda a, b, d: 1 / d["weight"])
    order, adj = centrality.adjacency(g)
    got = centrality.exact(order, adj)
    assert list(got) == list(want)
    assert all(got[v].hex() == want[v].hex() for v in g)


def test_several_processes_add_in_the_same_order():
    g = graph(4, n=120, p=0.05)
    order, adj = centrality.adjacency(g)
    one = centrality.exact(order, adj, processes=1)
    two = centrality.exact(order, adj, processes=2)
    assert all(one[v].hex() == two[v].hex() for v in g)


class Memo(dict):
    key = staticmethod(lambda *parts: repr(parts))

    def put(self, key, value):
        self[key] = value


def test_an_unchanged_graph_is_taken_from_the_cache_and_a_changed_one_is_not():
    g, memo = graph(5), Memo()
    first = centrality.betweenness(g, "exact", 0, 0, memo)
    assert len(memo) == 1
    memo[next(iter(memo))] = [0.5] * len(g)            # a stored answer is used as it is
    assert set(centrality.betweenness(g, "exact", 0, 0, memo).values()) == {0.5}
    a, b = next(iter(g.edges()))
    g[a][b]["weight"] += 1
    again = centrality.betweenness(g, "exact", 0, 0, memo)
    assert len(memo) == 2 and again != first


def test_sampled_and_off():
    g = graph(6)
    sampled = centrality.betweenness(g, "sampled", 20, 7, None)
    assert sampled == nx.betweenness_centrality(g, k=20, seed=7, weight=centrality.inverse)
    assert centrality.betweenness(g, "off", 20, 7, None) is None
    assert centrality.describe("sampled", 20, 7)["samples"] == 20


def test_failed_workers_leave_the_result_unchanged(monkeypatch, capsys):
    import concurrent.futures
    from concurrent.futures.process import BrokenProcessPool

    class Broken:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def map(self, fn, chunks):
            raise BrokenProcessPool("no worker")
            yield

    g = graph(7, n=120, p=0.05)
    order, adj = centrality.adjacency(g)
    want = centrality.exact(order, adj, processes=1)
    monkeypatch.setattr(concurrent.futures, "ProcessPoolExecutor", Broken)
    got = centrality.exact(order, adj, processes=2)
    assert all(got[v].hex() == want[v].hex() for v in g)
    assert "continuing in one process" in capsys.readouterr().err
