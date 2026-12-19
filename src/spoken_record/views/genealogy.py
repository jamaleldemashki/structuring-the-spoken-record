"""Genealogy: who built on whom, and who argued against whom, as the podcast states it.

Only relations the podcast states and the verification step supports are used, and every line
points from the earlier thinker to the later one. In the predicates of building on, the subject is
the later thinker ("A influenced by B" makes B the elder). Criticism and rejection say nothing
about time ("Ockham criticized Aquinas", but also "Aristotle was rejected by Ockham" may come out
either way), so there the lifetimes decide when both are known. Nothing is inferred from
co-occurrence.

Every line is checked against the lifetimes on record, and a line that does not fit is flagged,
never dropped: the passage may still say it, and the mistake may be the extraction's (direction),
the identity's (a namesake linked to the wrong person) or Wikidata's. The flags:

  born_after_death    the earlier one was born after the later one died, so the later one cannot
                      have built on them (or, arguing against, the subject is the one who died
                      first);
  order_reversed      building on, but the lifetimes put the earlier one more than
                      `reversed_margin` years after the later one (middles of the lives);
  no_overlap          a predicate that needs the two alive at once (`contemporary`: student of)
                      between two whose lives do not overlap.

A line with a missing year is not checked, and says so ("checked": false).
"""

from spoken_record.views.common import Archive
from spoken_record.views_models import GenealogyConfig


def genealogy(archive: Archive, config: GenealogyConfig) -> dict:
    kinds = {**{p: "builds_on" for p in config.builds_on}, **{p: "against" for p in config.against}}
    lines = []
    for g in archive.relations:
        if g["predicate"] not in kinds:
            continue
        if archive.entity[g["source"]]["type"] not in config.types or archive.entity[g["target"]]["type"] not in config.types:
            continue
        later, earlier = g["source"], g["target"]
        a, b = archive.middle(later), archive.middle(earlier)
        if kinds[g["predicate"]] == "against" and a is not None and b is not None and a < b:
            later, earlier = earlier, later
        checked, flags = chronology(archive, g, later, earlier, kinds[g["predicate"]], config)
        lines.append({"later": later, "earlier": earlier, "subject": g["source"], "predicate": g["predicate"], "label": g["label"],
                      "kind": kinds[g["predicate"]], "evidence": g["evidence"][:config.evidence_per_line],
                      "checked": checked, "flags": flags})
    people = sorted({t for line in lines for t in (line["later"], line["earlier"])})
    return {
        "lines": sorted(lines, key=lambda x: (x["earlier"], x["later"], x["predicate"])),
        "people": [{"id": t, "middle": archive.middle(t)} for t in people],
        "settings": {"builds_on": config.builds_on, "against": config.against, "contemporary": config.contemporary,
                     "reversed_margin": config.reversed_margin},
        "checks": {"lines": len(lines), "checked": sum(x["checked"] for x in lines),
                   "flagged": sum(bool(x["flags"]) for x in lines),
                   **{flag: sum(flag in x["flags"] for x in lines) for flag in FLAGS}},
    }


FLAGS = ("born_after_death", "order_reversed", "no_overlap")


def chronology(archive: Archive, relation: dict, later: str, earlier: str, kind: str, config: GenealogyConfig):
    """Whether a line could be checked against both lifetimes, and the flags it gets (FLAGS)."""
    life = {t: archive.entity[t].get("life") or {} for t in (later, earlier)}
    years = [life[t].get(k) for t in (later, earlier) for k in ("start", "end")]
    if any(y is None for y in years):
        return False, []
    later_start, later_end, earlier_start, earlier_end = years
    flags = []
    if kind == "builds_on":
        if earlier_start > later_end:
            flags.append("born_after_death")
        elif archive.middle(earlier) - archive.middle(later) > config.reversed_margin:
            flags.append("order_reversed")
    elif relation["source"] == earlier and earlier_end < later_start:
        # Arguing against: the lifetimes made the subject the earlier one, who died before the other was born.
        flags.append("born_after_death")
    if relation["predicate"] in config.contemporary and (earlier_end < later_start or later_end < earlier_start) \
            and "born_after_death" not in flags:
        flags.append("no_overlap")
    return True, flags
