"""Tests for the qualification of "discussed together" pairs (contextual.py) and for what the web
export keeps of them: every pair stays, with its passages; only the app's selection changes."""

import json

import pytest
from pydantic import ValidationError

from spoken_record.contextual import ContextualPolicy, eligible, qualify, summarize
from spoken_record.graph import co_occurrence
from spoken_record.passages import sentence_boundaries
from spoken_record.web_export import build_web_data, contextual_counts, relation_edges
from spoken_record.web_models import WebExportConfig

EPISODE = {"p1": "e1", "p2": "e1", "p3": "e2", "p4": "e3"}
POLICY = ContextualPolicy()


def kind(evidence, gaps, policy=POLICY):
    return qualify(summarize(evidence, gaps, EPISODE), policy)


def test_one_passage_is_close_adjacent_or_weak_by_the_closest_two_names():
    assert kind(["p1"], [0]) == "close"
    assert kind(["p1"], [1]) == "adjacent"
    assert kind(["p1"], [2]) == "weak"
    assert not eligible(summarize(["p1"], [2], EPISODE), POLICY)
    assert eligible(summarize(["p1"], [1], EPISODE), POLICY)


def test_two_distant_passages_are_repeated_in_one_episode_and_across_episodes():
    one = summarize(["p1", "p2"], [2, 2], EPISODE)
    assert qualify(one, POLICY) == "repeated" and one["episodes"] == 1
    across = summarize(["p1", "p3", "p4"], [2, 2, 2], EPISODE)
    assert qualify(across, POLICY) == "repeated" and across["episodes"] == 3
    # The threshold is a setting; three passages are asked for here.
    assert kind(["p1", "p2"], [2, 2], ContextualPolicy(repeated_passages=3)) == "weak"


def test_the_closest_passage_decides_and_each_count_is_kept():
    s = summarize(["p1", "p2", "p3"], [2, 1, 0], EPISODE)
    assert qualify(s, POLICY) == "close"
    assert (s["count"], s["same"], s["adjacent"], s["gap"], s["episodes"]) == (3, 1, 1, 0, 2)


def test_a_passage_listed_twice_counts_once_at_its_closest_gap():
    s = summarize(["p1", "p1"], [2, 0], EPISODE)
    assert (s["count"], s["same"], s["gap"]) == (1, 1, 0)
    # A repeated passage is not repeated evidence: still one passage, still weak.
    assert kind(["p1", "p1"], [2, 2]) == "weak"


def test_missing_gaps_are_not_called_weak():
    # Exports from before the sentence gaps: one shared passage is unknown, not weak.
    assert kind(["p1"], None) == "unknown"
    assert eligible(summarize(["p1"], None, EPISODE), POLICY)
    assert kind(["p1", "p3"], None) == "repeated"
    # A passage without sentence boundaries has no gap (null): not known, so not far apart.
    assert kind(["p1"], [None]) == "unknown"
    assert kind(["p1", "p2"], [None, 2]) == "repeated"
    assert kind(["p1", "p1"], [None, 1]) == "adjacent"


def test_no_evidence_is_never_eligible():
    s = summarize([], [], EPISODE)
    assert s["count"] == 0 and not eligible(s, POLICY)


def test_a_pair_can_be_weak_inside_the_filters_and_repeated_in_the_archive():
    evidence, gaps = ["p1", "p3"], [2, 2]
    assert kind(evidence, gaps) == "repeated"
    # Only episode e1 in view: one passage, sentences apart.
    inside = [(p, g) for p, g in zip(evidence, gaps) if EPISODE[p] == "e1"]
    assert kind([p for p, _ in inside], [g for _, g in inside]) == "weak"


def test_near_can_mean_one_sentence_only():
    strict = ContextualPolicy(near_gap=0)
    assert kind(["p1"], [1], strict) == "weak"
    assert kind(["p1"], [0], strict) == "close"


def test_the_policy_refuses_settings_that_mean_nothing():
    with pytest.raises(ValidationError):
        ContextualPolicy(near_gap=2)
    with pytest.raises(ValidationError):
        ContextualPolicy(repeated_passages=1)
    with pytest.raises(ValidationError):
        ContextualPolicy(something=True)


def test_a_crowded_passage_still_gives_each_pair_one_passage():
    # Fifteen names in one sentence: every pair is close there, and counts that one passage once.
    text = ", ".join(f"N{i}" for i in range(15)) + " all wrote. Then nothing."
    found = {f"n{i}": [{"passage_id": "p1", "start": text.index(f"N{i}"), "end": text.index(f"N{i}") + 2}] for i in range(15)}
    found["n0"].append({"passage_id": "p1", "start": text.index("nothing"), "end": text.index("nothing") + 7})
    pairs = co_occurrence(found, 1, {"p1": "e1"}, {"p1": sentence_boundaries(text, "en")})
    assert len(pairs) == 15 * 14 // 2
    assert all(r["count"] == 1 and r["gaps"] == [0] for r in pairs)
    assert {qualify(summarize(r["evidence"], r["gaps"], {"p1": "e1"}), POLICY) for r in pairs} == {"close"}


def graph(gap: int | None = 2):
    """A tiny graph: a and b share one passage, a and c share two, a named relation joins a and b."""
    passages = [{"id": p, "episode_id": e, "index": i, "char_start": 0, "char_end": 10, "start_s": 0, "end_s": 1,
                 "word_count": 2, "text": "x", "timing": []} for i, (p, e) in enumerate(sorted(EPISODE.items()))]
    node = lambda cid, label, pids: {"id": cid, "type": "Person", "label": label, "aliases": [], "qid": None, "link_status": "unlinked",
                                     "resolution_status": "resolved", "mentions": [{"passage_id": p, "start": 0, "end": 1} for p in pids],
                                     "generic": False}
    piece = {"candidate_id": "c1", "episode_id": "e1", "passage_id": "p1", "subject_kind": "mention", "object_kind": "mention",
             "score": 0.9, "nli": "supported", "entailment": 0.9, "boilerplate": False}
    return {"episodes": [{"id": e, "title": e, "source_key": e, "publication_date": None, "audio_url": None, "source_url": None,
                          "facets": {}, "passage_count": 1} for e in sorted(set(EPISODE.values()))],
            "passages": passages, "nodes": [node("a", "A", ["p1", "p3", "p4"]), node("b", "B", ["p1"]), node("c", "C", ["p3", "p4"]),
                                            node("d", "D", ["p1"])],
            "relations": [{"id": "r1", "source": "a", "predicate": "influenced_by", "target": "b", "decision": "supported",
                           "evidence": [piece]}],
            "co_occurrence": [{"id": "ab", "source": "a", "target": "b", "count": 1, "pmi": 0, "score": 0.1, "episodes": 1,
                               "gaps": [gap], "evidence": ["p1"]},
                              {"id": "ac", "source": "a", "target": "c", "count": 2, "pmi": 0, "score": 0.5, "episodes": 2,
                               "gaps": [2, 2], "evidence": ["p3", "p4"]},
                              {"id": "ad", "source": "a", "target": "d", "count": 1, "pmi": 0, "score": 0.1, "episodes": 1,
                               "gaps": [0], "evidence": ["p1"]}],
            "related": []}


def test_the_export_keeps_every_pair_and_says_which_are_weak():
    config = WebExportConfig(min_shared_passages=1)
    files = build_web_data(graph(), config, [])
    edges = json.loads(files["edges.json"])
    co = {e["id"] for e in edges if e["kind"] == "co_discussed"}
    assert co == {"ab", "ac", "ad"}, "weak pairs stay in the data with their passages"
    summary = json.loads(files["summary.json"])
    assert summary["co_discussed_classes"] == {"close": 1, "adjacent": 0, "repeated": 1, "unknown": 0, "weak": 1}
    assert summary["co_discussed_eligible"] == 2
    site = json.loads(files["site.json"])
    assert site["contextual"] == {"version": "near-or-repeated/1", "near_gap": 1, "repeated_passages": 2, "include_weak": False}


def test_named_relations_do_not_depend_on_the_contextual_rule():
    g = graph()
    strict, loose = WebExportConfig(contextual=ContextualPolicy(near_gap=0, repeated_passages=5)), WebExportConfig()
    assert relation_edges(g["relations"], strict) == relation_edges(g["relations"], loose)
    edges = json.loads(build_web_data(g, WebExportConfig(min_shared_passages=1, contextual=ContextualPolicy(repeated_passages=5)), [])["edges.json"])
    # The a-b pair is weak, and its named relation is still there with its evidence.
    assert [(e["source"], e["target"], e["evidence"]) for e in edges if e["kind"] == "relation"] == [("a", "b", ["p1"])]


def test_counts_of_an_export_without_gaps_call_nothing_weak():
    edges = [{"kind": "co_discussed", "evidence": ["p1"]}, {"kind": "co_discussed", "evidence": ["p1", "p3"]}]
    counts = contextual_counts(edges, EPISODE, WebExportConfig())
    assert counts["co_discussed_classes"]["weak"] == 0 and counts["co_discussed_classes"]["unknown"] == 1
    assert counts["co_discussed_eligible"] == 2


def test_the_views_read_every_pair_the_weak_ones_too():
    from spoken_record.views.areas import near_concepts
    from spoken_record.views.common import Archive
    files = build_web_data(graph(gap=None), WebExportConfig(min_shared_passages=1), [])
    archive = Archive({name: json.loads(data) for name, data in files.items()})
    # The analytical views count from all the evidence, not from what the map may draw.
    assert {g["id"] for g in archive.together} == {"ab", "ac", "ad"}
    # A passage without a known gap names nobody near anyone for the fingerprints.
    near = near_concepts(archive, 1)
    assert near[("a", "p1")] == {"d"} and ("b", "p1") not in near
