"""The shared indexes answer exactly what the scans they replace answered."""

import random
from types import SimpleNamespace

from spoken_record.indexes import MentionIndex, incidence
from spoken_record.relations import passage_mentions


def mention(i, episode, start, end):
    return SimpleNamespace(mention_id=f"m{i:03d}", episode_id=episode, char_start=start, char_end=end)


def test_mentions_in_a_passage_match_the_full_scan():
    rng = random.Random(1)
    mentions = []
    for i in range(400):
        start = rng.randint(0, 1000)
        mentions.append(mention(i, rng.choice("ab"), start, start + rng.randint(1, 30)))
    mentions.append(mention(900, "a", 100, 100 + 5))           # same start as others, different ids
    mentions.append(mention(901, "a", 100, 100 + 5))
    index = MentionIndex(mentions)
    for _ in range(200):
        start = rng.randint(0, 1000)
        p = SimpleNamespace(episode_id=rng.choice("abc"), char_start=start, char_end=start + rng.randint(0, 200))
        assert [m.mention_id for m in passage_mentions(p, index)] == [m.mention_id for m in passage_mentions(p, mentions)]


def test_counts_from_the_incidence_matrix_are_distinct_passages():
    rows = [["x", "y", "x", "x"], ["x", "z"], ["y", "x"], []]
    X, order = incidence(rows)
    C = (X.T @ X).toarray()
    pos = {item: i for i, item in enumerate(order)}
    assert C[pos["x"], pos["y"]] == 2           # passages 1 and 3, not 3 + 1 mentions
    assert C[pos["x"], pos["x"]] == 3 and C[pos["y"], pos["z"]] == 0
    X2, _ = incidence(rows, columns=["y", "x"])
    assert X2.shape == (4, 2) and X2.sum() == 5
