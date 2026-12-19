"""How strong the evidence of a "discussed together" pair is: close, adjacent, repeated or weak.

Two topics are "discussed together" when one passage names both (graph.co_occurrence). That is a
wide net: a passage of some three hundred words can name two people in unrelated places. Every such
pair stays in the graph and in the app data with all its passages; this module only says what kind
of evidence a pair has, from the passages given, so the map can leave the weakest out of normal
exploration and the reader can bring them back (web/src/lib/strength.ts mirrors these rules):

    close      named in one sentence at least once
    adjacent   named in adjacent sentences at least once, never in one
    repeated   never that near, but named together in at least ``repeated_passages`` passages
    weak       one passage only, several sentences apart
    unknown    one passage, and the data does not say how far apart (exports made before the
               sentence gaps, or a passage without sentence boundaries): not called weak, since
               that is not known

The classes describe how close and how often two names stand in the transcript. They do not say
that the two are related, nor how, nor that anything said of them is true. The rules use only
sentence gaps, passage and episode counts, so they hold for any archive. ADR-0021 gives the
reasons and the measurements.
"""

from pydantic import BaseModel, ConfigDict, Field

from spoken_record.graph import FAR

QUALIFICATION_VERSION = "near-or-repeated/1"
CLASSES = ("close", "adjacent", "repeated", "unknown", "weak")


class ContextualPolicy(BaseModel):
    """Which pairs the map may draw. The defaults are the measured choice (ADR-0021)."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: str = QUALIFICATION_VERSION
    # The largest sentence gap that counts as near: 0 one sentence only, 1 adjacent sentences too.
    # Gaps are stored only up to graph.FAR (2, further apart), so 1 is the largest useful value.
    near_gap: int = Field(default=1, ge=0, le=FAR - 1)
    # From how many shared passages a pair that is never near counts as repeated. 1 would make
    # every pair eligible, so the rule starts at 2.
    repeated_passages: int = Field(default=2, ge=2)
    # Whether the app opens with the weak pairs drawn as well. The reader can switch them on and
    # off in the filters; true gives the selection of builds before this rule.
    include_weak: bool = False


def summarize(evidence: list[str], gaps: list[int] | None, episode_of: dict[str, str]) -> dict:
    """The evidence of one pair in the given passages: distinct passages, the closest known gap (None
    when no passage has one), how many passages name the two in one sentence and in adjacent ones,
    and the episodes. A passage listed twice counts once, at its closest gap, so a repeated mention
    never counts twice."""
    gap_of: dict[str, int | None] = {}
    for i, pid in enumerate(evidence):
        g = gaps[i] if gaps is not None else None
        known = [x for x in (g, gap_of.get(pid)) if x is not None]
        gap_of[pid] = min(known) if known else None
    passages = sorted(gap_of)
    known = [g for g in gap_of.values() if g is not None]
    return {"count": len(passages), "gap": min(known) if known else None,
            "same": sum(g == 0 for g in known), "adjacent": sum(g == 1 for g in known),
            "episodes": len({episode_of[p] for p in passages})}


def qualify(summary: dict, policy: ContextualPolicy) -> str:
    """The class of a pair's evidence (see the top of this module)."""
    gap = summary["gap"]
    if gap == 0:
        return "close"
    if gap is not None and gap <= policy.near_gap:
        return "adjacent"
    if summary["count"] >= policy.repeated_passages:
        return "repeated"
    return "unknown" if gap is None else "weak"


def eligible(summary: dict, policy: ContextualPolicy) -> bool:
    """Whether normal exploration may draw the pair. Only weak pairs are left out."""
    return summary["count"] > 0 and qualify(summary, policy) != "weak"
