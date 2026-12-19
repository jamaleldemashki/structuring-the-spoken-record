"""Vectorised scores give exactly the values of the scalar code they replace."""

import math
import random
from collections import Counter

from spoken_record import entity_linking
from spoken_record.identity_refinement import cosine, tfidf_norm


def test_dots_equal_dot_bit_for_bit(monkeypatch):
    rng = random.Random(3)
    monkeypatch.setattr(entity_linking, "ROWS", 7)          # several chunks
    lefts = [[rng.gauss(0, 1) / 28 for _ in range(768)] for _ in range(20)]
    rights = [[rng.gauss(0, 1) / 28 for _ in range(768)] for _ in range(20)]
    lefts[0] = rights[0]                                    # a value at the clamp
    want = [entity_linking.dot(a, b) for a, b in zip(lefts, rights)]
    assert [x.hex() for x in entity_linking.dots(lefts, rights)] == [x.hex() for x in want]


def test_cosine_with_known_norms_is_the_same():
    rng = random.Random(4)
    words = [f"w{i}" for i in range(60)]
    idf = {w: rng.uniform(1, 5) for w in words}
    for _ in range(50):
        a = Counter(rng.choices(words, k=rng.randint(0, 40)))
        b = Counter(rng.choices(words, k=rng.randint(0, 40)))
        given = cosine(a, b, idf, tfidf_norm(a, idf), tfidf_norm(b, idf))
        assert given.hex() == cosine(a, b, idf).hex()
    assert math.isclose(tfidf_norm(Counter({"w1": 2}), idf), 2 * idf["w1"])
