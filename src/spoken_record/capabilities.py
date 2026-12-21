"""What an archive's app data supports: which views exist, and which features have data behind them.

The app reads ``capabilities.json`` and shows only the views that are available, with the reason for
the others; an export without the file (made before 2026-12-19) shows every view, as before. The
manifest is made from the other app data files alone, so validation can make it again.

A view is available when it was computed (no ``unavailable`` record, views/common.Unavailable) and
holds something to show (``CONTENT``). Features count what the data has:

    audio        episodes with an audio link
    timestamps   passages with times, so a passage can be played from where it starts
    lifetimes    topics with a known lifetime
    contextual   "discussed together" pairs graded by sentence distance (contextual.py), with the
                 basis of the grading:
                     sentence_gaps   the pairs carry sentence gaps; a pair seen only in passages
                                     without sentence boundaries is counted as "unknown" (not as
                                     weak), which the build's transcript profile also reports
                     legacy_export   there are pairs but none carries gaps: the export was made
                                     before the grading existed, and every pair is unknown
                     no_pairs        there is nothing to grade
                 ``without_gaps`` counts the pairs whose sentence distance is known in none of
                 their passages: they can still be "repeated" (a count of passages, no distance),
                 but never close, adjacent or weak. ``unknown`` counts those of them that are not
                 repeated either, which normal exploration draws for want of evidence.
    search       a search index for questions
"""

CAPABILITIES_VERSION = "capabilities/1"

# The collection a view must not have empty, and what it means when it is.
CONTENT = {
    "atlas.json": ("nodes", "no concept is placed on the map"),
    "centuries.json": ("people", "no person with a known lifetime is named"),
    "genealogy.json": ("lines", "the podcast states no relation of building on or arguing against between people"),
    "fingerprints.json": ("people", "no thinker is named often enough near concepts that have an area"),
    "concepts-in-time.json": ("concepts", "no concept is named in enough passages that can be dated"),
    "table.json": ("concepts", "no concept is discussed with enough thinkers"),
}


def view_status(name: str, data: dict) -> dict:
    if "unavailable" in data:
        return {"available": False, "reason": data["unavailable"]["reason"]}
    key, empty = CONTENT[name]
    return {"available": True} if data.get(key) else {"available": False, "reason": empty}


NEEDED = ("entities.json", "passages.json", "episodes.json", "edges.json", "summary.json", *CONTENT)


def capabilities(data: dict, names: set[str]) -> dict:
    """``data``: the parsed app data files by name (NEEDED, those present); ``names``: every file of
    the app data, so that a search index is noticed without reading it."""
    episodes, passages = data["episodes.json"], data["passages.json"]
    entities = data["entities.json"]
    pairs = [e for e in data["edges.json"] if e["kind"] == "co_discussed"]
    classes = data["summary.json"].get("co_discussed_classes", {})

    def feature(count: int, of: int) -> dict:
        return {"available": count > 0, "count": count, "of": of}

    graded = any("gaps" in e for e in pairs)
    basis = "sentence_gaps" if graded else "legacy_export" if pairs else "no_pairs"
    without_gaps = sum(all(g is None for g in e.get("gaps") or [None]) for e in pairs)
    return {
        "version": CAPABILITIES_VERSION,
        "views": {name.removesuffix(".json"): view_status(name, data[name]) for name in CONTENT if name in data},
        "features": {
            "audio": feature(sum(bool(e.get("audio_url")) for e in episodes), len(episodes)),
            "timestamps": feature(sum(p.get("start_s") is not None for p in passages), len(passages)),
            "lifetimes": feature(sum(bool(e.get("life")) for e in entities), len(entities)),
            "contextual": {"available": graded, "basis": basis,
                           "pairs": len(pairs), "without_gaps": without_gaps,
                           "unknown": classes.get("unknown", 0) if graded else len(pairs)},
            "search": {"available": "search.json" in names},
        },
    }
