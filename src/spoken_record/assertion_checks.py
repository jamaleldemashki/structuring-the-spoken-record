"""Checks of the relations after the corpus resolved its entities (master plan 4.2).

The relation step types and checks a relation inside one episode. Merging by Wikidata item and
linking come later, and they can make a supported relation impossible: an end whose type changed
in the merge, two people who never lived at the same time, a title read as a second person. This
step checks every NLI-supported relation again, against the predicate registry and the lifetimes
the Wikidata claims give, and against what the focal sentence does with it (discourse.py):

  endpoint_type   an end's type is not one the predicate allows (the merge changed it, R-45)
  chronology      the lifetimes contradict the registry's temporal restriction: a teacher who died
                  before the student was born, an influence by someone born after the subject
                  died. Influence after death is allowed: only "born after the other died" counts.
                  Uncertain dates are widened (registry ``chronology``); without both lifetimes the
                  check is "unknown" and nothing is withheld
  discourse       no piece of supported evidence states the relation: every one is an analogy, a
                  comparison, an example, an item of a list, an objection or a negation, or one end is
                  a title of the other ("designation"), one coreference cluster joins both
                  ("same_referent"), or the idea is someone else's ("Plotinus' universal intellect":
                  "attributed_elsewhere")

A relation that fails one of them is "withheld": it stays in the records and in graph.json with its
reasons, for a researcher to inspect, and the app does not show it as a relation. One that passes
all is "asserted". The NLI verdict itself is not changed.

**Identity.** A failed chronology can mean the relation is wrong or the identity is. When one end
was linked on a weak name (one word, matched only through an alias, or shared as a word of another
candidate's label: "Ahmad", "Scotus"; not a word that is the item's whole label) and most of the
relations of its mentions make the item's lifetime impossible, the link is withdrawn
(``identity_conflicts``): the build merges again without it, and the name stays unresolved instead
of being read as a famous namesake. Names of two words or more are never withdrawn this way.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from typing import Literal

from pydantic import Field

from spoken_record.models import Record

METHOD = "assertion-checks/1"
OPEN = math.inf


class AssertionCheck(Record):
    assertion_id: str
    status: Literal["asserted", "withheld", "not_supported"]
    reasons: list[Literal["endpoint_type", "chronology", "discourse"]]
    subject_type: str
    object_type: str
    types_fit: bool
    chronology: Literal["possible", "impossible", "unknown", "not_applicable"]
    reverse_chronology: Literal["possible", "impossible", "unknown", "not_applicable"]
    # The supported pieces that state the relation, and why each other supported piece does not.
    assertive_candidate_ids: list[str]
    piece_reasons: dict[str, list[str]] = Field(default_factory=dict)
    method: Literal["assertion-checks/1"] = METHOD


class IdentityWithdrawal(Record):
    """A Wikidata link taken back because what the episodes say contradicts the item's lifetime."""
    corpus_entity_id: str
    qid: str
    weak_name: Literal["alias_only", "shared_word"]
    conflicting_assertion_ids: list[str]
    checked_relations: int = Field(ge=1)
    impossible_both_ways: bool
    method: Literal["assertion-checks/1"] = METHOD


def life_range(facts, chronology) -> tuple[float, float] | None:
    """The years a person may have lived, widened when the dates are approximate. An open end
    (living, or no death date) stays open."""
    life = getattr(facts, "life", None) if facts is not None else None
    if life is None or (life.start is None and life.end is None):
        return None
    margin = chronology.margin_years + (chronology.approximate_margin_years if life.approximate else 0)
    start = life.start - margin if life.start is not None else -OPEN
    end = life.end + margin if life.end is not None else OPEN
    return start, end


def chronology_of(predicate, subject_life, object_life) -> str:
    t = predicate.temporal
    if not (t.subject_later or t.overlap or t.object_not_after):
        return "not_applicable"
    if subject_life is None or object_life is None:
        return "unknown"
    ok = object_life[0] <= subject_life[1]
    if t.overlap:
        ok = ok and subject_life[0] <= object_life[1]
    return "possible" if ok else "impossible"


def piece_reasons(reading, predicate, discourse) -> list[str]:
    """Why a supported piece does not state the relation, empty when it does."""
    if reading is None or discourse is None:
        return []
    reasons = []
    if reading.designation:
        reasons.append("designation")
    if reading.same_cluster:
        reasons.append("same_referent")
    function = reading.function
    argument = predicate.lineage == "against" or predicate.category == "disagreement"
    # An argument is usually against someone else's idea, so whose idea it is says nothing there.
    if predicate.category in ("claim", "conceptual") and "Concept" in predicate.object_types and not argument \
            and any(c.kind == "possessor" and c.endpoint == "tail" for c in reading.cues):
        reasons.append("attributed_elsewhere")
    # Two who hold one view, side by side or one like the other, agree: that is what the predicate says.
    agreeing = predicate.category == "agreement" and reading.shared_view \
        and function in ("enumeration", "rhetorical_comparison")
    if function in discourse.non_assertive and not (function == "negation" and predicate.polarity_neutral) \
            and not agreeing:
        reasons.append(function)
    elif function in discourse.assertive_for_arguments and not argument:
        reasons.append(function)
    return reasons


def check_assertions(run_id, assertions, decisions, candidates, evidence, readings, entities, facts, registry,
                     discourse=None) -> list[AssertionCheck]:
    """One check per assertion. ``readings`` maps candidate IDs to discourse readings (none: every
    piece keeps the plain reading); ``facts`` maps corpus entity IDs to their Wikidata facts."""
    decision_of = {row.assertion_id: row for row in decisions}
    check_of = {row.candidate_id: row for row in evidence}
    type_of = {row.corpus_entity_id: row.type for row in entities}
    by_triple = defaultdict(list)
    for row in candidates:
        if row.decision == "accepted":
            by_triple[(row.head_corpus_entity_id, row.canonical_predicate, row.tail_corpus_entity_id)].append(row)
    out = []
    for assertion in assertions:
        predicate = registry.get(assertion.predicate)
        subject, obj = assertion.subject_corpus_entity_id, assertion.object_corpus_entity_id
        fits = type_of[subject] in predicate.subject_types and type_of[obj] in predicate.object_types
        s_life = life_range(facts.get(subject), registry.chronology)
        o_life = life_range(facts.get(obj), registry.chronology)
        forward = chronology_of(predicate, s_life, o_life)
        backward = chronology_of(predicate, o_life, s_life)
        matching = by_triple.get((subject, assertion.predicate, obj), [])
        supported = sorted(row.candidate_id for row in matching if check_of[row.candidate_id].decision == "supported")
        reasons_of = {cid: piece_reasons(readings.get(cid), predicate, discourse) for cid in supported}
        assertive = [cid for cid in supported if not reasons_of[cid]]
        decision = decision_of[assertion.assertion_id].decision
        reasons = []
        if decision == "supported":
            if not fits:
                reasons.append("endpoint_type")
            if forward == "impossible":
                reasons.append("chronology")
            if not assertive:
                reasons.append("discourse")
        status = "not_supported" if decision != "supported" else "withheld" if reasons else "asserted"
        out.append(AssertionCheck(created_by_run_id=run_id, assertion_id=assertion.assertion_id, status=status,
                                  reasons=reasons, subject_type=type_of[subject], object_type=type_of[obj],
                                  types_fit=fits, chronology=forward, reverse_chronology=backward,
                                  assertive_candidate_ids=assertive,
                                  piece_reasons={cid: r for cid, r in reasons_of.items() if r}))
    return out


def name_key(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", folded)


def label_words(label: str) -> set[str]:
    return {name_key(w) for w in re.split(r"[\s\-]+", label) if name_key(w)}


def weak_links(entities, link_decisions, wikidata_candidates) -> dict[str, str]:
    """Entities linked on a weak name, before the merge by item: every name is one word, and it is
    not a word of the item's label (an alias) or it is a word of another candidate's label too. A
    name that is the item's whole label ("Plotinus") is not weak unless another candidate has that
    whole label as well: the item is known by exactly this name."""
    candidates = defaultdict(list)
    for row in wikidata_candidates:
        candidates[row.corpus_entity_id].append(row)
    decision_of = {row.corpus_entity_id: row for row in link_decisions}
    out = {}
    for entity in entities:
        decision = decision_of.get(entity.corpus_entity_id)
        if decision is None or decision.decision != "linked":
            continue
        names = {name_key(s) for s in entity.observed_surfaces}
        if not names or any(len(s.split()) > 1 for s in entity.observed_surfaces):
            continue
        rows = candidates[entity.corpus_entity_id]
        chosen = next((c for c in rows if c.qid == decision.selected_qid), None)
        if chosen is None:
            continue
        own = label_words(chosen.label)
        rivals = [label_words(c.label) for c in rows if c.qid != chosen.qid]
        if not names <= own:
            out[entity.corpus_entity_id] = "alias_only"
        elif names == own and own not in rivals:
            continue
        elif any(names & words for words in rivals):
            out[entity.corpus_entity_id] = "shared_word"
    return out


def identity_conflicts(run_id, checks, assertions, candidates, evidence, unmerged_of_mention, weak, link_decisions,
                       chronology) -> list[IdentityWithdrawal]:
    """The weak links to withdraw. A relation counts for an entity when a supported piece names it
    (not a pronoun) with one of the entity's own mentions, as the entity was before the merge.

    A wrong identity gives every dated relation of the entity the wrong lifetime, while extraction
    errors are scattered. So a link is withdrawn only when at least ``withdraw_min_share`` of its
    checked relations are impossible, and either ``withdraw_min_conflicts`` of them are or one is
    impossible in both directions of time. One impossible relation among many is read as an
    extraction error: it is withheld, and the link stays."""
    check_of = {row.assertion_id: row for row in checks}
    nli = {row.candidate_id: row.decision for row in evidence}
    qid_of = {row.corpus_entity_id: row.selected_qid for row in link_decisions}
    by_triple = defaultdict(list)
    for row in candidates:
        if row.decision == "accepted" and nli.get(row.candidate_id) == "supported":
            by_triple[(row.head_corpus_entity_id, row.canonical_predicate, row.tail_corpus_entity_id)].append(row)
    checked, conflicts, hard = defaultdict(set), defaultdict(set), defaultdict(set)
    for assertion in assertions:
        check = check_of[assertion.assertion_id]
        if check.status == "not_supported" or check.chronology not in ("possible", "impossible"):
            continue
        for row in by_triple.get((assertion.subject_corpus_entity_id, assertion.predicate,
                                  assertion.object_corpus_entity_id), []):
            for kind, mention in ((row.head_endpoint_kind, row.head_mention_id), (row.tail_endpoint_kind, row.tail_mention_id)):
                entity = unmerged_of_mention.get(mention) if kind == "mention" else None
                if entity not in weak:
                    continue
                checked[entity].add(assertion.assertion_id)
                if check.chronology == "impossible":
                    conflicts[entity].add(assertion.assertion_id)
                    if check.reverse_chronology == "impossible":
                        hard[entity].add(assertion.assertion_id)
    out = []
    for entity in sorted(conflicts):
        found = conflicts[entity]
        if len(found) >= chronology.withdraw_min_share * len(checked[entity]) and (
                hard[entity] or len(found) >= chronology.withdraw_min_conflicts):
            out.append(IdentityWithdrawal(created_by_run_id=run_id, corpus_entity_id=entity, qid=qid_of[entity],
                                          weak_name=weak[entity], conflicting_assertion_ids=sorted(found),
                                          checked_relations=len(checked[entity]), impossible_both_ways=bool(hard[entity])))
    return out


def withdraw(link_decisions, withdrawals):
    """The link decisions with the withdrawn links taken back: ambiguous, with the reason."""
    gone = {row.corpus_entity_id: row for row in withdrawals}
    out = []
    for row in link_decisions:
        if row.corpus_entity_id in gone:
            w = gone[row.corpus_entity_id]
            row = row.model_copy(update={"decision": "ambiguous", "selected_qid": None, "confidence": None,
                "reason": f"link to {w.qid} withdrawn: the relations its mentions are in contradict the item's lifetime"})
        out.append(row)
    return out
