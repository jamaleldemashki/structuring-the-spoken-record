"""Tests for the identity review: which identities are marked, why, and in which order."""

from spoken_record.identity_review import IdentityReviewConfig, forms_of_one_name, review
from spoken_record.web_export import build_web_data
from spoken_record.web_models import WebExportConfig


def node(eid, label, aliases=(), link="nil", qid=None, mentions=10, episodes=("e1",), life=None, kind="Person", **extra):
    row = {"id": eid, "label": label, "aliases": list(aliases), "type": kind, "link_status": link, "qid": qid,
           "resolution_status": "provisional", "mention_count": mentions, "episode_ids": list(episodes), "generic": False,
           "mentions": [], "link_confidence": None, "resolution_method": "provisional_exact", "boilerplate_mentions": 0, **extra}
    if life:
        row["facts"] = {"life": {"start": life[0], "end": life[1]}, "image": None, "qid_source": "linked",
                        "is_human": True, "occupation_qids": []}
    return row


def relation(rid, source, predicate, target, subject_kind="mention", object_kind="mention"):
    piece = {"subject_kind": subject_kind, "object_kind": object_kind, "boilerplate": False}
    return {"id": rid, "source": source, "predicate": predicate, "target": target, "decision": "supported", "evidence": [piece]}


def test_forms_of_one_name_allow_spelling_variants_but_not_other_people():
    floor = 0.6
    assert forms_of_one_name("pselos", "michael pseilos", floor)
    assert forms_of_one_name("king frederick ii hohenstaufen", "king frederick ii of hohenstaufen", floor)
    assert forms_of_one_name("muhammad", "prophet muhammad", floor)
    assert not forms_of_one_name("prophet muhammad", "muhammad ibn al-lait", floor)
    assert not forms_of_one_name("hunayn ibn ishaq", "ishaq ibn hunayn", floor), "father and son"


def test_identities_are_marked_with_their_reasons_and_the_most_consequential_first():
    nodes = [
        node("ce-lait", "Muhammad ibn al-Lait", ["Muhammad", "Prophet Muhammad"], mentions=43, episodes=("e1", "e2")),
        node("ce-ibnrushd", "Averroes", ["Ibn Rushd"], link="linked", qid="Q1", mentions=400),
        node("ce-occam", "William of Occam", link="linked", qid="Q2", mentions=98),
        node("ce-ockham", "William of Ockham", link="linked", qid="Q2", mentions=117),
        node("ce-scotus", "Scotus", link="linked", qid="Q3", life=(800, 877), mentions=50),
        node("ce-aquinas", "Thomas Aquinas", link="linked", qid="Q4", life=(1225, 1274), mentions=700),
        node("ce-henry", "Henry of Ghent", link="linked", qid="Q5", life=(1217, 1293), mentions=100),
        node("ce-william", "William", link="ambiguous", mentions=30, episodes=("e1", "e2", "e3")),
        node("ce-hiawatha", "Hiawatha", link="linked", qid="Q6", role={"role": "example", "noun": "giraffe", "evidence": []}),
        node("ce-soul", "soul", ["souls", "anima"], kind="Concept"),
    ]
    relations = [relation("r1", "ce-scotus", "influenced_by", "ce-aquinas"), relation("r2", "ce-scotus", "influenced_by", "ce-henry"),
                 relation("r3", "ce-lait", "influenced_by", "ce-william")]
    candidates = [{"decision": "abstain", "retrieval_methods": ["same_episode_entity"],
                   "left_corpus_entity_id": "ce-lait", "right_corpus_entity_id": "ce-william"}]
    rows = review({"nodes": nodes, "relations": relations}, IdentityReviewConfig(), candidates)
    found = {r["corpus_entity_id"]: set(r["reasons"]) for r in rows}
    assert found == {"ce-lait": {"names_do_not_fit", "merge_undone"}, "ce-occam": {"shares_item"}, "ce-ockham": {"shares_item"},
                     "ce-scotus": {"lifetime_conflicts"}, "ce-william": {"ambiguous_often", "merge_undone"},
                     "ce-hiawatha": {"example_name"}}
    # A linked person's other names come with the item; a concept is not checked.
    assert "ce-ibnrushd" not in found and "ce-soul" not in found
    # Serious signs first, then by named relations and mentions; only some signs leave the views.
    assert [r["corpus_entity_id"] for r in rows][:3] == ["ce-scotus", "ce-lait", "ce-william"]
    assert [r["priority"] for r in rows] == list(range(1, len(rows) + 1))
    assert {r["corpus_entity_id"] for r in rows if r["exclude_from_views"]} == {"ce-lait", "ce-scotus"}


def test_the_app_data_marks_the_identities_to_review():
    graph = {"episodes": [], "passages": [], "relations": [], "co_occurrence": [], "related": [],
             "nodes": [node("ce-lait", "Muhammad ibn al-Lait", ["Prophet Muhammad"], mentions=4)]}
    graph["nodes"][0]["mentions"] = []
    import json
    entities = json.loads(build_web_data(graph, WebExportConfig())["entities.json"])
    assert entities[0]["review"]["reasons"] == ["names_do_not_fit"]
    summary = json.loads(build_web_data(graph, WebExportConfig())["summary.json"])
    assert summary["identities_to_review"] == 1 and summary["identities_left_out_of_views"] == 1


def test_a_lifetime_conflict_counts_only_for_an_end_the_evidence_names():
    # "He was influenced by Avicenna": the pronoun may be read wrongly, so the line says nothing
    # about whose mentions the entity behind "He" holds, while Avicenna is named.
    nodes = [node("ce-nairizi", "An-Nairizi", link="linked", qid="Q1", life=(865, 922)),
             node("ce-avicenna", "Avicenna", link="linked", qid="Q2", life=(980, 1037)),
             node("ce-anselm", "Anselm", link="linked", qid="Q3", life=(1033, 1109))]
    # Avicenna's other lines agree with his lifetime, so two wrong ones are not most of his.
    fitting = [relation(f"a{i}", "ce-anselm", "influenced_by", "ce-avicenna") for i in range(3)]
    by_pronoun = [relation("r1", "ce-nairizi", "influenced_by", "ce-avicenna", subject_kind="pronoun"),
                  relation("r2", "ce-nairizi", "student_of", "ce-avicenna", subject_kind="pronoun")]
    assert review({"nodes": nodes, "relations": fitting + by_pronoun}, IdentityReviewConfig()) == []
    named = [relation("r1", "ce-nairizi", "influenced_by", "ce-avicenna"), relation("r2", "ce-nairizi", "student_of", "ce-avicenna")]
    rows = review({"nodes": nodes, "relations": fitting + named}, IdentityReviewConfig())
    assert [r["corpus_entity_id"] for r in rows] == ["ce-nairizi"]
