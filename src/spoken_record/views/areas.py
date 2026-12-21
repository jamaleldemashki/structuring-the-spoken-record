"""Fingerprints: how each thinker is discussed across the areas of philosophy.

Concepts are placed in areas by three rules, in this order:

    named      the concept's name or an alias (singular or plural) is one of an area's terms;
    tradition  its name is a school, period or discipline (in HoP's settings "...philosophy",
               "...ism"), which is a tradition and not a theme, so it is left out;
    meaning    otherwise the area whose terms are closest in meaning, by the concept's name and
               by the sentences it is used in (MPNet; mean of the nearest terms), but only when
               that area beats the next by a margin. Otherwise the concept stays out ("unsure").

Each passage counts once for a thinker: its weight is shared among the areas of the concepts named
near the thinker, in the same or an adjacent sentence (`attribution` "near", from the sentence gaps
of the "discussed together" pairs). Nine in ten passages that name a thinker name another person
too, so crediting each of them with every concept of the passage (`attribution` "passage", the
rule before 2026-12) gives a thinker what was said of their neighbours. A passage with no concept
near the thinker does not count for them. Data without sentence gaps falls back to "passage", and
says so. A thinker's profile compares the areas of their passages with an expectation, as log2 of
the ratio with shrinkage towards the expectation for thinkers with few passages:

    archive    the share of each area in the whole archive;
    episodes   the mix of the thinker's own episodes, with a small share of the archive, so that a
               thinker is not credited with what their episodes are about anyway.

A profile shows how the podcast discusses someone, not what they held or how important they are.
"""

import re
from collections import Counter, defaultdict

import numpy as np

from spoken_record.views.common import Archive, rounded, sentence_at, unit
from spoken_record.views_models import AreasConfig


def singular(text: str) -> str:
    return re.sub(r"s$", "", text.lower().strip())


def concept_vectors(archive: Archive, concepts: list[dict], encode, sentences: int):
    """For each concept: its name, and the mean of the sentences it is named in."""
    names = encode([c["label"] for c in concepts])
    used = []
    for c in concepts:
        rows = []
        for o in c["occurrences"][:sentences]:
            text = archive.passage[o["passage_id"]]["text"] if o["passage_id"] in archive.passage else ""
            rows.append(sentence_at(text, o.get("start") or 0)[:400] or c["label"])
        used.append(rows or [c["label"]])
    flat = encode([s for rows in used for s in rows])
    usage, k = [], 0
    for rows in used:
        usage.append(flat[k:k + len(rows)].mean(0))
        k += len(rows)
    return unit(names), unit(usage)


def classify(concepts: list[dict], names, usage, config: AreasConfig, encode) -> tuple[dict, dict]:
    """Area and rule for each concept."""
    keys = [a.key for a in config.areas]
    direct = {}
    for a in config.areas:
        for term in a.terms:
            direct.setdefault(singular(term), a.key)
    terms = unit(encode([t for a in config.areas for t in a.terms]))
    spans, k = [], 0
    for a in config.areas:
        spans.append((k, k + len(a.terms)))
        k += len(a.terms)

    def closeness(v):
        sims = terms @ v
        return np.array([np.sort(sims[a:b])[-config.nearest_terms:].mean() for a, b in spans])

    tradition = re.compile(config.tradition_pattern, re.I) if config.tradition_pattern else None
    area, rule = {}, {}
    for c, nv, uv in zip(concepts, names, usage, strict=True):
        hit = next((direct[n] for n in [singular(c["label"])] + [singular(x) for x in c.get("aliases", [])] if n in direct), None)
        if hit:
            area[c["id"]], rule[c["id"]] = hit, "named"
        elif tradition and tradition.search(c["label"]):
            rule[c["id"]] = "tradition"
        else:
            score = config.name_weight * closeness(nv) + (1 - config.name_weight) * closeness(uv)
            order = np.argsort(-score)
            if score[order[0]] - score[order[1]] >= config.margin:
                area[c["id"]], rule[c["id"]] = keys[order[0]], "meaning"
            else:
                rule[c["id"]] = "unsure"
    return area, rule


def passage_shares(archive: Archive, area: dict, keys: list[str]) -> dict:
    """Each passage's weight of 1, shared among the areas of the concepts named in it."""
    out = {}
    for p in archive.passages:
        named = sorted(t for t in archive.topics_in.get(p["id"], ()) if t in area)
        if named:
            v = np.zeros(len(keys))
            for t in named:
                v[keys.index(area[t])] += 1 / len(named)
            out[p["id"]] = (v, named)
    return out


def near_concepts(archive: Archive, max_gap: int) -> dict[tuple[str, str], set[str]] | None:
    """Per thinker and passage the topics named within ``max_gap`` sentences of them, from the
    sentence gaps of the "discussed together" pairs (graph.co_occurrence). None without gaps. A
    passage whose gap is not known (no sentence boundaries) names no topic near anyone."""
    if not any("gaps" in g for g in archive.together):
        return None
    near = defaultdict(set)
    for g in archive.together:
        for pid, gap in zip(g["evidence"], g.get("gaps", ()), strict=False):
            if gap is not None and gap <= max_gap:
                near[(g["source"], pid)].add(g["target"])
                near[(g["target"], pid)].add(g["source"])
    return near


def attributed(shares: dict, near, person: str, pid: str, area: dict, keys: list[str]):
    """A passage's weight for one thinker: shared among the areas of the concepts near them, or of
    all its concepts without ``near``. None when no concept of the passage is near the thinker."""
    v, named = shares[pid]
    if near is None:
        return v, named
    close = [t for t in named if t in near.get((person, pid), ())]
    if not close:
        return None
    mine = np.zeros(len(keys))
    for t in close:
        mine[keys.index(area[t])] += 1 / len(close)
    return mine, close


def fingerprints(archive: Archive, config: AreasConfig, encode) -> tuple[dict, dict]:
    """The view's data, and each concept's area for the other views."""
    keys = [a.key for a in config.areas]
    concepts = archive.of_type("Concept")
    names, usage = concept_vectors(archive, concepts, encode, config.usage_sentences)
    area, rule = classify(concepts, names, usage, config, encode)
    shares = passage_shares(archive, area, keys)
    archive_mix = sum((v for v, _ in shares.values()), np.zeros(len(keys)))
    archive_mix = archive_mix / max(archive_mix.sum(), 1e-9)
    episode_mix = defaultdict(lambda: np.zeros(len(keys)))
    for pid, (v, _) in shares.items():
        episode_mix[archive.passage[pid]["episode_id"]] += v
    episode_mix = {e: v / v.sum() for e, v in episode_mix.items()}

    near = near_concepts(archive, config.max_sentence_gap) if config.attribution == "near" else None
    persons = {e["id"] for e in archive.of_type("Person")}
    crowded = {pid for pid in shares if sum(t in persons for t in archive.topics_in.get(pid, ())) > 1}
    counted = Counter()
    people = {}
    for person in archive.of_type("Person"):
        if person["mention_count"] < config.min_mentions:
            continue
        credit = {pid: row for pid in sorted(set(archive.passages_of[person["id"]]) & set(shares))
                  if (row := attributed(shares, near, person["id"], pid, area, keys)) is not None}
        mine = sorted(credit)
        if len(mine) < config.min_passages:
            continue
        counted["contributions"] += len(mine)
        counted["from_crowded"] += sum(pid in crowded for pid in mine)
        counted["passages_without_near_concept"] += len(set(archive.passages_of[person["id"]]) & set(shares)) - len(mine)
        seen, expect = np.zeros(len(keys)), np.zeros(len(keys))
        per_area, best = defaultdict(Counter), defaultdict(list)
        for pid in mine:
            v, named = credit[pid]
            seen += v
            expect += episode_mix[archive.passage[pid]["episode_id"]]
            for t in named:
                per_area[area[t]][t] += 1
            for i, k in enumerate(keys):
                if v[i] > 0:
                    best[k].append((v[i], pid))
        n = len(mine)
        expect = (1 - config.archive_share) * expect / n + config.archive_share * archive_mix

        def ratio(base):
            # An area with no share at all (no concept of it in the archive, or in these episodes)
            # gives no ratio: log2 of 0 is not a number. It is written as null, not as -Infinity.
            with np.errstate(divide="ignore"):
                values = np.log2(((seen + config.alpha * base) / (n + config.alpha)) / np.maximum(base, 1e-9))
            return [rounded(v) if b > 0 and np.isfinite(v) else None for v, b in zip(values, base)]

        against_archive, against_episodes = ratio(archive_mix), ratio(expect)
        people[person["id"]] = {
            "passages": n,
            "areas": [{"archive": against_archive[i], "episodes": against_episodes[i],
                       "weight": rounded(seen[i], 2), "passages": len(best[k]),
                       "concepts": [[t, c] for t, c in per_area[k].most_common(config.concepts_per_area)],
                       "evidence": [pid for _, pid in sorted(best[k], key=lambda x: (-x[0], x[1]))[:config.quotes_per_area]]}
                      for i, k in enumerate(keys)]}

    rules = Counter()
    for c in concepts:
        rules[rule[c["id"]]] += c["mention_count"]
    data = {
        "taxonomy": config.taxonomy,
        "areas": [{"key": a.key, "label": a.label, "terms": a.terms, "archive": rounded(archive_mix[i], 4)}
                  for i, a in enumerate(config.areas)],
        "concepts": {c["id"]: {"area": area.get(c["id"]), "rule": rule[c["id"]]} for c in concepts},
        "people": people,
        "mentions_by_rule": dict(sorted(rules.items())),
        "passages_with_area": len(shares),
        "passages": len(archive.passages),
        "attribution": {"method": "near" if near is not None else "passage",
                        **({"max_sentence_gap": config.max_sentence_gap} if near is not None else {}),
                        "contributions": counted["contributions"],
                        "from_passages_naming_several_people": rounded(counted["from_crowded"] / max(1, counted["contributions"]), 4),
                        "passages_without_near_concept": counted["passages_without_near_concept"]},
        "settings": {"margin": config.margin, "alpha": config.alpha, "min_mentions": config.min_mentions,
                     "thin_passages": config.thin_passages,
                     "min_passages": config.min_passages, "archive_share": config.archive_share},
    }
    return data, {"area": area, "names": dict(zip((c["id"] for c in concepts), names, strict=True))}
