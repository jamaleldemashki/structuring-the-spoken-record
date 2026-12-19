"""The Philosophers' Table (views/table.py) on a small made-up archive built to test each rule."""

from spoken_record.views.common import Archive
from spoken_record.views.table import eligible, stance_of, table
from spoken_record.views_models import TableConfig

LIFE = {"start": 1200, "end": 1270}


def archive(extra_edges=()):
    """Concept U (universals) and thinkers named with it; each thinker tests one rule."""
    entities, passages = {}, []

    def topic(eid, kind, life=LIFE, qid="Q1"):
        entities[eid] = {"id": eid, "label": eid, "type": kind, "qid": qid, "occurrences": [], "aliases": [],
                         "episode_ids": [], "mention_count": 0, **({"life": life} if life else {})}

    def passage(pid, episode, names):
        text, spans = "", []
        for name in names:
            spans.append((name, len(text)))
            text += f"{name} says something here. "
        passages.append({"id": pid, "episode_id": episode, "index": len(passages), "text": text})
        for name, start in spans:
            entities[name]["occurrences"].append({"passage_id": pid, "start": start, "end": start + len(name)})

    topic("U", "Concept", life=None, qid=None)
    topic("W", "Concept", life=None, qid=None)
    for t in ("supporter", "critic", "both", "viewer", "talker", "once", "stated_once", "unverified"):
        topic(t, "Person")
    topic("living", "Person", life={"start": 1950, "end": None, "living": True})
    topic("unlinked", "Person", qid=None)
    topic("undated", "Person", life=None)
    # How often each is named with U: talker most, then the others.
    passage("p1", "e1", ["U", "talker", "supporter", "living", "unlinked", "undated"])
    passage("p2", "e1", ["U", "talker", "supporter", "living", "unlinked", "undated"])
    passage("p3", "e2", ["U", "talker", "critic", "both", "viewer", "unverified"])
    passage("p4", "e2", ["talker", "U", "critic", "both", "viewer", "unverified"])
    passage("p5", "e3", ["U", "once", "W"])
    passage("p6", "e3", ["stated_once"])  # states a relation to U without naming it
    passage("p7", "e3", ["supporter", "critic"])
    rel = lambda s, p, o, ev, status="nli_supported": {"kind": "relation", "id": f"{s}-{p}-{o}", "source": s, "target": o,
                                                       "predicate": p, "label": p.replace("_", " "), "evidence": ev, "status": status}
    edges = [rel("supporter", "introduced", "U", ["p1"]), rel("supporter", "view_on", "U", ["p2"]),
             rel("critic", "rejected", "U", ["p3"]), rel("both", "introduced", "U", ["p3"]), rel("both", "rejected", "U", ["p4"]),
             rel("viewer", "view_on", "U", ["p4"]), rel("stated_once", "view_on", "U", ["p6"]),
             rel("unverified", "rejected", "U", ["p3"], status="unverified"),
             rel("supporter", "criticized", "critic", ["p7"]), *extra_edges]
    return {"entities.json": list(entities.values()), "passages.json": passages, "episodes.json": [], "edges.json": edges}


CONFIG = TableConfig(min_concept_passages=1, min_seated=1)


def seats(data=None, config=CONFIG):
    out = table(Archive(data or archive()), config)
    return out, {s["id"]: s for c in out["concepts"] if c["id"] == "U" for s in c["seats"] + c["guests"]}


def test_only_linked_dated_historical_people_take_seats():
    _, seated = seats()
    assert not {"living", "unlinked", "undated"} & set(seated)
    assert eligible({"type": "Person", "qid": "Q1", "life": LIFE}, CONFIG)
    assert not eligible({"type": "Concept", "qid": "Q1", "life": LIFE}, CONFIG)
    assert eligible({"type": "Person", "qid": None}, TableConfig(require_link=False, require_lifetime=False))


def test_stance_comes_only_from_stated_verified_relations_with_the_thinker_as_subject():
    _, seated = seats()
    assert {t: s["stance"] for t, s in seated.items()} == {
        "talker": "undetermined", "supporter": "introduced", "critic": "critical", "both": "critical",
        "viewer": "unspecified", "unverified": "undetermined", "stated_once": "unspecified"}
    # A relation with the concept as subject says nothing about the thinker's position.
    reverse = {"kind": "relation", "id": "r", "source": "U", "target": "talker", "predicate": "rejected", "label": "rejected",
               "evidence": ["p1"], "status": "nli_supported"}
    _, seated = seats(archive([reverse]))
    assert seated["talker"]["stance"] == "undetermined" and seated["talker"]["stated"][0]["subject"] == "U"


def test_stance_rules():
    # Putting an idea forward is not holding it, and a view without a direction is not neutral.
    assert stance_of({"introduced"}, CONFIG) == "introduced"
    assert stance_of({"introduced", "rejected"}, CONFIG) == "critical"
    assert stance_of({"rejected", "view_on"}, CONFIG) == "critical"
    assert stance_of({"view_on"}, CONFIG) == "unspecified"
    assert stance_of({"introduced", "view_on"}, CONFIG) == "introduced"
    # A predicate that does state support, where a schema has one, still gives supportive and mixed.
    endorsing = CONFIG.model_copy(update={"supportive": ["defended"]})
    assert stance_of({"defended"}, endorsing) == "supportive"
    assert stance_of({"defended", "rejected"}, endorsing) == "mixed"
    assert stance_of({"influenced_by"}, CONFIG) == "undetermined"
    assert stance_of(set(), CONFIG) == "undetermined"


def test_seats_are_ranked_by_distinct_passages_and_a_single_mention_needs_a_stated_relation():
    out, seated = seats()
    concept = next(c for c in out["concepts"] if c["id"] == "U")
    order = [s["id"] for s in concept["seats"]]
    assert order[0] == "talker" and seated["talker"]["passages"] == 4 and seated["talker"]["episodes"] == 2
    # Named once and no stated relation: not seated. Stated once without being named together: seated.
    assert "once" not in seated and seated["stated_once"]["passages"] == 1
    assert concept["candidates"] == len(order) == 7 and not concept["guests"]


def test_a_table_with_fewer_thinkers_leaves_seats_empty_and_extra_thinkers_become_guests():
    _, seated = seats(config=TableConfig(min_concept_passages=1, min_seated=1, seats=3))
    out = table(Archive(archive()), TableConfig(min_concept_passages=1, min_seated=1, seats=3))
    concept = next(c for c in out["concepts"] if c["id"] == "U")
    assert len(concept["seats"]) == 3 and len(concept["guests"]) == 4
    assert all(len(g["evidence"]) <= TableConfig().evidence_per_guest for g in concept["guests"])
    # W is named with one thinker once: below min_seated it is not offered at all.
    assert "W" not in {c["id"] for c in table(Archive(archive()), TableConfig(min_concept_passages=1, min_seated=2))["concepts"]}


def test_evidence_puts_stated_passages_first_and_never_repeats_them():
    _, seated = seats()
    s = seated["supporter"]
    assert [x["predicate"] for x in s["stated"]] == ["introduced", "view_on"]
    assert s["evidence"] == [] and s["passages"] == 2
    t = seated["talker"]["evidence"]
    # p1 to p3 name the two 23 characters apart, p4 28 apart: nearest first, ties in archive order.
    assert t == ["p1", "p2", "p3", "p4"]


def test_the_table_is_reproducible_and_refers_only_to_the_archive():
    data = archive()
    first, second = table(Archive(data), CONFIG), table(Archive(data), CONFIG)
    assert first == second and first["default"] == "U"
    topics, passages = {e["id"] for e in data["entities.json"]}, {p["id"] for p in data["passages.json"]}
    for c in first["concepts"]:
        for s in c["seats"] + c["guests"]:
            assert s["id"] in topics and set(s["evidence"]) <= passages
            assert all(set(x["evidence"]) <= passages for x in s["stated"])
