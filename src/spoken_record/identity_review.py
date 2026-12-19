"""Identities worth a human look, ranked by how much depends on them.

The identity steps decide automatically, and some of their decisions are wrong in ways a rule
cannot see. This step does not change any of them. It lists the corpus entities whose identity
shows a sign of trouble, says which sign and with what detail, and ranks them by what would
change if the identity were wrong: named relations first, then mentions and episodes. A reviewer
works from the top, and a fix goes into the reviewed alias rules (resolution.json), so the next
build takes it up. There are no probabilities here, only reasons and counts.

The signs, each from the graph alone:

  names_do_not_fit    a person not linked to Wikidata holds names that are not forms of one name
                      ("Prophet Muhammad" and "Muhammad ibn al-Lait"): neither contains the other
                      at its start or end, not even as spelling variants ("Pselos" and "Michael
                      Pseilos" fit). Only the surface rules joined such names; for a linked person
                      the item's own names vouch for "Averroes" and "Ibn Rushd";
  lifetime_conflicts  most of the person's stated lines of building on, checked against both
                      lifetimes, do not fit them (views/genealogy.py): the Wikidata item and so
                      the life may be another person's ("Scotus" linked to Eriugena);
  shares_item         another entity is linked to the same Wikidata item, so one thing may be
                      split in two, or two things share one item;
  ambiguous_often     the linker found several items it could not choose between, for a name
                      heard often and in several episodes;
  example_name        the podcast uses the name for an example (roles.py), so it is not the
                      person its type says;
  merge_undone        names joined within an episode were kept apart across the episodes
                      (consolidation.episode_merges): the episode's own reading may be right.

`exclude` lists the signs that make an identity unfit for the analytical views' populations
(views/common.py): the counts of such an entity would describe a mixture of people.
"""

from collections import defaultdict

from pydantic import BaseModel, ConfigDict, Field

from spoken_record.identity_refinement import PARTICLES, names_fit, variant_words
from spoken_record.resolution import normalize_surface

REVIEW_METHOD = "identity-review/1"
REASONS = ("names_do_not_fit", "lifetime_conflicts", "shares_item", "merge_undone", "ambiguous_often", "example_name")
# Signs that the identity itself may be wrong, ahead of those that only leave it open.
SERIOUS = {"names_do_not_fit", "lifetime_conflicts", "shares_item", "merge_undone"}


class IdentityReviewConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    types: list[str] = ["Person"]
    # Spelling variants of one word (identity_refinement.variant_words).
    variant_similarity_floor: float = Field(default=0.6, ge=0, le=1)
    # ambiguous_often: heard this often, in at least this many episodes.
    ambiguous_mentions: int = Field(default=20, ge=1)
    ambiguous_episodes: int = Field(default=2, ge=1)
    # lifetime_conflicts: at least this many checked lines of building on, and this share of them not fitting.
    builds_on: list[str] = ["influenced_by", "student_of", "commented_on"]
    lifetime_min_conflicts: int = Field(default=2, ge=1)
    lifetime_min_share: float = Field(default=0.5, gt=0, le=1)
    exclude: list[str] = ["names_do_not_fit", "lifetime_conflicts"]


def forms_of_one_name(left: str, right: str, floor: float) -> bool:
    """names_fit, with spelling variants of words allowed: the shorter name, word by word, is a
    variant of the start or the end of the longer one."""
    if names_fit(left, right):
        return True
    # "of", "de", "von" and the like can be dropped without changing whom a name names.
    drop = lambda name: [w for w in name.split() if PARTICLES.get(w) != "of"]
    short, long = sorted((drop(left), drop(right)), key=len)
    if not short:
        return False
    k = len(short)
    return any(all(variant_words(a, b, floor) for a, b in zip(short, part, strict=True)) for part in (long[:k], long[-k:]))


def misfit_names(node: dict, floor: float) -> list[list[str]]:
    names = sorted({normalize_surface(n) for n in [node["label"], *node["aliases"]]})
    return [[a, b] for i, a in enumerate(names) for b in names[i + 1:] if not forms_of_one_name(a, b, floor)]


def lifetime_conflicts(nodes: dict, relations: list[dict], config: IdentityReviewConfig) -> dict[str, list[str]]:
    """Per person the supported lines of building on that their lifetimes contradict, when these
    are at least `lifetime_min_conflicts` and `lifetime_min_share` of their checked lines.

    A line counts for a person only when its evidence names that person, outside boilerplate. A
    line that reaches them only through a pronoun ("He was influenced by Avicenna") says more
    about the pronoun link than about whose mentions the entity holds."""
    def life(entity_id):
        facts = nodes[entity_id].get("facts") or {}
        row = facts.get("life") or {}
        return (row["start"], row["end"]) if row.get("start") is not None and row.get("end") is not None else None

    checked, conflicts = defaultdict(int), defaultdict(list)
    for r in relations:
        if r["decision"] != "supported" or r["predicate"] not in config.builds_on:
            continue
        later, earlier = life(r["source"]), life(r["target"])
        if later is None or earlier is None:
            continue
        # The subject builds on the object, so the object must have been born before the subject died.
        bad = earlier[0] > later[1]
        pieces = [piece for piece in r["evidence"] if not piece.get("boilerplate")]
        for entity_id, end in ((r["source"], "subject_kind"), (r["target"], "object_kind")):
            if not any(piece.get(end) == "mention" for piece in pieces):
                continue
            checked[entity_id] += 1
            if bad:
                conflicts[entity_id].append(r["id"])
    return {entity_id: ids for entity_id, ids in conflicts.items()
            if len(ids) >= config.lifetime_min_conflicts and len(ids) >= config.lifetime_min_share * checked[entity_id]}


def review(graph: dict, config: IdentityReviewConfig, candidates: list[dict] | None = None) -> list[dict]:
    """The entities to review, most consequential first. ``candidates`` (identity_candidates.jsonl)
    adds merge_undone; without them that sign is left out."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    reasons: dict[str, dict] = defaultdict(dict)
    for n in graph["nodes"]:
        if n["type"] not in config.types or n.get("generic"):
            continue
        if n["resolution_status"] != "reviewed" and n["link_status"] != "linked" \
                and (pairs := misfit_names(n, config.variant_similarity_floor)):
            reasons[n["id"]]["names_do_not_fit"] = pairs[:5]
        if n["link_status"] == "ambiguous" and n["mention_count"] >= config.ambiguous_mentions \
                and len(n["episode_ids"]) >= config.ambiguous_episodes:
            reasons[n["id"]]["ambiguous_often"] = {"mentions": n["mention_count"], "episodes": len(n["episode_ids"])}
        if n.get("role"):
            reasons[n["id"]]["example_name"] = n["role"].get("noun")
    by_item = defaultdict(list)
    for n in graph["nodes"]:
        if n["link_status"] == "linked" and n.get("qid") and not n.get("generic"):
            by_item[n["qid"]].append(n)
    for qid, members in by_item.items():
        if len(members) > 1:
            for n in members:
                if n["type"] in config.types:
                    reasons[n["id"]]["shares_item"] = {"qid": qid, "with": sorted(m["id"] for m in members if m is not n)}
    for entity_id, ids in lifetime_conflicts(nodes, graph["relations"], config).items():
        if nodes[entity_id]["type"] in config.types:
            reasons[entity_id]["lifetime_conflicts"] = sorted(ids)
    for row in candidates or []:
        if row["decision"] == "abstain" and row.get("retrieval_methods") == ["same_episode_entity"]:
            for side, other in (("left_corpus_entity_id", "right_corpus_entity_id"), ("right_corpus_entity_id", "left_corpus_entity_id")):
                if row[side] in nodes and nodes[row[side]]["type"] in config.types:
                    reasons[row[side]].setdefault("merge_undone", []).append(row[other])

    supported = defaultdict(int)
    for r in graph["relations"]:
        if r["decision"] == "supported":
            supported[r["source"]] += 1
            supported[r["target"]] += 1
    rows = []
    for entity_id, found in reasons.items():
        n = nodes[entity_id]
        if "merge_undone" in found:
            found["merge_undone"] = sorted(set(found["merge_undone"]))
        rows.append({"corpus_entity_id": entity_id, "label": n["label"], "type": n["type"],
                     "reasons": {k: found[k] for k in REASONS if k in found},
                     "serious": any(k in SERIOUS for k in found),
                     "exclude_from_views": any(k in config.exclude for k in found),
                     "impact": {"supported_relations": supported[entity_id], "mentions": n["mention_count"],
                                "episodes": len(n["episode_ids"])},
                     "link_status": n["link_status"], "qid": n.get("qid"), "method": REVIEW_METHOD})
    rows.sort(key=lambda r: (not r["serious"], -r["impact"]["supported_relations"], -r["impact"]["mentions"],
                             -r["impact"]["episodes"], r["corpus_entity_id"]))
    for rank, row in enumerate(rows, 1):
        row["priority"] = rank
    return rows
