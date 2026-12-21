"""What a sentence does with the relation it seems to state (discourse.py), and the bounded
claims it attributes (claims.py). Every sentence here is invented for the test.

They run the pinned spaCy parser and are skipped where it is not installed."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("en_core_web_sm")

from spoken_record.claims import concept_checks, episode_claims  # noqa: E402
from spoken_record.coreference_models import CoreferenceLink  # noqa: E402
from spoken_record.discourse import episode_readings, load_parser, parse_sentences  # noqa: E402
from spoken_record.discourse_models import DiscourseConfig  # noqa: E402
from spoken_record.extraction_models import ExtractedMention  # noqa: E402
from spoken_record.relation_models import RelationCandidate  # noqa: E402
from spoken_record.resolution_models import MentionAssignment  # noqa: E402
from spoken_record.sentences import Sentence  # noqa: E402
from spoken_record.verification_models import NLIScores, VerificationConfig, VerificationEvidence  # noqa: E402

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
CONFIG = DiscourseConfig.model_validate_json((CONFIG_DIR / "discourse.en-v1.json").read_bytes())
VERIFICATION = VerificationConfig.model_validate_json((CONFIG_DIR / "verification.nli-large-v2.json").read_bytes())
RUN = "test"
P, C, W, S = "Person", "Concept", "Work", "School"


@pytest.fixture(scope="module")
def nlp():
    return load_parser(CONFIG)


class Verifier:
    """Entails the hypotheses it is given and the comparison hypothesis when ``compared`` is high."""

    def __init__(self, entailed=(), compared=0.9):
        self.entailed, self.compared = set(entailed), compared

    def token_count(self, premise, hypothesis):
        return len(premise.split()) + len(hypothesis.split())

    def predict(self, premise, hypothesis):
        e = self.compared if "compared with" in hypothesis else .95 if hypothesis in self.entailed else .05
        return NLIScores(entailment=e, contradiction=.01, neutral=round(.99 - e, 4))


def episode(nlp, text, names, pronouns=()):
    """One episode of one passage: its sentences end at a full stop, every listed name is a
    mention of its own entity, and each listed pronoun is linked to the name it stands for."""
    sentences = []
    for i, m in enumerate(re.finditer(r"[^.!?]+[.!?]", text)):
        start = m.start() + (len(m.group()) - len(m.group().lstrip()))
        sentences.append(Sentence(created_by_run_id=RUN, sentence_id=f"s{i}", episode_id="ep", transcript_version_id="tv",
                                  index=i, char_start=start, char_end=m.end(), passage_id="p0", timing_precision="unavailable",
                                  speakers=[], mention_ids=[], segmentation_fingerprint="f"))
    mentions = []
    for surface, kind in names:
        for m in re.finditer(re.escape(surface), text):
            mentions.append(ExtractedMention(created_by_run_id=RUN, mention_id=f"m{len(mentions)}", episode_id="ep",
                transcript_version_id="tv", char_start=m.start(), char_end=m.end(), text=surface, type=kind,
                score=0.9, source_window_ids=["w"], passage_ids=["p0"], extraction_fingerprint="f"))
    mentions.sort(key=lambda m: m.char_start)
    assignments = [MentionAssignment(created_by_run_id=RUN, mention_id=m.mention_id, episode_entity_id="ee_" + m.text,
                                     corpus_entity_id="ee_" + m.text) for m in mentions]
    links = []
    for word, name in pronouns:
        anchor = next(m for m in mentions if m.text == name)
        for m in re.finditer(rf"\b{word}\b", text):
            links.append(CoreferenceLink(created_by_run_id=RUN, reference_id=f"r{len(links)}", episode_id="ep",
                transcript_version_id="tv", cluster_id="c0", char_start=m.start(), char_end=m.end(), text=word,
                reference_kind="third_person_pronoun", passage_ids=["p0"], anchor_mention_ids=[anchor.mention_id],
                episode_entity_ids=["ee_" + name], corpus_entity_id="ee_" + name, decision="linked", reason="single_corpus_entity"))
    return SimpleNamespace(text=text, sentences=sentences, mentions=mentions, assignments=assignments, links=links,
                           parsed=parse_sentences(nlp, text, sentences))


def candidate(ep, head, tail, predicate="influenced_by"):
    """An accepted candidate between the first mentions of the two names, which NLI supported."""
    h = next(m for m in ep.mentions if m.text == head)
    t = next(m for m in ep.mentions if m.text == tail)
    s = next(s for s in ep.sentences if s.char_start <= h.char_start < s.char_end)
    cid = f"c_{head}_{tail}"
    row = RelationCandidate(created_by_run_id=RUN, candidate_id=cid, episode_id="ep", passage_id="p0",
        context_char_start=s.char_start, context_char_end=s.char_end, head_mention_id=h.mention_id,
        tail_mention_id=t.mention_id, head_corpus_entity_id="ee_" + head, tail_corpus_entity_id="ee_" + tail,
        head_text=head, tail_text=tail, head_char_start=h.char_start, head_char_end=h.char_end,
        tail_char_start=t.char_start, tail_char_end=t.char_end, prompt_label="x", canonical_predicate=predicate,
        score=0.9, decision="accepted", reason="test")
    premise = ep.text[s.char_start:s.char_end]
    evidence = VerificationEvidence(created_by_run_id=RUN, candidate_id=cid, passage_id="p0", context_id="x",
        subject_text=head, object_text=tail, premise=premise, premise_sha256="0" * 64, hypothesis="h",
        reverse_hypothesis="r", decision="supported", reason="test")
    return row, evidence


def read(nlp, text, names, head, tail, predicate="influenced_by", compared=0.9, pronouns=()):
    ep = episode(nlp, text, names, pronouns)
    row, evidence = candidate(ep, head, tail, predicate)
    return episode_readings(RUN, [row], [evidence], ep.sentences, ep.parsed, ep.mentions, ep.links, [], CONFIG,
                            lambda: Verifier(compared=compared), 512)[0]


def claims_of(nlp, text, names, pronouns=(), entailed=()):
    ep = episode(nlp, text, names, pronouns)
    found, ends = episode_claims(RUN, ep.parsed, ep.mentions, ep.links, ep.assignments, CONFIG)
    checks = concept_checks(RUN, found, ep.parsed, ends, ep.sentences, ep.text, CONFIG, VERIFICATION,
                            lambda: Verifier(entailed))
    return found, checks


@pytest.mark.parametrize("text, names, head, tail, function", [
    ("Mulla Sadra studied with Mir Damad in Isfahan.", [("Mulla Sadra", P), ("Mir Damad", P)],
     "Mulla Sadra", "Mir Damad", "historical_assertion"),
    ("Origen wrote the way Coltrane played the saxophone.", [("Origen", P), ("Coltrane", P)],
     "Origen", "Coltrane", "analogy"),
    ("Just as Cicero admired Plato, Petrarch admired Cicero.", [("Cicero", P), ("Plato", P), ("Petrarch", P)],
     "Petrarch", "Cicero", "analogy"),
    ("Like the Stoics, Cicero wrote about duty.", [("Stoics", S), ("Cicero", P), ("duty", C)],
     "Cicero", "Stoics", "rhetorical_comparison"),
    ("Imagine that Seneca lends money to Cato.", [("Seneca", P), ("Cato", P)], "Seneca", "Cato", "hypothetical_example"),
    ("The lecture covers Anselm, Abelard and Bernard.", [("Anselm", P), ("Abelard", P), ("Bernard", P)],
     "Anselm", "Bernard", "enumeration"),
    ("Anselm never studied with Lanfranc.", [("Anselm", P), ("Lanfranc", P)], "Anselm", "Lanfranc", "negation"),
    ("Anselm was not just a student of Lanfranc.", [("Anselm", P), ("Lanfranc", P)],
     "Anselm", "Lanfranc", "historical_assertion"),
    ("One might object that Kant ignores Hume.", [("Kant", P), ("Hume", P)], "Kant", "Hume", "objection"),
    ("Al-Ghazali said that Avicenna was wrong.", [("Al-Ghazali", P), ("Avicenna", P)],
     "Al-Ghazali", "Avicenna", "philosophical_attribution"),
    ("Al-Ghazali disagreed with Avicenna about the eternity of the world.", [("Al-Ghazali", P), ("Avicenna", P)],
     "Al-Ghazali", "Avicenna", "reported_disagreement"),
])
def test_the_sentence_says_what_it_does_with_the_two_names(nlp, text, names, head, tail, function):
    assert read(nlp, text, names, head, tail).function == function


def test_a_comparison_the_second_hypothesis_does_not_confirm_keeps_the_plain_reading(nlp):
    """Two hypotheses compete; neither the cue nor the first hypothesis alone decides."""
    text, names = "Origen wrote the way Coltrane played the saxophone.", [("Origen", P), ("Coltrane", P)]
    confirmed = read(nlp, text, names, "Origen", "Coltrane")
    assert confirmed.competing.confirmed and confirmed.competing.hypothesis == "Origen is compared with Coltrane."
    plain = read(nlp, text, names, "Origen", "Coltrane", compared=.1)
    assert plain.function == "historical_assertion" and not plain.competing.confirmed
    assert [c.kind for c in plain.cues] == ["analogy"]


def test_a_title_of_the_other_end_is_one_referent_and_a_name_given_is_not(nlp):
    titled = read(nlp, "Ibn Bajja was honoured with the title the Third Teacher.",
                  [("Ibn Bajja", P), ("Third Teacher", W)], "Third Teacher", "Ibn Bajja")
    assert titled.designation == ["head"]
    named = read(nlp, "Mulla Sadra's teacher was a man by the name of Mir Damad.",
                 [("Mulla Sadra", P), ("Mir Damad", P)], "Mulla Sadra", "Mir Damad", "student_of")
    assert named.designation == [] and named.function == "historical_assertion"
    # Whoever gives a name is not its holder; the one named is.
    namer = read(nlp, "This is the virtue that Aristotle called epieikeia.", [("Aristotle", P), ("epieikeia", C)],
                 "Aristotle", "epieikeia", "view_on")
    assert namer.designation == [] and namer.function == "historical_assertion"
    assert [c.kind for c in namer.cues] == ["designation"], "the name is still marked as a name"


def test_an_idea_someone_else_owns_is_marked(nlp):
    r = read(nlp, "Like Proclus' world soul, this principle is recognized in Plato's cosmology.",
             [("Proclus", P), ("world soul", C), ("Plato", P)], "Plato", "world soul", "view_on")
    assert ("possessor", "Proclus", "tail") in [(c.kind, c.text, c.endpoint) for c in r.cues]


def test_a_view_on_someone_elses_idea_is_still_a_view(nlp):
    # The subject argues about the idea: a view on it is stated, whose idea it is.
    r = read(nlp, "Gaunilo argued that Anselm's proof did not work.",
             [("Gaunilo", P), ("Anselm", P), ("proof", C)], "Gaunilo", "proof", "view_on")
    assert "possessor" not in [c.kind for c in r.cues]


def test_the_owner_of_a_position_holds_what_it_says_of_another_idea(nlp):
    r = read(nlp, "Al-Abhari accepted Tusi's position, which equated existence with God's essence.",
             [("Al-Abhari", P), ("Tusi", P), ("God", P), ("essence", C)], "Tusi", "essence", "view_on")
    assert "possessor" not in [c.kind for c in r.cues]


def test_an_objection_to_an_idea_presupposes_whose_it_is(nlp):
    names = [("Avicenna", P), ("distinction", C), ("Kant", P), ("Hume", P)]
    assert read(nlp, "These are powerful objections to Avicenna's distinction.", names,
                "Avicenna", "distinction", "view_on").function == "historical_assertion"
    assert read(nlp, "One might object that Kant ignores Hume.", names, "Kant", "Hume").function == "objection"


def test_two_subjects_of_one_verb_of_holding_a_view_share_it(nlp):
    names = [("Plato", P), ("Blund", P), ("soul", C), ("Stoics", S), ("Cicero", P), ("duty", C)]
    assert read(nlp, "Like Plato, Blund argues that the soul is alive.", names, "Blund", "Plato", "agreed_with").shared_view
    assert read(nlp, "Plato and Blund hold that the soul is alive.", names, "Blund", "Plato", "agreed_with").shared_view
    assert not read(nlp, "Like the Stoics, Cicero wrote about duty.", names, "Cicero", "Stoics", "agreed_with").shared_view
    assert not read(nlp, "Plato and Blund disagree that the soul is alive.", names, "Blund", "Plato", "agreed_with").shared_view
    assert not read(nlp, "Unlike Plato, Blund argues that the soul is alive.", names, "Blund", "Plato", "agreed_with").shared_view


@pytest.mark.parametrize("text, names, head, tail, function", [
    # "Like X, Y does Z" also says it of X: X and Z are related as stated, X and Y only compared.
    ("Like the Stoics, Cicero wrote about duty.", [("Stoics", S), ("Cicero", P), ("duty", C)],
     "Stoics", "duty", "historical_assertion"),
    ("Like the Stoics, Cicero wrote about duty.", [("Stoics", S), ("Cicero", P), ("duty", C)],
     "Cicero", "Stoics", "rhetorical_comparison"),
    # A clause joined with "and" is not said of X.
    ("Like the Stoics, Cicero wrote about duty, and argued that Caesar was wrong.",
     [("Stoics", S), ("Cicero", P), ("duty", C), ("Caesar", P)], "Stoics", "Caesar", "rhetorical_comparison"),
    # An example of the people a clause is about ("authors like X") keeps what the sentence says of them.
    # The parser attaches "like" to the verb here; the Stoics are outside the clause it compares.
    ("The Stoics had an impact on how ideas were used and understood by authors in Rome, like Cicero and Seneca.",
     [("Stoics", S), ("Cicero", P), ("Seneca", P)], "Cicero", "Stoics", "historical_assertion"),
    # "Unlike X" says the opposite of X: set apart from everything in the clause.
    ("Unlike the Stoics, Cicero wrote about duty.", [("Stoics", S), ("Cicero", P), ("duty", C)],
     "Stoics", "duty", "rhetorical_comparison"),
])
def test_a_comparison_of_likeness_says_the_same_of_both(nlp, text, names, head, tail, function):
    assert read(nlp, text, names, head, tail).function == function


@pytest.mark.parametrize("text, names, head, tail, function", [
    ("Though he criticizes the Stoics, Seneca does not go as far as Cato.", [("Stoics", S), ("Seneca", P), ("Cato", P)],
     "Seneca", "Stoics", "historical_assertion"),
    ("Ockham, who never read Aristotle, wrote about logic.", [("Ockham", P), ("Aristotle", P)],
     "Ockham", "Aristotle", "negation"),
])
def test_a_negation_counts_in_the_clause_that_says_the_relation(nlp, text, names, head, tail, function):
    assert read(nlp, text, names, head, tail).function == function


def test_a_disagreement_is_between_its_two_sides(nlp):
    names = [("Scotus", P), ("Aquinas", P), ("Godinus", P)]
    text = "Scotus debated with a follower of Aquinas named Godinus."
    assert read(nlp, text, names, "Godinus", "Aquinas", "influenced_by").function == "historical_assertion"
    assert read(nlp, text, names, "Scotus", "Godinus", "criticized").function == "reported_disagreement"


def test_one_referent_needs_a_mention_that_is_each_end_not_a_phrase_holding_both(nlp):
    text = "Damian's letter on divine omnipotence was famous."
    ep = episode(nlp, text, [("Damian", P), ("divine omnipotence", C)])
    row, evidence = candidate(ep, "Damian", "divine omnipotence", "view_on")
    phrase = [text.index("Damian"), text.index(" was")]
    readings = episode_readings(RUN, [row], [evidence], ep.sentences, ep.parsed, ep.mentions, ep.links,
                                [[phrase, [0, 0]]], CONFIG, lambda: Verifier(), 512)
    assert readings[0].same_cluster is False
    joined = episode_readings(RUN, [row], [evidence], ep.sentences, ep.parsed, ep.mentions, ep.links,
                              [[[row.head_char_start, row.head_char_end], [row.tail_char_start, row.tail_char_end]]],
                              CONFIG, lambda: Verifier(), 512)
    assert joined[0].same_cluster is True


def test_attributed_causation_keeps_the_proposition_and_its_source(nlp):
    found, checks = claims_of(nlp, "The Stoics think that emotions are caused by judgments.",
                              [("Stoics", S), ("emotions", C), ("judgments", C)],
                              entailed=["According to Stoics, emotions can be caused by judgments."])
    (claim,) = found
    assert (claim.family, claim.form, claim.source.text, claim.stance) == ("attributed_causation", "caused_by", "Stoics", "holds")
    assert {k: v.text for k, v in claim.slots.items()} == {"cause": "judgments", "effect": "emotions"}
    assert claim.proposition.text == "emotions are caused by judgments"
    (check,) = checks
    assert (check.predicate, check.decision) == ("causes", "supported")


def test_a_denied_condition_is_not_held_and_an_amount_is_no_condition(nlp):
    found, _ = claims_of(nlp, "Ockham denies that virtue requires the body.",
                         [("Ockham", P), ("virtue", C), ("body", C)])
    (claim,) = [c for c in found if c.family == "necessary_condition"]
    assert (claim.form, claim.stance) == ("requires", "does_not_hold")
    enough, _ = claims_of(nlp, "Ockham says that virtue requires no more than right reason.",
                          [("Ockham", P), ("virtue", C), ("right reason", C)])
    assert [c for c in enough if c.family == "necessary_condition"] == []


def test_a_necessary_condition_is_never_read_as_sufficient(nlp):
    found, _ = claims_of(nlp, "Ockham says that no action can be virtuous unless it is guided by right reason.",
                         [("Ockham", P), ("action", C), ("right reason", C)])
    (claim,) = found
    assert (claim.family, claim.form) == ("necessary_condition", "no_unless")
    assert {k: v.text for k, v in claim.slots.items()} == {
        "condition": "it is guided by right reason", "conditioned": "no action can be virtuous"}
    enough, _ = claims_of(nlp, "Right reason is enough for virtue, Ockham says.",
                          [("Ockham", P), ("right reason", C), ("virtue", C)])
    assert enough == []
    assert not any("sufficien" in name for name in CONFIG.claims.templates)


def test_a_pronoun_source_brings_the_sentence_of_its_name_into_the_premise(nlp):
    text = "Abelard was famous. He says that no sin is possible without consent."
    found, checks = claims_of(nlp, text, [("Abelard", P), ("sin", C), ("consent", C)], pronouns=[("He", "Abelard")],
                              entailed=["According to Abelard, consent is necessary for sin."])
    (claim,) = found
    assert (claim.source.kind, claim.source.named_text, claim.form) == ("coreference_reference", "Abelard", "without")
    (check,) = checks
    assert (check.premise_start, check.decision) == (0, "supported")


def test_agreement_is_about_a_proposition_never_in_general(nlp):
    found, _ = claims_of(nlp, "Cicero agrees with the Stoics that some emotions are bad.",
                         [("Cicero", P), ("Stoics", S), ("emotions", C)])
    (claim,) = found
    assert (claim.family, claim.stance, claim.other.text) == ("proposition_stance", "agrees", "Stoics")
    assert claim.proposition.text == "some emotions are bad" and [q.text for q in claim.qualifications] == ["some"]
    assert claims_of(nlp, "Like the Stoics, Cicero wrote about duty.", [("Stoics", S), ("Cicero", P), ("duty", C)])[0] == []


def test_the_same_sentences_give_the_same_records(nlp):
    text, names = "The Stoics think that emotions are caused by judgments.", [("Stoics", S), ("emotions", C), ("judgments", C)]
    assert claims_of(nlp, text, names) == claims_of(nlp, text, names)
