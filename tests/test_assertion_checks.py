"""The checks of the relations after the merge (assertion_checks.py), on small invented records."""

from pathlib import Path
from types import SimpleNamespace as N

import pytest

from spoken_record.assertion_checks import (check_assertions, identity_conflicts, life_range, weak_links,
                                            withdraw)
from spoken_record.discourse_models import Cue, DiscourseConfig, RelationReading
from spoken_record.linking_models import LinkDecision
from spoken_record.predicates import Chronology, PredicateRegistry

CONFIG = Path(__file__).resolve().parents[1] / "config"
REGISTRY = PredicateRegistry.model_validate_json((CONFIG / "predicates.hop-v2.json").read_bytes())
DISCOURSE = DiscourseConfig.model_validate_json((CONFIG / "discourse.en-v1.json").read_bytes())


def life(start, end, approximate=False):
    return N(life=N(start=start, end=end, approximate=approximate))


def records(predicate, subject_type="Person", object_type="Person", pieces=("c1",), supported=True):
    entities = [N(corpus_entity_id="s", type=subject_type), N(corpus_entity_id="o", type=object_type)]
    assertion = N(assertion_id="a1", subject_corpus_entity_id="s", predicate=predicate, object_corpus_entity_id="o")
    candidates = [N(candidate_id=c, decision="accepted", head_corpus_entity_id="s", canonical_predicate=predicate,
                    tail_corpus_entity_id="o", head_endpoint_kind="mention", head_mention_id=f"{c}h",
                    tail_endpoint_kind="mention", tail_mention_id=f"{c}t") for c in pieces]
    evidence = [N(candidate_id=c, decision="supported") for c in pieces]
    decision = N(assertion_id="a1", decision="supported" if supported else "insufficient")
    return [assertion], [decision], candidates, evidence, entities


def reading(candidate_id, function="historical_assertion", cues=(), designation=(), same_cluster=False,
            shared_view=False):
    return RelationReading(created_by_run_id="t", candidate_id=candidate_id, episode_id="ep", sentence_id="s",
                           function=function, cues=list(cues), designation=list(designation), same_cluster=same_cluster,
                           shared_view=shared_view)


def check(predicate, facts=None, readings=None, **kwargs):
    assertions, decisions, candidates, evidence, entities = records(predicate, **kwargs)
    (row,) = check_assertions("t", assertions, decisions, candidates, evidence, readings or {}, entities,
                              facts or {}, REGISTRY, DISCOURSE)
    return row


def test_a_plain_supported_relation_is_asserted():
    row = check("student_of", {"s": life(1100, 1160), "o": life(1079, 1142)})
    assert (row.status, row.reasons, row.chronology) == ("asserted", [], "possible")


@pytest.mark.parametrize("predicate, subject, object_, expected", [
    # A teacher who died before the student was born.
    ("student_of", (1500, 1560), (1300, 1350), "impossible"),
    # An influence by someone born after the subject died.
    ("influenced_by", (354, 430), (1926, 1991), "impossible"),
    # An influence long after the other's death is how influence usually works.
    ("influenced_by", (1600, 1650), (-427, -347), "possible"),
    # One can criticize the dead, but not the unborn.
    ("criticized", (1058, 1111), (980, 1037), "possible"),
    ("criticized", (980, 1037), (1058, 1111), "impossible"),
    # Agreement is symmetric and has no rule of time.
    ("agreed_with", (980, 1037), (1058, 1111), "not_applicable"),
])
def test_the_lifetimes_follow_the_rule_of_the_predicate(predicate, subject, object_, expected):
    row = check(predicate, {"s": life(*subject), "o": life(*object_)})
    assert row.chronology == expected
    assert (row.status == "withheld") == (expected == "impossible")


def test_uncertain_dates_are_widened_and_missing_ones_withhold_nothing():
    # Twenty years apart is impossible with exact dates, possible once a floruit is widened (by 25).
    assert check("student_of", {"s": life(1200, 1260), "o": life(1100, 1180)}).chronology == "impossible"
    assert check("student_of", {"s": life(1200, 1260), "o": life(1100, 1180, approximate=True)}).chronology == "possible"
    assert check("student_of", {"s": life(1200, 1260), "o": life(1100, 1170, approximate=True)}).chronology == "impossible"
    assert life_range(life(None, 1170), Chronology())[0] == float("-inf")
    row = check("student_of", {"s": life(1200, 1260)})
    assert (row.chronology, row.status) == ("unknown", "asserted")


def test_an_end_of_a_type_the_predicate_does_not_allow_is_withheld():
    row = check("student_of", object_type="Work")
    assert (row.status, row.reasons, row.types_fit) == ("withheld", ["endpoint_type"], False)


def test_a_relation_no_piece_states_is_withheld_and_one_that_states_it_is_enough():
    analogy = reading("c1", "analogy", [Cue(kind="analogy", text="the way", char_start=0, char_end=7, endpoint="tail")])
    row = check("influenced_by", readings={"c1": analogy})
    assert (row.status, row.reasons, row.piece_reasons) == ("withheld", ["discourse"], {"c1": ["analogy"]})
    row = check("influenced_by", readings={"c1": analogy, "c2": reading("c2")}, pieces=("c1", "c2"))
    assert (row.status, row.assertive_candidate_ids) == ("asserted", ["c2"])


def test_a_title_of_the_other_end_and_one_referent_twice_state_nothing():
    assert check("influenced_by", readings={"c1": reading("c1", designation=["head"])}).piece_reasons == {
        "c1": ["designation"]}
    assert check("influenced_by", readings={"c1": reading("c1", same_cluster=True)}).piece_reasons == {
        "c1": ["same_referent"]}


def test_a_reported_disagreement_states_a_criticism_but_not_an_influence():
    disagreement = {"c1": reading("c1", "reported_disagreement")}
    assert check("criticized", readings=disagreement).status == "asserted"
    assert check("influenced_by", readings=disagreement).status == "withheld"


def test_a_negation_does_not_undo_a_view_on_an_idea():
    negated = {"c1": reading("c1", "negation")}
    assert check("view_on", object_type="Concept", readings=negated).status == "asserted"
    assert check("student_of", readings=negated).status == "withheld"


def test_an_idea_owned_by_someone_else_is_not_the_subjects_view():
    owned = {"c1": reading("c1", cues=[Cue(kind="possessor", text="Proclus", char_start=0, char_end=7, endpoint="tail")])}
    assert check("view_on", object_type="Concept", readings=owned).piece_reasons == {"c1": ["attributed_elsewhere"]}
    # Rejecting someone else's idea is the usual case of an argument: whose it is says nothing there.
    assert check("rejected", object_type="Concept", readings=owned).status == "asserted"


@pytest.mark.parametrize("function", ["enumeration", "rhetorical_comparison"])
def test_two_who_hold_one_view_agree_and_nothing_else_follows(function):
    shared = {"c1": reading("c1", function, shared_view=True)}
    assert check("agreed_with", readings=shared).status == "asserted"
    assert check("agreed_with", readings={"c1": reading("c1", function)}).status == "withheld"
    assert check("influenced_by", readings=shared).status == "withheld"
    assert check("agreed_with", readings={"c1": reading("c1", "hypothetical_example", shared_view=True)}).status == "withheld"


def test_a_relation_nli_did_not_support_is_left_as_it_was():
    row = check("student_of", {"s": life(1500, 1560), "o": life(1300, 1350)}, supported=False)
    assert (row.status, row.reasons) == ("not_supported", [])


def decision(entity, qid, decided="linked"):
    return LinkDecision(created_by_run_id="t", decision_id=f"d{entity}", corpus_entity_id=entity, entity_type="Person",
                        canonical_label=entity, candidate_ids=[f"k{entity}"], selected_qid=qid if decided == "linked" else None,
                        decision=decided, confidence=.8 if decided == "linked" else None, margin=.2, reason="test")


def test_weak_links_are_single_names_matched_through_an_alias_or_shared_with_a_rival():
    entities = [N(corpus_entity_id="e1", observed_surfaces=["Ahmad"]), N(corpus_entity_id="e2", observed_surfaces=["Scotus"]),
                N(corpus_entity_id="e3", observed_surfaces=["Plotinus"]),
                N(corpus_entity_id="e4", observed_surfaces=["Ibn Rushd", "Averroes"]),
                N(corpus_entity_id="e5", observed_surfaces=["Plato"])]
    candidates = [N(corpus_entity_id="e1", qid="Q1", label="Muhammad"),
                  N(corpus_entity_id="e2", qid="Q2", label="John Duns Scotus"),
                  N(corpus_entity_id="e2", qid="Q3", label="John Scotus Eriugena"),
                  N(corpus_entity_id="e3", qid="Q4", label="Plotinus"), N(corpus_entity_id="e3", qid="Q6", label="Plotinus Street"),
                  N(corpus_entity_id="e4", qid="Q5", label="Averroes"),
                  N(corpus_entity_id="e5", qid="Q7", label="Plato"), N(corpus_entity_id="e5", qid="Q8", label="Plato")]
    found = weak_links(entities, [decision("e1", "Q1"), decision("e2", "Q3"), decision("e3", "Q4"), decision("e4", "Q5"),
                                  decision("e5", "Q7")], candidates)
    # "Plotinus" is the item's whole label, and no rival is called exactly that: not weak. A rival
    # with the same whole label (an exact namesake) keeps the name weak.
    assert found == {"e1": "alias_only", "e2": "shared_word", "e5": "shared_word"}


def conflict_case(rows):
    """``rows``: (assertion, chronology, reverse) for relations naming the weak entity "w"."""
    checks = [N(assertion_id=a, status="withheld" if c == "impossible" else "asserted", chronology=c,
                reverse_chronology=r) for a, c, r in rows]
    assertions = [N(assertion_id=a, subject_corpus_entity_id="W", predicate="student_of", object_corpus_entity_id=a)
                  for a, *_ in rows]
    candidates = [N(candidate_id=f"c{a}", decision="accepted", head_corpus_entity_id="W", canonical_predicate="student_of",
                    tail_corpus_entity_id=a, head_endpoint_kind="mention", head_mention_id=f"m{a}",
                    tail_endpoint_kind="mention", tail_mention_id=f"t{a}") for a, *_ in rows]
    evidence = [N(candidate_id=f"c{a}", decision="supported") for a, *_ in rows]
    return identity_conflicts("t", checks, assertions, candidates, evidence, {f"m{a}": "w" for a, *_ in rows},
                              {"w": "alias_only"}, [decision("w", "Q1")], Chronology())


def test_a_weak_link_is_withdrawn_when_no_direction_of_time_allows_a_relation():
    (row,) = conflict_case([("a1", "impossible", "impossible"), ("a2", "possible", "possible")])
    assert (row.corpus_entity_id, row.qid, row.impossible_both_ways, row.checked_relations) == ("w", "Q1", True, 2)


def test_one_impossible_relation_among_many_is_an_extraction_error_and_the_link_stays():
    # Impossible both ways, but only one of three: most relations fit the item's lifetime.
    assert not conflict_case([("a1", "impossible", "impossible"), ("a2", "possible", "possible"), ("a3", "possible", "possible")])


def test_a_weak_link_is_withdrawn_when_most_of_its_relations_are_impossible():
    assert conflict_case([("a1", "impossible", "possible"), ("a2", "impossible", "possible"), ("a3", "possible", "possible")])
    assert not conflict_case([("a1", "impossible", "possible"), ("a2", "possible", "possible"), ("a3", "possible", "possible")])
    assert not conflict_case([("a1", "impossible", "possible")])


def test_a_withdrawn_link_becomes_an_open_identity():
    (row,) = conflict_case([("a1", "impossible", "impossible")])
    (taken,) = withdraw([decision("w", "Q1")], [row])
    assert (taken.decision, taken.selected_qid, taken.confidence) == ("ambiguous", None, None)
    assert "withdrawn" in taken.reason and taken.candidate_ids
