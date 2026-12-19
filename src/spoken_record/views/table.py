"""The Philosophers' Table: who is discussed with a concept, and what is stated about their position.

For each of the most discussed concepts, the thinkers most often discussed with it take the seats,
ranked by the distinct passages that name both or that state a relation between them. Three things
are kept apart, because only the last one is a position:

  together   the passages that name both (co-occurrence): how much they are discussed together;
  stated     the relations the extraction found between them, verified against the passage;
  stance     what the stated relations with the thinker as subject and the concept as object say
             about the thinker's position: a mapping of predicates (TableConfig), nothing else.

Stance per thinker and concept, from the predicates found:
  supportive    a predicate mapped to supportive (none by default: the HoP relation schema has
                no predicate that says a thinker held a concept to be right), and none critical;
  critical      a predicate mapped to critical ("rejected"), and none mapped to supportive;
  mixed         both a supportive and a critical predicate;
  introduced    only "put forward" ("introduced"): the thinker brought the idea up, which says
                nothing about whether they held it; many introduce an idea to refute it;
  unspecified   only "view on": a view is stated, but not in which direction. It is not a neutral
                position; the extraction cannot tell;
  undetermined  no such relation: the passages name both, but say nothing the extraction could
                read as a position.
Until 2026-12 "view on" was called neutral and "introduced" supportive; both overstated what
the predicate says (docs/adr/0015-table-stances-from-what-a-predicate-states.md).

Evidence for a seat: first the passages of the stated relations, then the passages naming both,
the nearest mentions first (the two names closest in the passage), then in archive order.
The table shown first is the concept whose seats hold the most different stated stances.
Everything is computed from the app data; the same data and settings give the same table.
"""

from collections import defaultdict

from spoken_record.views.common import Archive
from spoken_record.views_models import TableConfig

STANCES = ("supportive", "critical", "mixed", "introduced", "unspecified", "undetermined")


def eligible(entity: dict, config: TableConfig) -> bool:
    """Whether a topic can take a seat."""
    if entity["type"] not in config.seat_types:
        return False
    if config.require_link and not entity.get("qid"):
        return False
    life = entity.get("life") or {}
    if config.require_lifetime and life.get("start") is None and life.get("end") is None:
        return False
    return not (config.exclude_living and life.get("living"))


def stance_of(predicates: set[str], config: TableConfig) -> str:
    supportive = bool(predicates & set(config.supportive))
    critical = bool(predicates & set(config.critical))
    if supportive and critical:
        return "mixed"
    if critical:
        return "critical"
    if supportive:
        return "supportive"
    if predicates & set(config.introduced):
        return "introduced"
    if predicates & set(config.unspecified):
        return "unspecified"
    return "undetermined"


def table(archive: Archive, config: TableConfig) -> dict:
    thinkers = {e["id"] for e in archive.entities if eligible(e, config)}
    passages_of = {t: set(ps) for t, ps in archive.passages_of.items()}
    order = {p["id"]: i for i, p in enumerate(archive.passages)}
    episode_of = {p["id"]: p["episode_id"] for p in archive.passages}
    # Where each topic is named in each passage, for the nearest mentions.
    starts: dict[tuple[str, str], list[int]] = defaultdict(list)
    for e in archive.entities:
        for o in e["occurrences"]:
            starts[(e["id"], o["passage_id"])].append(o["start"])
    # Stated relations between a thinker and a concept, either way round, of a verified status.
    stated: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for g in archive.relations:
        if g.get("status") not in config.statuses:
            continue
        for thinker, concept in ((g["source"], g["target"]), (g["target"], g["source"])):
            if thinker in thinkers and archive.entity[concept]["type"] in config.centre_types:
                stated[(thinker, concept)].append(g)

    def nearness(thinker: str, concept: str, passage: str) -> int:
        a, b = starts.get((thinker, passage), []), starts.get((concept, passage), [])
        return min((abs(x - y) for x in a for y in b), default=10**9)

    def seat(thinker: str, concept: str, together: set[str], evidence_cap: int) -> dict:
        relations = sorted(stated.get((thinker, concept), []), key=lambda g: (g["predicate"], g["id"]))
        said = set()
        for g in relations:
            said.update(g["evidence"])
        shared = together | said
        positions = {g["predicate"] for g in relations if g["source"] == thinker}
        rest = sorted(together - said, key=lambda p: (nearness(thinker, concept, p), order.get(p, 0)))
        return {
            "id": thinker,
            "passages": len(shared),
            "episodes": len({episode_of[p] for p in shared if p in episode_of}),
            "stance": stance_of(positions, config),
            "stated": [{"subject": g["source"], "predicate": g["predicate"], "label": g["label"],
                        "evidence": g["evidence"][:config.evidence_per_relation]} for g in relations],
            "evidence": rest[:evidence_cap],
        }

    concepts = sorted((e for e in archive.entities if e["type"] in config.centre_types
                       and len(passages_of.get(e["id"], ())) >= config.min_concept_passages),
                      key=lambda e: (-len(passages_of[e["id"]]), e["label"], e["id"]))
    out = []
    for concept in concepts:
        cid, mine = concept["id"], passages_of[concept["id"]]
        # Thinkers named with the concept, or in a stated relation with it.
        named = defaultdict(set)
        for p in mine:
            for t in archive.topics_in.get(p, ()):
                if t in thinkers:
                    named[t].add(p)
        for thinker, c in stated:
            if c == cid:
                named.setdefault(thinker, set())
        ranked = []
        for thinker, together in named.items():
            relations = stated.get((thinker, cid), [])
            said = {p for g in relations for p in g["evidence"]}
            n = len(together | said)
            if n >= config.min_shared_passages or relations:
                ranked.append((-n, -len(relations), archive.entity[thinker]["label"], thinker, together))
        ranked.sort()
        if len(ranked) < config.min_seated:
            continue
        seats = [seat(t, cid, together, config.evidence_per_seat) for *_, t, together in ranked[:config.seats]]
        guests = [seat(t, cid, together, config.evidence_per_guest)
                  for *_, t, together in ranked[config.seats:config.seats + config.max_guests]]
        out.append({"id": cid, "passages": len(mine), "candidates": len(ranked),
                    "positions": sum(s["stance"] != "undetermined" for s in seats), "seats": seats, "guests": guests})
        if len(out) >= config.max_concepts:
            break
    # The table first shown: the concept whose seats hold the most different stances, then the most
    # stated positions, then the most passages, so the opening table shows positions to compare.
    def variety(c):
        return (len({x["stance"] for x in c["seats"]} - {"undetermined"}), c["positions"], c["passages"])
    return {
        "default": max(out, key=variety)["id"] if out else None,
        "concepts": out,
        "stances": list(STANCES),
        "eligible": len(thinkers),
        "settings": config.model_dump(),
    }
