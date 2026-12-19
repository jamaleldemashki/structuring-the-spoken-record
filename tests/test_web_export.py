"""Tests for the knowledge graph and the web app data made from it: edge meaning, passage
offsets and the site config."""

import json
import math
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from spoken_record.graph import association, co_occurrence, primary_passage
from spoken_record.web_export import co_discussed_edges, episode_code, episode_title, relation_edges, site_row
from spoken_record.web_models import SiteConfig, WebExportConfig


def occ(*pids):
    return [{"passage_id": p, "start": 0, "end": 1} for p in pids]


def test_co_occurrence_counts_distinct_passages_and_the_app_keeps_configured_types():
    found = {"a": occ("p1", "p1", "p2", "p3"), "b": occ("p1", "p2"), "c": occ("p1"), "place": occ("p1", "p2")}
    pairs = co_occurrence(found, 10)
    ab = next(row for row in pairs if (row["source"], row["target"]) == ("a", "b"))
    assert ab["count"] == 2 and ab["evidence"] == ["p1", "p2"]
    assert ab["pmi"] == round(math.log(2 * 10 / (3 * 2)), 4)
    # The graph keeps every pair, also places and single shared passages.
    assert {(row["source"], row["target"]) for row in pairs} >= {("a", "place"), ("a", "c")}
    types = {"a": "Person", "b": "Concept", "c": "Person", "place": "Place"}
    edges = co_discussed_edges(pairs, types, WebExportConfig())
    assert [(e["source"], e["target"], e["count"], e["kind"]) for e in edges] == [("a", "b", 2, "co_discussed")]


def test_association_ranks_pairs_mostly_named_together_and_weighs_the_evidence():
    assert association(0, 5, 5) == 0
    assert association(3, 10, 40) == association(3, 40, 10), "symmetric"
    assert association(2, 2, 2) == math.log(3), "always together: the cosine is 1"
    assert association(10, 20, 20) > association(1, 1, 1), "ten shared passages beat one of two rare entities"
    assert association(5, 10, 10) > association(5, 10, 200), "a partner named everywhere counts less"
    assert association(2, 0, 1) == association(2, 2, 2), "a missing frequency is raised to the shared count"


def test_co_occurrence_carries_its_score_and_episodes_and_counts_a_passage_once():
    # a is named twice in p1: still one passage. p1 and p2 are in one episode, p3 in another.
    found = {"a": occ("p1", "p1", "p2", "p3"), "b": occ("p1", "p2", "p3"), "c": occ("p3")}
    pairs = co_occurrence(found, 10, {"p1": "e1", "p2": "e1", "p3": "e2"})
    ab = next(row for row in pairs if (row["source"], row["target"]) == ("a", "b"))
    assert ab["count"] == 3 and ab["episodes"] == 2
    assert ab["score"] == round(association(3, 3, 3), 6)
    ac = next(row for row in pairs if (row["source"], row["target"]) == ("a", "c"))
    assert ac["episodes"] == 1 and ac["score"] == round(association(1, 3, 1), 6)
    edges = co_discussed_edges(pairs, {"a": "Person", "b": "Person", "c": "Person"}, WebExportConfig(min_shared_passages=1))
    assert {(e["source"], e["target"]): (e["score"], e["episodes"]) for e in edges}[("a", "b")] == (ab["score"], 2)
    # Without episodes the pair keeps its score, and the export does not invent a count.
    [row] = co_occurrence({"a": occ("p1"), "b": occ("p1")}, 1)
    assert "episodes" not in row and "episodes" not in co_discussed_edges([row], {"a": "Person", "b": "Person"}, WebExportConfig(min_shared_passages=1))[0]


def test_co_occurrence_says_how_many_sentences_lie_between_the_closest_two_mentions():
    from spoken_record.passages import sentence_boundaries
    text = "Abelard taught Heloise. Later he wrote. Much later still, Bernard was angry. Nobody knew."
    at = lambda name: [{"passage_id": "p1", "start": text.index(name), "end": text.index(name) + len(name)}]
    found = {"abelard": at("Abelard"), "heloise": at("Heloise"), "bernard": at("Bernard"), "nobody": at("Nobody")}
    found["he"] = [{"passage_id": "p1", "start": text.index("he wrote"), "end": text.index("he wrote") + 2}]
    found["other"] = [{"passage_id": "p2", "start": 0, "end": 3}]
    found["abelard"].append({"passage_id": "p2", "start": 5, "end": 8})
    sentences = {"p1": sentence_boundaries(text, "en"), "p2": []}
    gaps = {(r["source"], r["target"]): r["gaps"] for r in co_occurrence(found, 2, None, sentences)}
    assert gaps[("abelard", "heloise")] == [0]
    assert gaps[("abelard", "he")] == [1]
    assert gaps[("abelard", "bernard")] == [2] and gaps[("abelard", "nobody")] == [2], "two or more apart"
    # Without sentence boundaries the gap of a passage is not known: null, neither near nor far.
    assert gaps[("abelard", "other")] == [None]
    # The gaps go into the app data with the rest of the pair, aligned with the evidence.
    [edge] = co_discussed_edges([r for r in co_occurrence(found, 2, None, sentences)
                                 if (r["source"], r["target"]) == ("abelard", "heloise")],
                                {"abelard": "Person", "heloise": "Person"}, WebExportConfig(min_shared_passages=1))
    assert edge["gaps"] == [0] and edge["evidence"] == ["p1"]
    # Without sentences there are no gaps, as in builds from before them.
    assert all("gaps" not in r for r in co_occurrence(found, 2))


def test_only_supported_relations_become_edges_with_their_supported_evidence():
    def evidence(passage, nli, score):
        return {"passage_id": passage, "episode_id": "e1", "nli": nli, "score": score,
                "subject_kind": "mention", "object_kind": "mention"}
    relations = [{"source": "s", "target": "o", "predicate": "authored", "decision": "supported",
                  "supported_confidence": 0.81234, "evidence": [evidence("p2", "supported", .81234),
                  evidence("p1", "supported", .7), evidence("p2", "supported", .6), evidence("p3", "abstain", .9)]},
                 {"source": "s", "target": "x", "predicate": "student_of", "decision": "abstain",
                  "supported_confidence": None, "evidence": [evidence("p4", "abstain", .9)]}]
    [edge] = relation_edges(relations, WebExportConfig())
    assert (edge["source"], edge["target"], edge["label"], edge["status"]) == ("s", "o", "wrote", "nli_supported")
    assert sorted(edge["evidence"]) == ["p1", "p2"] and edge["confidence"] == 0.8123
    assert edge["inverse_label"] == "wrote (by)", "without a configured inverse the direction stays readable"
    [edge] = relation_edges(relations, WebExportConfig(inverse_labels={"authored": "written by"}))
    assert edge["inverse_label"] == "written by"
    assert "group" not in edge
    [edge] = relation_edges(relations, WebExportConfig(predicate_groups={"authored": "Texts"}))
    assert edge["group"] == "Texts"
    assert relation_edges(relations, WebExportConfig(hidden_predicates=["authored"])) == []


def test_a_relation_says_what_it_rests_on_and_lists_its_strongest_evidence_first():
    def piece(passage, episode, nli="supported", score=0.5, entail=None, reverse=None, pronoun=False, boilerplate=False):
        row = {"passage_id": passage, "episode_id": episode, "nli": nli, "score": score, "boilerplate": boilerplate,
               "subject_kind": "coreference_reference" if pronoun else "mention", "object_kind": "mention"}
        if entail is not None:
            row["entailment"] = entail
        if reverse is not None:
            row["reverse_entailment"] = reverse
        return row
    relation = {"source": "s", "target": "o", "predicate": "criticized", "decision": "supported", "evidence": [
        piece("p1", "e1", score=0.9, entail=0.95, pronoun=True), piece("p2", "e1", score=0.4, entail=0.93, reverse=0.2),
        piece("p3", "e2", score=0.6, entail=0.99, reverse=0.1), piece("p4", "e2", "contradicted", entail=0.01),
        piece("p5", "e3", "contradicted", boilerplate=True), piece("p6", "e3", "abstain", entail=0.5)]}
    [edge] = relation_edges([relation], WebExportConfig())
    # Named ends before a pronoun, then the higher entailment.
    assert edge["evidence"] == ["p3", "p2", "p1"]
    assert edge["support"] == {"passages": 3, "episodes": 2, "named_passages": 2, "contradicted": 1,
                               "entailment": 0.99, "reverse_entailment": 0.2, "proposal": 0.9}
    # The proposing model's score stays where it was, apart from the check's.
    assert edge["confidence"] == 0.9


def test_primary_passage_is_the_one_containing_the_first_character():
    passages = {"p1": SimpleNamespace(char_start=0, char_end=10), "p2": SimpleNamespace(char_start=10, char_end=20)}
    assert primary_passage(SimpleNamespace(mention_id="m", char_start=12, passage_ids=["p1", "p2"]), passages) == "p2"
    with pytest.raises(ValueError, match="outside"):
        primary_passage(SimpleNamespace(mention_id="m", char_start=25, passage_ids=["p1"]), passages)


def test_site_config_drives_episode_codes_and_lists_every_present_type():
    episode = {"title": "243. Aquinas on Being", "source_key": "ep-243", "facets": {"sub_show": "HoP"}}
    hop = SiteConfig(series_facet="sub_show", episode_number_pattern=r"\s*(\d+)\.")
    assert (episode_code(episode, hop), episode_title(episode, hop)) == ("HoP 243", "Aquinas on Being")
    # The rule HoP uses (config/web.hop-v3.json): early titles write "110 - ", later ones "243. ",
    # and a letter can belong to the number (300a and 300b are two episodes).
    import json
    from pathlib import Path
    pattern = json.loads(Path("config/web.hop-v3.json").read_text())["site"]["episode_number_pattern"]
    real = SiteConfig(series_facet="sub_show", episode_number_pattern=pattern)
    for title, code, rest in [("110 - Life and Time: Augustine's Confessions", "HoP 110", "Life and Time: Augustine's Confessions"),
                              ("243. Aquinas on Being", "HoP 243", "Aquinas on Being"),
                              ("300a. The Relevance of Ancient Philosophy Today", "HoP 300a", "The Relevance of Ancient Philosophy Today")]:
        e = {**episode, "title": title}
        assert (episode_code(e, real), episode_title(e, real)) == (code, rest)
    generic = SiteConfig()
    assert (episode_code(episode, generic), episode_title(episode, generic)) == ("ep-243", "243. Aquinas on Being")
    row = site_row(generic, {"Person", "Language"})
    assert row["entity_types"][-1] == {"type": "Language", "label": "Language", "plural": "Language", "visible_by_default": False}
    assert row["series_label"] is None and row["lifespan_type"] == "Person"
    # Everything opens at step 0, the specific named relations; the sliders ask for more.
    assert (row["co_discussed_level"], row["co_discussed_item_level"]) == (0, 0)
    real = WebExportConfig.model_validate_json(Path("config/web.hop-v3.json").read_bytes()).site
    assert (real.co_discussed_level, real.co_discussed_item_level) == (0, 0)
    with pytest.raises(ValidationError):
        SiteConfig(co_discussed_item_level=1.5)
    with pytest.raises(ValidationError):
        SiteConfig(episode_number_pattern=r"\d+")
    with pytest.raises(ValidationError):
        SiteConfig(lived_presets=[{"label": "Backwards", "start": 1500, "end": 500}])


def test_a_list_too_large_to_serve_is_split_into_parts_of_whole_items():
    from spoken_record.web_export import encode, split_large
    items = [{"id": f"e{i:03d}", "pad": "x" * 40} for i in range(100)]
    files = {"edges.json": encode(items), "site.json": encode({"name": "small"})}
    limit = len(files["edges.json"]) // 3
    out = split_large(files, limit)
    assert out["site.json"] == files["site.json"]
    names = json.loads(out["edges.json"])["split_parts"]
    assert len(names) >= 3 and all(len(out[n]) <= limit for n in names)
    assert [row for n in names for row in json.loads(out[n])] == items
    assert split_large(files, limit) == out  # the same parts every time, so validation can compare them
    with pytest.raises(ValueError, match="not a list"):
        split_large({"search.json": encode({"data": "y" * 500})}, 100)


def test_a_split_file_is_read_back_whole(tmp_path):
    """The views step reads the export's data again (spoken-record views)."""
    from spoken_record.web_export import encode, read_joined, split_large
    items = [{"id": f"e{i:03d}", "pad": "x" * 40} for i in range(50)]
    files = {"edges.json": encode(items), "site.json": encode({"name": "small"})}
    for name, data in split_large(files, len(files["edges.json"]) // 4).items():
        (tmp_path / name).write_bytes(data)
    assert read_joined(tmp_path, "edges.json") == files["edges.json"]
    assert read_joined(tmp_path, "site.json") == files["site.json"]
