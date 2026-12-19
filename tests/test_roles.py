"""Names used as an example of something else (roles.py), as "Hiawatha" the giraffe in HoP."""

import numpy as np

from spoken_record.roles import ExampleConfig, example_roles

SENTENCES = {
    "hiawatha": ["I grasp the universal giraffe rather than a given individual giraffe such as Hiawatha.",
                 "Does it allude to one specific giraffe I have in mind, like Hiawatha?",
                 "A created thing like Hiawatha the giraffe has an essence that needs existence.",
                 "Take a giraffe like Hiawatha, who is distinct from her cousin."],
    "avicenna": ["Later a philosopher like Avicenna answered him.",
                 "A thinker such as Avicenna would say the soul is immaterial.",
                 "Avicenna is a philosopher of the first rank.",
                 "Avicenna wrote on the soul."],
    "socrates": ["Socrates is an animal, so the syllogism holds.",
                 "A pagan such as Socrates could not know this.",
                 "Socrates is a man who sits.",
                 "Socrates is a competitor of the sophists."],
}

# A stand-in for the passage model: one axis for "a person", one for "an animal or thing".
AXIS = {"person": 0, "other": 1}
LEANS = {"a giraffe": "other", "a philosopher": "person", "a thinker": "person", "a person": "person",
         "a human being": "person", "someone": "person", "an animal": "other", "an object": "other",
         "a thing": "other", "a pagan": "person", "a man": "person", "a competitor": "person"}


def encode(texts):
    out = []
    for text in texts:
        v = np.zeros(2)
        v[AXIS[LEANS.get(text, "other")]] = 1.0
        out.append({"vector": v.tolist()})
    return out


def archive(name, episodes=2):
    passages, mentions = {}, []
    label = {"hiawatha": "Hiawatha", "avicenna": "Avicenna", "socrates": "Socrates"}[name]
    for i, sentence in enumerate(SENTENCES[name]):
        pid = f"p-{name}-{i}"
        passages[pid] = {"text": sentence, "episode_id": f"ep-{i % episodes}"}
        start = sentence.index(label)
        mentions.append({"passage_id": pid, "start": start, "end": start + len(label)})
    return [{"id": f"ce-{name}", "type": "Person", "mentions": mentions}], passages


def test_a_name_repeatedly_called_by_a_word_that_is_not_for_a_person_is_marked_as_an_example():
    nodes, passages = archive("hiawatha")
    [role] = example_roles(nodes, passages, ExampleConfig(), encode)
    assert role["corpus_entity_id"] == "ce-hiawatha" and role["role"] == "example" and role["noun"] == "giraffe"
    assert role["sentences"] >= 3 and role["episodes"] == 2 and role["person_lean"] < 0
    assert role["evidence"] == sorted(role["evidence"])


def test_a_person_called_by_words_for_a_person_is_not_marked():
    nodes, passages = archive("avicenna")
    assert example_roles(nodes, passages, ExampleConfig(min_sentences=2), encode) == []


def test_scattered_nouns_are_how_a_person_is_talked_about_and_are_not_marked():
    nodes, passages = archive("socrates")
    # "animal" names Socrates once in an example syllogism; no noun recurs enough.
    assert example_roles(nodes, passages, ExampleConfig(), encode) == []


def test_an_example_heard_in_one_episode_only_is_not_marked():
    nodes, passages = archive("hiawatha", episodes=1)
    assert example_roles(nodes, passages, ExampleConfig(), encode) == []


def test_an_example_gets_no_named_relations_and_no_link_in_the_app():
    from spoken_record.web_export import entity_row, relation_edges
    from spoken_record.web_models import WebExportConfig
    import json
    config = WebExportConfig.model_validate_json(open("config/web.hop-v3.json", "rb").read())
    node = {"id": "ce-h", "label": "Hiawatha", "type": "Person", "aliases": [], "qid": "Q44853", "link_status": "linked",
            "resolution_status": "provisional", "mentions": [{"passage_id": "p", "start": 0, "end": 8}],
            "role": {"role": "example", "noun": "giraffe", "evidence": ["p"]},
            "facts": {"life": {"start": 1500, "end": 1560}, "image": "Hiawatha.jpg"}}
    row = entity_row(node, {"p": "ep"})
    assert row["qid"] is None and row["link_status"] == "withheld" and "life" not in row and "image" not in row
    assert row["role"] == {"kind": "example", "noun": "giraffe", "evidence": ["p"]}
    relation = {"id": "ra", "source": "ce-b", "target": "ce-h", "predicate": "criticized", "decision": "supported",
                "evidence": [{"nli": "supported", "boilerplate": False, "score": .5, "passage_id": "p", "episode_id": "e",
                              "subject_kind": "mention", "object_kind": "mention"}]}
    assert relation_edges([relation], config, None, {"ce-h"}) == []
    assert len(relation_edges([relation], config, None, set())) == 1
    json.dumps(row)
