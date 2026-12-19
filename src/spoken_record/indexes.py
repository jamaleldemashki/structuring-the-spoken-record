"""Indexes over the corpus records, built once and shared, so that no step scans every mention
of the archive for every passage.

``MentionIndex`` orders the mentions of each episode by their start. Finding the mentions that lie
inside a passage is then a binary search plus the mentions of that passage, O(log m + k), instead
of a pass over all m mentions of the archive. Over 4,811 passages and 71,452 mentions the old pass
made 344 million comparisons (Phase 1 report, docs/quality/phase-1-performance-2026-12-19.md).

``incidence`` builds the binary passage-by-item matrix X (X[p, e] = 1 when item e is named in
passage p, however often). X.T @ X counts, for every two items, the passages naming both: a count of
distinct passages, never inflated by repeated mentions. It gives counts only; the passages behind a
count stay in the evidence lists of the step that needs them.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Sequence


class MentionIndex:
    """Mentions of each episode in (start, end, id) order, for range lookups."""

    def __init__(self, mentions: Iterable):
        rows = defaultdict(list)
        for mention in mentions:
            rows[mention.episode_id].append(mention)
        self._rows: dict[str, list] = {}
        self._starts: dict[str, list[int]] = {}
        for episode_id, found in rows.items():
            found.sort(key=lambda m: (m.char_start, m.char_end, m.mention_id))
            self._rows[episode_id] = found
            self._starts[episode_id] = [m.char_start for m in found]

    def within(self, episode_id: str, start: int, end: int) -> list:
        """Mentions lying completely inside [start, end] of one episode, in (start, end, id) order.

        A mention inside the range starts at or after ``start`` and, since it ends at or before
        ``end``, also starts at or before it; the slice holds every candidate, the filter keeps
        those that end inside.
        """
        starts = self._starts.get(episode_id)
        if not starts:
            return []
        rows = self._rows[episode_id]
        return [m for m in rows[bisect_left(starts, start):bisect_right(starts, end)] if m.char_end <= end]

    def in_passage(self, passage) -> list:
        return self.within(passage.episode_id, passage.char_start, passage.char_end)


def incidence(rows: Sequence[Iterable[str]], columns: Sequence[str] | None = None):
    """Binary sparse matrix (CSR) of rows by items, and the item order of its columns.

    ``rows`` holds, per row (for example per passage), the items named in it; an item named twice
    in a row still gives a 1. Items outside ``columns`` are ignored when ``columns`` is given.
    """
    import numpy as np
    from scipy.sparse import csr_matrix

    order = list(columns) if columns is not None else sorted({item for row in rows for item in row})
    column = {item: j for j, item in enumerate(order)}
    indptr, indices = [0], []
    for row in rows:
        found = sorted({column[item] for item in row if item in column})
        indices.extend(found)
        indptr.append(len(indices))
    data = np.ones(len(indices), dtype=np.int32)
    return csr_matrix((data, np.array(indices, dtype=np.int64), np.array(indptr, dtype=np.int64)),
                      shape=(len(indptr) - 1, len(order))), order
