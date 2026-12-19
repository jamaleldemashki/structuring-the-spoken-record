"""Tests for spellings of names taken from the episode titles."""

from spoken_record.extraction_models import ExtractedMention
from spoken_record.resolution_models import AliasRule
from spoken_record.title_spelling import close, edit_distance, title_alias_rules, words

TITLES = ["238. Binding Arbitration: Robert Kilwardby",
          "230. A Light That Never Goes Out: Robert Grosseteste",
          "243. The Ox Heard Round the World: Thomas Aquinas",
          "88 - Simplicity Itself: Plotinus on the One",
          "240. Animal, Vegetable, Mineral: Albert the Great’s Natural Philosophy"]


def mention(number, text, kind="Person"):
    return ExtractedMention(created_by_run_id="test", mention_id=f"m{number:03d}", episode_id="e1",
        transcript_version_id="tv1", passage_ids=[f"p{number}"], char_start=number, char_end=number + len(text),
        text=text, type=kind, score=0.9, source_window_ids=["w1"], extraction_fingerprint="f")


def rules_for(texts, kind="Person", reviewed=()):
    return title_alias_rules("hop", TITLES, [mention(i, t, kind) for i, t in enumerate(texts)], list(reviewed))


def test_distance_and_closeness():
    assert edit_distance("kilwordby", "kilwardby") == 1
    assert edit_distance("grossetest", "grosseteste") == 1
    assert close("kilwordby", "kilwardby") and close("grossetest", "grosseteste")
    assert not close("kilmerby", "kilwardby")  # three edits in nine letters
    assert not close("bacon", "bacon")  # the same word is no correction
    assert not close("abel", "abet")  # too short to tell an error from another word
    assert words("Albert the Great’s") == ["Albert", "the", "Great"]


def test_a_longer_name_takes_the_title_spelling_and_supports_its_single_word():
    rules = rules_for(["Robert Kilwordby", "Kilwordby", "Robert Grossetest"])
    by_label = {r.canonical_label: r for r in rules}
    assert by_label["Robert Kilwardby"].aliases == ["Robert Kilwordby"]
    assert by_label["Kilwardby"].aliases == ["Kilwordby"]
    assert by_label["Robert Grosseteste"].aliases == ["Robert Grossetest"]
    assert all(r.scope == "corpus" and r.decision == "merge" and r.reviewer == "automatic" for r in rules)
    assert '"238. Binding Arbitration: Robert Kilwardby"' in by_label["Robert Kilwardby"].note


def test_single_words_without_a_longer_name_are_left_alone():
    """Ordinary title words and other people's names are near spellings too."""
    assert rules_for(["Beard", "Simplicius", "Kilwordby"]) == []


def test_exact_spellings_other_types_and_reviewed_names_are_left_alone():
    assert rules_for(["Robert Kilwardby", "Thomas Aquinas"]) == []
    assert rules_for(["Robert Kilwordby"], kind="Concept") == []
    reviewed = AliasRule(alias_id="a1", corpus_id="hop", type="Person", identity_id="hop-person-kilwardby",
                         canonical_label="Robert Kilwardby", aliases=["Kilwardby"], decision="merge", scope="corpus",
                         evidence_passage_ids=["p1"], reviewer="me", reviewed_at="2026-12-03", note="")
    rules = rules_for(["Robert Kilwordby"], reviewed=[reviewed])
    assert [(r.identity_id, r.canonical_label) for r in rules] == [("hop-person-kilwardby", "Robert Kilwardby")]
    covered = reviewed.model_copy(update={"aliases": ["Robert Kilwordby"]})
    assert rules_for(["Robert Kilwordby"], reviewed=[covered]) == []


def test_two_fitting_title_spellings_correct_nothing():
    titles = TITLES + ["999. Robert Kilwordbi"]
    assert title_alias_rules("hop", titles, [mention(1, "Robert Kilwordby")], []) == []


def test_heard_spellings_that_differ_only_in_case_give_one_alias():
    """Rules compare identity keys, so a key is listed once and the rule stays valid."""
    [rule] = rules_for(["Robert Kilwordby", "robert kilwordby", "Robert  Kilwordby"])
    [alias] = rule.aliases
    assert " ".join(alias.casefold().split()) == "robert kilwordby"
