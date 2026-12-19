"""Bulk reads and writes of the cache give what single reads and writes give."""

from spoken_record.cache import Cache, CachedEncoder


def test_get_many_equals_single_reads(tmp_path, monkeypatch):
    cache = Cache(tmp_path / "c.sqlite")
    monkeypatch.setattr(Cache, "LOOKUP", 3)              # several batches
    monkeypatch.setattr(Cache, "TRANSACTION", 2)
    cache.put_many([(f"k{i}", {"vector": [i / 3, 1e-17 * i], "n": i}) for i in range(7)])
    keys = ["k1", "missing", "k1", "k6", "k0", "k6", "other", "k3"]
    many = cache.get_many(keys)
    hits, misses = cache.hits, cache.misses
    single = [cache.get(k) for k in keys]
    assert many == single
    assert (hits, misses) == (cache.hits - hits, cache.misses - misses) == (6, 2)
    assert many[0] is not many[2]                          # a fresh value per position, as get gives
    cache.close()


def test_the_encoder_stores_only_what_was_missing(tmp_path):
    cache = Cache(tmp_path / "c.sqlite")
    calls = []

    class Model:
        def encode(self, texts):
            calls.append(list(texts))
            return [{"vector": [float(len(t))]} for t in texts]

    encoder = CachedEncoder(cache, "fake", {}, Model)
    assert encoder.encode(["a", "bb"]) == [{"vector": [1.0]}, {"vector": [2.0]}]
    assert encoder.encode(["bb", "ccc", "a"]) == [{"vector": [2.0]}, {"vector": [3.0]}, {"vector": [1.0]}]
    assert calls == [["a", "bb"], ["ccc"]]
    cache.close()
