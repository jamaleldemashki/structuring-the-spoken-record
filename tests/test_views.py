"""The analytical views on a small made-up archive, with a word-hashing encoder instead of MPNet."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from spoken_record.views import FILES, build_views, view_files
from spoken_record.views.areas import classify, singular
from spoken_record.views.common import Archive, sentence_at
from spoken_record.views.genealogy import genealogy
from spoken_record.views.centuries import centuries
from spoken_record.views.history import place_passages
from spoken_record.views_models import AreasConfig, CenturiesConfig, GenealogyConfig, HistoryConfig, ViewsConfig

pytest.importorskip("sklearn")
pytest.importorskip("networkx")


def encode(texts):
    """Texts sharing words get similar vectors."""
    out = []
    for text in texts:
        v = np.zeros(64)
        for word in text.lower().replace(".", " ").split():
            v[int(hashlib.sha1(word.encode()).hexdigest(), 16) % 64] += 1
        out.append(v / (np.linalg.norm(v) or 1))
    return np.array(out)


AREAS = {"taxonomy": "test", "areas": [
    {"key": "mind", "label": "Mind", "terms": ["soul", "intellect", "will", "memory"]},
    {"key": "logic", "label": "Logic", "terms": ["syllogism", "proposition", "argument", "term"]},
    {"key": "god", "label": "Theology", "terms": ["god", "grace", "faith", "trinity"]}],
    "min_mentions": 2, "min_passages": 2, "subject": "philosophy",
    # As in HoP's settings: there is no default, what counts as a tradition belongs to the subject.
    "tradition_pattern": "(philosophy|ism|ists?|tradition|thought)$"}
PERIODS = {"periods": [{"key": "old", "label": "Old", "start": -500, "end": 500},
                       {"key": "mid", "label": "Middle", "start": 500, "end": 1500}],
           "min_dated_passages": 2, "min_sentences": 2, "permutations": 50, "controls": 20}


def archive_data():
    """Three episodes; people with and without dates; concepts of three kinds of talk."""
    people = {"plato": (-427, -347), "aristotle": (-384, -322), "aquinas": (1225, 1274), "ockham": (1287, 1347), "nobody": None}
    words = {"mind": ["soul", "intellect", "memory", "will", "imagination", "sensation"],
             "logic": ["syllogism", "proposition", "term", "argument", "fallacy", "inference"],
             "god": ["god", "grace", "faith", "trinity", "providence", "salvation"]}
    entities, passages = {}, []

    def mention(eid, label, kind, pid, start, life=None):
        e = entities.setdefault(eid, {"id": eid, "label": label, "type": kind, "aliases": [], "occurrences": [],
                                      "episode_ids": [], "mention_count": 0, **({"life": life} if life else {})})
        e["occurrences"].append({"passage_id": pid, "start": start, "end": start + len(label)})
        e["mention_count"] += 1

    rng = np.random.default_rng(0)
    for i in range(60):
        area = list(words)[i % 3]
        who = [["plato", "aristotle"], ["aquinas", "ockham"], ["plato", "aquinas"], ["nobody"]][i % 4]
        concepts = list(rng.choice(words[area], 3, replace=False))
        text = ""
        pid, episode = f"p{i:02d}", f"e{i % 3}"
        spans = []
        for name in who + concepts:
            sentence = f"Here {name} is discussed with care in this passage about {area} matters. "
            spans.append((name, len(text) + 5))
            text += sentence
        passages.append({"id": pid, "episode_id": episode, "index": i, "text": text})
        for name, start in spans:
            if name in people:
                life = people[name] and {"start": people[name][0], "end": people[name][1]}
                mention(name, name, "Person", pid, start, life)
            else:
                mention(name, name, "Concept", pid, start)
    mention("thomism", "Thomism", "Concept", "p01", 0)
    mention("thomism", "Thomism", "Concept", "p02", 0)
    edges = [
        {"kind": "relation", "source": "aquinas", "target": "aristotle", "predicate": "influenced_by", "evidence": ["p01"], "label": "influenced by"},
        {"kind": "relation", "source": "ockham", "target": "aquinas", "predicate": "criticized", "evidence": ["p05"], "label": "criticized"},
        {"kind": "relation", "source": "plato", "target": "ockham", "predicate": "rejected", "evidence": ["p05"], "label": "rejected"},
        {"kind": "relation", "source": "aquinas", "target": "god", "predicate": "view_on", "evidence": ["p02"], "label": "view on"},
        {"kind": "co_discussed", "source": "plato", "target": "aristotle", "count": 15, "pmi": 1.2, "evidence": ["p00"]},
        {"kind": "co_discussed", "source": "plato", "target": "aquinas", "count": 1, "pmi": 0.4, "evidence": ["p02"]},
        {"kind": "co_discussed", "source": "plato", "target": "nobody", "count": 9, "pmi": 0.4, "evidence": ["p03"]},
    ]
    return {"entities.json": list(entities.values()), "passages.json": passages,
            "episodes.json": [{"id": f"e{i}"} for i in range(3)], "edges.json": edges}


def settings(**atlas):
    return ViewsConfig.model_validate({"areas": AREAS, "history": PERIODS,
                                       "atlas": {"perplexity": 4, "neighbours": 4, "graph_neighbours": 3, "min_region": 2,
                                                 "max_regions": 6, "bridge_top": 5, "spacing_rounds": 5, **atlas}})


def test_genealogy_points_from_the_earlier_to_the_later_thinker():
    data = genealogy(Archive(archive_data()), GenealogyConfig())
    assert {(x["earlier"], x["later"], x["kind"]) for x in data["lines"]} == {
        ("aristotle", "aquinas", "builds_on"), ("aquinas", "ockham", "against"), ("plato", "ockham", "against")}
    assert next(x for x in data["lines"] if x["predicate"] == "rejected")["subject"] == "plato"
    assert all(x["evidence"] for x in data["lines"])


def test_centuries_keeps_dated_people_and_the_two_kinds_of_link_apart():
    data = centuries(Archive(archive_data()), CenturiesConfig(min_shared_passages=2))
    assert "nobody" not in {p["id"] for p in data["people"]} and data["undated"] == 1
    assert [(t["a"], t["b"]) for t in data["together"]] == [("plato", "aristotle")]
    assert {(s["a"], s["b"], s["predicate"]) for s in data["said"]} == {("aquinas", "aristotle", "influenced_by"),
                                                                         ("ockham", "aquinas", "criticized"),
                                                                         ("plato", "ockham", "rejected")}


def test_a_life_with_only_one_known_year_is_placed_by_that_year():
    """Wikidata can know a death year without a birth year, or neither."""
    data = archive_data()
    lives = {"plato": {"start": None, "end": -347}, "aristotle": {"start": -384, "end": None},
             "aquinas": {"start": None, "end": None}}
    for e in data["entities.json"]:
        if e["id"] in lives:
            e["life"] = {**e["life"], **lives[e["id"]]}
    archive = Archive(data)
    assert (archive.middle("plato"), archive.middle("aristotle"), archive.middle("aquinas")) == (-347, -384, None)
    people = centuries(archive, CenturiesConfig(min_shared_passages=2))
    assert "aquinas" not in {p["id"] for p in people["people"]} and people["undated"] == 2
    place_passages(archive, HistoryConfig.model_validate(PERIODS))


def test_concepts_are_placed_by_name_then_left_out_as_traditions_then_by_meaning():
    archive = Archive(archive_data())
    config = AreasConfig.model_validate(AREAS)
    concepts = [archive.entity[t] for t in ("soul", "thomism", "imagination", "fallacy")]
    vectors = encode([c["label"] for c in concepts])
    area, rule = classify(concepts, vectors, vectors, config, encode)
    assert rule["soul"] == "named" and area["soul"] == "mind"
    assert rule["thomism"] == "tradition" and "thomism" not in area
    assert rule["imagination"] in ("meaning", "unsure") and rule["fallacy"] in ("meaning", "unsure")
    # Without a pattern (another subject's settings) no concept is left out as a tradition.
    _, rule = classify(concepts, vectors, vectors, AreasConfig.model_validate({**AREAS, "tradition_pattern": None}), encode)
    assert "tradition" not in rule.values()
    assert singular("Souls") == "soul"


def test_passages_are_placed_by_the_lifetimes_of_the_people_they_name():
    placed, undated = place_passages(Archive(archive_data()), HistoryConfig.model_validate(PERIODS))
    assert placed["p00"]["weight"] == {0: 1.0}
    assert placed["p02"]["weight"] == {0: 0.5, 1: 0.5}
    assert "p03" not in placed and undated == 15


def test_sentence_at_finds_the_sentence_around_a_character():
    assert sentence_at("One. Two words here. Three.", 8) == "Two words here."


def test_views_are_reproducible_and_complete():
    data, config = archive_data(), settings()
    first, second = view_files(data, config, encode), view_files(data, config, encode)
    assert first == second and set(first) == set(FILES)
    views = {name: json.loads(content) for name, content in first.items()}
    atlas = views["atlas.json"]
    regions = {d["region"] for d in atlas["nodes"]}
    assert regions <= set(range(len(atlas["regions"]))) and len(atlas["regions"]) <= 6
    assert set(atlas["bridges"]) <= {d["id"] for d in atlas["nodes"]}
    profile = views["fingerprints.json"]["people"]["plato"]
    assert len(profile["areas"]) == 3 and all(a["evidence"] or not a["passages"] for a in profile["areas"])


def test_every_id_in_the_views_is_a_topic_or_passage_of_the_archive():
    data = archive_data()
    views = build_views(data, settings(), encode)
    topics = {e["id"] for e in data["entities.json"]}
    passages = {p["id"] for p in data["passages.json"]}
    for line in views["genealogy.json"]["lines"]:
        assert {line["earlier"], line["later"]} <= topics and set(line["evidence"]) <= passages
    for concept in views["concepts-in-time.json"]["concepts"].values():
        assert {t["passage"] for t in concept["typical"].values()} <= passages
    for d in views["atlas.json"]["nodes"]:
        assert d["id"] in topics and set(d["evidence"]) <= passages


def test_the_hop_settings_are_valid():
    root = Path(__file__).parents[1]
    corpus = json.loads((root / "config/hop.json").read_text())
    ViewsConfig.model_validate_json((root / corpus["steps"]["views"]).read_text())


def test_a_thinker_is_credited_only_with_the_concepts_named_near_them():
    from spoken_record.views.areas import fingerprints
    text = "Plato spoke of the soul. Then many other things were said here. Aristotle spoke of the syllogism."
    entities = {}
    for pid in ("p1", "p2"):
        for eid, kind in (("plato", "Person"), ("aristotle", "Person"), ("soul", "Concept"), ("syllogism", "Concept")):
            label = eid.capitalize() if kind == "Person" else eid
            e = entities.setdefault(eid, {"id": eid, "label": label, "type": kind, "aliases": [], "occurrences": [],
                                          "episode_ids": ["e0"], "mention_count": 0})
            e["occurrences"].append({"passage_id": pid, "start": text.index(label), "end": text.index(label) + len(label)})
            e["mention_count"] += 1
    pair = lambda a, b, gap: {"kind": "co_discussed", "source": a, "target": b, "count": 2, "pmi": 0,
                              "evidence": ["p1", "p2"], "gaps": [gap, gap]}
    edges = [pair("plato", "soul", 0), pair("aristotle", "syllogism", 0), pair("plato", "syllogism", 2),
             pair("aristotle", "soul", 2), pair("aristotle", "plato", 2)]
    data = {"entities.json": list(entities.values()), "episodes.json": [{"id": "e0"}], "edges.json": edges,
            "passages.json": [{"id": p, "episode_id": "e0", "index": i, "text": text} for i, p in enumerate(("p1", "p2"))]}
    config = AreasConfig.model_validate(AREAS)
    weight = lambda out, who: {a["key"]: a["weight"] for a in zip_areas(out, who)}
    zip_areas = lambda out, who: [{"key": k["key"], **a} for k, a in zip(out["areas"], out["people"][who]["areas"])]
    near, _ = fingerprints(Archive(data), config, encode)
    assert weight(near, "plato") == {"mind": 2, "logic": 0, "god": 0}
    assert weight(near, "aristotle") == {"mind": 0, "logic": 2, "god": 0}
    assert near["attribution"] == {"method": "near", "max_sentence_gap": 1, "contributions": 4,
                                   "from_passages_naming_several_people": 1.0, "passages_without_near_concept": 0}
    # The older rule gives each the whole passage, and so does data without sentence gaps.
    whole, _ = fingerprints(Archive(data), config.model_copy(update={"attribution": "passage"}), encode)
    assert weight(whole, "plato") == {"mind": 1, "logic": 1, "god": 0} and whole["attribution"]["method"] == "passage"
    for edge in edges:
        del edge["gaps"]
    fallback, _ = fingerprints(Archive(data), config, encode)
    assert fallback["attribution"]["method"] == "passage" and weight(fallback, "plato") == weight(whole, "plato")


def test_genealogy_flags_lines_the_lifetimes_contradict_and_keeps_them():
    data = archive_data()
    entities = {e["id"]: e for e in data["entities.json"]}
    rel = lambda source, predicate, target: {"kind": "relation", "source": source, "target": target, "predicate": predicate,
                                              "evidence": ["p01"], "label": predicate.replace("_", " ")}
    # Plato cannot have been influenced by Aquinas; Aquinas was not Plato's student; Aquinas criticized by a man
    # who died before he was born, said the wrong way round; Aristotle student of Plato fits.
    data["edges.json"] = [rel("plato", "influenced_by", "aquinas"), rel("aquinas", "student_of", "plato"),
                          rel("plato", "criticized", "aquinas"), rel("aristotle", "student_of", "plato"),
                          rel("aquinas", "influenced_by", "nobody")]
    assert "life" not in entities["nobody"]
    data["entities.json"] = list(entities.values())
    out = genealogy(Archive(data), GenealogyConfig())
    flags = {(x["subject"], x["predicate"]): (x["checked"], x["flags"]) for x in out["lines"]}
    assert flags == {("plato", "influenced_by"): (True, ["born_after_death"]), ("aquinas", "student_of"): (True, ["no_overlap"]),
                     ("plato", "criticized"): (True, ["born_after_death"]), ("aristotle", "student_of"): (True, []),
                     ("aquinas", "influenced_by"): (False, [])}
    assert len(out["lines"]) == 5, "flagged, never dropped"
    assert out["checks"] == {"lines": 5, "checked": 4, "flagged": 3, "born_after_death": 2, "order_reversed": 0, "no_overlap": 1}


def test_benjamini_hochberg_q_values_are_monotone_and_keep_missing_ones():
    from spoken_record.views.history import benjamini_hochberg
    assert benjamini_hochberg([0.01, 0.04, None, 0.03, 0.5]) == [0.04, 0.0533, None, 0.0533, 0.5]
    assert benjamini_hochberg([]) == []


def test_the_period_test_moves_whole_episodes_and_adjusts_for_many_tests():
    from spoken_record.views.history import blocks_of, concepts_in_time
    archive = Archive(archive_data())
    rows = [("p00", "s", None), ("p03", "s", None), ("p01", "s", None)]
    # p00 and p03 are both in episode e0, p01 in e1.
    assert blocks_of(rows, archive, "episode") == [[0, 1], [2]]
    assert blocks_of(rows, archive, "sentence") == [[0], [1], [2]]
    config = settings().history
    data, _ = concepts_in_time(archive, config, encode, {})
    tests = [t for c in data["concepts"].values() for t in c["tests"]]
    assert data["settings"]["permutation_unit"] == "episode" and data["settings"]["tests"] == len(tests)
    assert all(t["q"] >= t["p"] and {"blocks_a", "blocks_b", "control_q"} <= set(t) for t in tests)


def test_every_view_states_its_contract_and_what_it_left_out():
    data = archive_data()
    data["entities.json"][0]["review"] = {"reasons": ["names_do_not_fit"], "priority": 1, "exclude_from_views": True}
    data["entities.json"][1]["generic"] = True
    views = build_views(data, settings(), encode)
    for name, value in views.items():
        c = value["contract"]
        assert c["version"] == "view-contract/1" and {"describes", "unit", "evidence", "uncertainty", "does_not_show"} <= set(c)
        assert c["population"]["left_out"] == {"generic": 1, "identity_under_review": 1}
    left = data["entities.json"][0]["id"]
    assert left not in views["fingerprints.json"]["people"]
