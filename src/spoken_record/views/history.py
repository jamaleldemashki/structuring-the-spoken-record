"""Concepts in time: how much each concept is discussed in each period of history, and whether the
way it is talked about differs between periods.

Historical time is the time of the material discussed, not when an episode was published. A
passage is placed by the dated people named in it: each counts by the middle of their life, and
the passage's weight of 1 is shared among the periods they belong to. Passages naming no dated
person cannot be placed and are counted as undated.

Context of use: the sentences a concept is named in, compared between two periods by the cosine
distance of their mean vectors (MPNet). A permutation test asks whether the two periods' sentences
differ more than random splits of the same sentences do. A control asks whether they differ more
than sentences about other concepts from the same two periods, in the same numbers, since any two
periods are discussed in different episodes and words. A difference in wording is not by itself a
difference in meaning.

The sentences of one episode are not independent: they come from one script on one subject. So
the permutation moves whole blocks, all sentences of one episode in one period
(`permutation_unit` "episode"), not single sentences ("sentence", the test before 2026-12), which
made a concept discussed at length in a few episodes look different by chance far too often. With
few blocks the smallest possible p is large, and the test says so ("blocks_a", "blocks_b").
Hundreds of tests are run, so each p and control p also gets a q-value (Benjamini-Hochberg over
all tests of the view), and the app judges by the q-values. Neither is the probability that the
wording differs.

Computation (2026-12-19). The permutations and control draws are taken from the generator in the
same order as before, one test after the other; only the arithmetic is batched. A side's mean is
the sum of its blocks' vector sums divided by its number of sentences, so one matrix product gives
the distances of all permutations of a test. The observed split is computed the same way, so a
permutation that deals the blocks exactly as observed gives exactly the observed distance and
counts, as it should (the mirror split too, when both sides have equally many blocks); before,
such a draw could fall either side of the observed value by rounding, depending on the order its
rows were summed in. This matters where a test has few blocks and the same split recurs many
times: 139 of 612 p-values of the HoP 101-350 build rose (docs/quality/phase-1-performance-
2026-12-19.md). Control samples are summed through a selection matrix in bounded batches.
"""

from collections import Counter, defaultdict

import numpy as np

from spoken_record.views.common import Archive, rounded, sentence_at
from spoken_record.views_models import HistoryConfig


def period_of(year: float | None, config: HistoryConfig) -> int | None:
    if year is None:
        return None
    return next((i for i, p in enumerate(config.periods) if p.start <= year < p.end), None)


def place_passages(archive: Archive, config: HistoryConfig) -> tuple[dict, int]:
    """Each placed passage: its weight per period, and the dated people that placed it."""
    people = {e["id"] for e in archive.of_type("Person") if e.get("life")}
    placed, undated = {}, 0
    for p in archive.passages:
        named = sorted(archive.topics_in.get(p["id"], set()) & people)
        periods = [k for k in (period_of(archive.middle(t), config) for t in named) if k is not None]
        if not periods:
            undated += 1
            continue
        weight = Counter()
        for k in periods:
            weight[k] += 1 / len(periods)
        placed[p["id"]] = {"weight": dict(weight), "people": named}
    return placed, undated


def main_period(weight: dict) -> int:
    return max(sorted(weight.items()), key=lambda x: x[1])[0]


def distance(x, y) -> float:
    a, b = x.mean(0), y.mean(0)
    return 1 - float(a @ b / np.linalg.norm(a) / np.linalg.norm(b))


def distances(left_sums, left_counts, right_sums, right_counts) -> np.ndarray:
    """Cosine distances between the means of many pairs of sides, one per row."""
    a = left_sums / left_counts[:, None]
    b = right_sums / right_counts[:, None]
    # One product of the norms, so swapping the sides gives the same value to the last bit.
    return 1 - np.einsum("ij,ij->i", a, b) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))


def permutation_hits(both: np.ndarray, blocks: list[list[int]], first: int, permutations: int, rng) -> int:
    """How many block permutations give a distance at least the observed one.

    Draws ``permutations`` orders from ``rng`` exactly as the loop it replaces did, then compares
    all of them in one product of the 0/1 block choice matrix with the blocks' vector sums. Both
    sides are summed the same way, so a draw that deals the observed split, or its mirror when the
    sides have equally many blocks, gives exactly the observed distance and counts as at least it.
    """
    sums = np.array([both[block].sum(0) for block in blocks])
    counts = np.array([len(block) for block in blocks], dtype=float)
    choice = np.zeros((permutations + 1, len(blocks)))
    choice[0, :first] = 1                                  # row 0: the observed split
    for row in range(1, permutations + 1):
        choice[row, rng.permutation(len(blocks))[:first]] = 1
    found = distances(choice @ sums, choice @ counts, (1 - choice) @ sums, (1 - choice) @ counts)
    return int((found[1:] >= found[0]).sum())


CONTROL_BATCH_VALUES = 4_000_000   # selection matrix entries per batch, about 32 MB of floats


def control_hits(others_a: np.ndarray, size_a: int, others_b: np.ndarray, size_b: int, controls: int,
                 observed: float, rng) -> int:
    """How many random samples of other concepts' sentences, as many per period as the concept has,
    differ at least as much as the concept's own sentences. Draws from ``rng`` exactly as the loop
    it replaces did: for each control, the sample of the first period, then of the second."""
    picks_a, picks_b = [], []
    for _ in range(controls):
        picks_a.append(rng.choice(len(others_a), size_a, replace=False))
        picks_b.append(rng.choice(len(others_b), size_b, replace=False))
    more = 0
    for start, end, sums_a, sums_b in control_sums(others_a, picks_a, others_b, picks_b):
        found = distances(sums_a, np.full(end - start, float(size_a)), sums_b, np.full(end - start, float(size_b)))
        more += int((found >= observed).sum())
    return more


def selected_sums(others: np.ndarray, picks: list) -> np.ndarray:
    """Sum of the chosen rows, one sum per pick: through a sparse selection matrix when the picks
    are a small part of the rows (under 1 in 40, measured on M1), else a dense one, which BLAS
    multiplies faster."""
    from scipy.sparse import csr_matrix
    size = len(picks[0])
    if size * 40 <= len(others):
        rows = csr_matrix((np.ones(len(picks) * size), np.concatenate(picks), np.arange(0, len(picks) * size + 1, size)),
                          shape=(len(picks), len(others)))
        return rows @ others
    rows = np.zeros((len(picks), len(others)))
    for r, pick in enumerate(picks):
        rows[r, pick] = 1
    return rows @ others


def control_sums(others_a, picks_a, others_b, picks_b):
    """Sums of the control samples of both periods, in batches of bounded size."""
    step = max(1, CONTROL_BATCH_VALUES // max(len(others_a), len(others_b)))
    for start in range(0, len(picks_a), step):
        end = min(len(picks_a), start + step)
        yield start, end, selected_sums(others_a, picks_a[start:end]), selected_sums(others_b, picks_b[start:end])


def benjamini_hochberg(values: list[float | None]) -> list[float | None]:
    """q-values of the given p-values (None stays None): the smallest false discovery rate at
    which each would be declared, monotone in p."""
    known = sorted((v, i) for i, v in enumerate(values) if v is not None)
    out: list[float | None] = [None] * len(values)
    smallest, m = 1.0, len(known)
    for rank in range(m, 0, -1):
        v, i = known[rank - 1]
        smallest = min(smallest, v * m / rank)
        out[i] = rounded(smallest, 4)
    return out


def blocks_of(rows: list, archive: Archive, unit: str) -> list[list[int]]:
    """Indices of the rows grouped into the blocks the permutation moves: one per episode, or one
    per sentence."""
    if unit == "sentence":
        return [[i] for i in range(len(rows))]
    groups = defaultdict(list)
    for i, (pid, *_rest) in enumerate(rows):
        groups[archive.passage[pid]["episode_id"]].append(i)
    return [groups[e] for e in sorted(groups)]


def concepts_in_time(archive: Archive, config: HistoryConfig, encode, area: dict) -> tuple[dict, dict]:
    placed, undated = place_passages(archive, config)
    concepts = {e["id"] for e in archive.of_type("Concept")}
    schools = {e["id"] for e in archive.of_type("School") if e.get("qid")}
    dated_count = Counter(t for pid in placed for t in archive.topics_in.get(pid, ()) if t in concepts)
    chosen = sorted(t for t, n in dated_count.items() if n >= config.min_dated_passages)

    sentences = []
    for t in chosen:
        for o in archive.entity[t]["occurrences"]:
            if o["passage_id"] in placed:
                s = sentence_at(archive.passage[o["passage_id"]]["text"], o.get("start") or 0)
                if len(s.split()) >= config.min_sentence_words:
                    sentences.append((t, o["passage_id"], s[:500]))
    vectors = encode([s for *_, s in sentences]) if sentences else np.zeros((0, 1))
    by_concept, pool = defaultdict(list), defaultdict(list)
    for (t, pid, s), v in zip(sentences, vectors, strict=True):
        k = main_period(placed[pid]["weight"])
        by_concept[t].append((k, pid, s, v))
        pool[k].append((t, v))

    rng = np.random.default_rng(config.seed)
    out = {}
    for t in chosen:
        per = defaultdict(list)
        for k, pid, s, v in by_concept.get(t, []):
            per[k].append((pid, s, v))
        typical = {}
        for k, rows in sorted(per.items()):
            centre = np.mean([v for *_, v in rows], 0)
            pid, sentence, _ = max(rows, key=lambda x: (float(x[2] @ centre), x[0]))
            start = max(0, archive.passage[pid]["text"].find(sentence))
            typical[str(k)] = {"passage": pid, "start": start, "end": start + len(sentence), "sentences": len(rows),
                               "episodes": len({archive.passage[x[0]]["episode_id"] for x in rows})}
        tests = []
        big = sorted(k for k, rows in per.items() if len(rows) >= config.min_sentences)
        for i, a in enumerate(big):
            for b in big[i + 1:]:
                A, B = np.array([v for *_, v in per[a]]), np.array([v for *_, v in per[b]])
                observed = distance(A, B)
                both = np.vstack([A, B])
                # Blocks of each side, as indices into ``both``; a permutation deals the blocks out anew,
                # as many to the first side as it has.
                blocks = blocks_of(per[a], archive, config.permutation_unit) + \
                    [[len(A) + i for i in block] for block in blocks_of(per[b], archive, config.permutation_unit)]
                first = len(blocks_of(per[a], archive, config.permutation_unit))
                hits = permutation_hits(both, blocks, first, config.permutations, rng)
                others_a = np.array([v for c, v in pool[a] if c != t])
                others_b = np.array([v for c, v in pool[b] if c != t])
                control = None
                if len(others_a) >= len(A) and len(others_b) >= len(B):
                    more = control_hits(others_a, len(A), others_b, len(B), config.controls, observed, rng)
                    control = rounded((more + 1) / (config.controls + 1), 4)
                episodes_a = {archive.passage[x[0]]["episode_id"] for x in per[a]}
                episodes_b = {archive.passage[x[0]]["episode_id"] for x in per[b]}
                tests.append({"a": a, "b": b, "sentences_a": len(A), "sentences_b": len(B), "distance": rounded(observed, 4),
                              "p": rounded((hits + 1) / (config.permutations + 1), 4), "control": control,
                              "shared_episodes": len(episodes_a & episodes_b),
                              "blocks_a": first, "blocks_b": len(blocks) - first})
        out[t] = {"area": area.get(t), "dated_passages": dated_count[t], "passages": len(archive.passages_of[t]),
                  "typical": typical, "tests": tests}

    every = [test for row in out.values() for test in row["tests"]]
    for name, adjusted in (("p", "q"), ("control", "control_q")):
        for test, q in zip(every, benjamini_hochberg([test[name] for test in every]), strict=True):
            test[adjusted] = q
    data = {
        "periods": [{"key": p.key, "label": p.label, "start": p.start, "end": p.end} for p in config.periods],
        "passages": {pid: [archive.passage[pid]["episode_id"], {str(k): rounded(v) for k, v in row["weight"].items()},
                           sorted(archive.topics_in.get(pid, set()) & set(chosen)), row["people"],
                           sorted(archive.topics_in.get(pid, set()) & schools)]
                     for pid, row in sorted(placed.items())},
        "concepts": out,
        "people_period": {t: period_of(archive.middle(t), config) for row in placed.values() for t in row["people"]},
        "undated": undated,
        "settings": {"min_dated_passages": config.min_dated_passages, "min_sentences": config.min_sentences,
                     "few_passages": config.few_passages,
                     "permutations": config.permutations, "controls": config.controls,
                     "permutation_unit": config.permutation_unit, "adjustment": "benjamini-hochberg", "tests": len(every)},
    }
    return data, {"placed": placed, "schools": schools}
