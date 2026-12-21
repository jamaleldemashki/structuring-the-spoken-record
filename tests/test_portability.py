"""Transcripts of other podcasts: languages, sentences, speakers, transcript profiles and formats."""

import json
from types import SimpleNamespace

import pytest

from spoken_record.adapters.base import sha256, stable_id
from spoken_record.adapters.timed_text import CueAdapter, parse_podcast_json, parse_srt, parse_webvtt
from spoken_record.adapters.whisper_json import FileMetadata, WhisperJsonAdapter
from spoken_record.extraction_models import ExtractedMention
from spoken_record.filters import GenericConfig, case_attested, generic_entities
from spoken_record.languages import language_status, processing_language
from spoken_record.passage_models import SegmentationConfig
from spoken_record.passages import build_passages, passage_fingerprint, sentence_boundaries
from spoken_record.sentences import (build_sentences, capitalisation, corpus_profile, passage_bounds,
                                     transcript_profile)

CONFIG = SegmentationConfig(passage_min_words=5, passage_target_words=8, passage_max_words=12)


@pytest.mark.parametrize("value, code, status", [
    ("en", "en", "as_given"), ("en-US", "en", "normalised"), ("en-GB", "en", "normalised"),
    ("EN", "en", "normalised"), ("en_GB", "en", "normalised"), (" en-us ", "en", "normalised"),
    ("zh-Hant-TW", "zh", "normalised"), ("de", "de", "as_given"), ("eng", "eng", "as_given"),
    ("English", "und", "not_a_tag"), ("x-private", "und", "not_a_tag"), ("", "und", "undetermined"),
    (None, "und", "undetermined"), ("und", "und", "undetermined")])
def test_language_tags_are_read_without_guessing(value, code, status):
    assert (processing_language(value), language_status(value)) == (code, status)


def test_regional_english_gives_the_passages_of_english():
    text = "Plato wrote dialogues. Aristotle wrote treatises. Both taught in Athens. " * 4
    assert sentence_boundaries(text, "en-GB") == sentence_boundaries(text, "en") != []
    assert {passage_fingerprint(CONFIG, v) for v in ("en", "en-US", "en-GB", "EN", "en_GB")} == \
        {passage_fingerprint(CONFIG, "en")}
    assert passage_fingerprint(CONFIG, "de") != passage_fingerprint(CONFIG, "en")
    assert sentence_boundaries(text, "English") == []          # not a tag: not split, and reported


def whisper(parts, speakers=None, language="en"):
    """A Whisper JSON transcript; ``speakers`` gives each segment a "speaker" as WhisperX does."""
    segments = [{"id": i, "text": t, "start": i * 2.0, "end": i * 2.0 + 2.0,
                 **({"speaker": speakers[i]} if speakers and speakers[i] else {})} for i, t in enumerate(parts)]
    return json.dumps({"text": "".join(parts), "language": language, "segments": segments}).encode()


def bundle_of(data, profile=None):
    return WhisperJsonAdapter(FileMetadata([]), profile).ingest(
        data, corpus_id="other", source_key="ep.json", source_path="t/ep.json", run_id="r")


def mention(bundle, text, start):
    return ExtractedMention(created_by_run_id="r", mention_id=f"m-{start}", episode_id=bundle.episode.episode_id,
                            transcript_version_id=bundle.transcript.transcript_version_id, char_start=start,
                            char_end=start + len(text), text=text, type="Person", score=0.9,
                            source_window_ids=["w"], passage_ids=["p"], extraction_fingerprint="f")


def test_sentences_carry_passage_times_speakers_turns_and_mentions():
    parts = [" Plato wrote dialogues about justice.", " Socrates asks the questions in them.",
             " I think so too. Aristotle disagreed", " later on in his own work."]
    bundle = bundle_of(whisper(parts, ["HOST", "HOST", "GUEST", "GUEST"]),
                       {"speaker_roles": {"HOST": "host"}})
    assert [s.speaker_role for s in bundle.segments] == ["host", "host", None, None]
    passages = build_passages(bundle, CONFIG, "r")
    text = bundle.transcript.text
    mentions = [mention(bundle, "Plato", text.index("Plato")), mention(bundle, "Aristotle", text.index("Aristotle"))]
    sentences = build_sentences(bundle, passages, mentions, "r")
    bounds = sentence_boundaries(text, "en")
    assert [(s.char_start, s.char_end) for s in sentences] == list(zip(bounds, bounds[1:]))
    first, second, third, fourth = sentences
    assert (first.speakers, first.turn, first.start_s, first.end_s) == (["HOST"], 0, 0.0, 2.0)
    assert (third.speakers, third.turn) == (["GUEST"], 1)
    assert (fourth.speakers, fourth.start_s, fourth.end_s) == (["GUEST"], 4.0, 8.0)   # spans two segments
    assert first.mention_ids == ["m-1"] and fourth.mention_ids == [mentions[1].mention_id]
    assert all(any(p.passage_id == s.passage_id and p.char_start <= s.char_start and s.char_end <= p.char_end
                   for p in passages) for s in sentences)
    # The boundaries the graph and the roles take from the sentences are those of each passage.
    assert passage_bounds(sentences, passages) == {p.passage_id: sentence_boundaries(p.text, "en") for p in passages}
    # A speaker label is kept as written and never becomes a mention.
    assert "HOST" not in text and {m.text for m in mentions} == {"Plato", "Aristotle"}


def test_a_sentence_over_a_change_of_speaker_or_an_unlabelled_segment_has_no_single_speaker():
    bundle = bundle_of(whisper([" Kant wrote three critiques and", " many letters besides.", " Hegel came after."],
                               ["A", "B", None]))
    sentences = build_sentences(bundle, build_passages(bundle, CONFIG, "r"), [], "r")
    assert [(s.speakers, s.turn) for s in sentences] == [(["A", "B"], None), ([None], None)]


def test_capitalisation_is_judged_only_with_enough_evidence():
    text = "I read Plato. Then I read Aristotle. " * 20
    assert capitalisation(text, "en")["reliable"] is True
    assert capitalisation(text.lower(), "en")["reliable"] is False
    assert capitalisation(text.upper(), "en")["reliable"] is False
    assert capitalisation("plato wrote. aristotle too.", "en")["reliable"] is None
    unpunctuated = "and then i said that plato and aristotle agree " * 10
    assert capitalisation(unpunctuated, "en")["reliable"] is False          # the pronoun alone tells
    assert capitalisation(unpunctuated, "de")["reliable"] is None           # no English pronoun signal


def test_a_lowercase_unpunctuated_transcript_is_reported_not_silently_degraded():
    clean = bundle_of(whisper([" Plato wrote dialogues. I read them.", " Aristotle wrote treatises. I read those."] * 12))
    flat = bundle_of(whisper([" plato wrote dialogues i read them", " aristotle wrote treatises i read those"] * 12))
    profiles = []
    for bundle in (clean, flat):
        passages = build_passages(bundle, CONFIG, "r")
        profiles.append(transcript_profile(bundle, passages, build_sentences(bundle, passages, [], "r")))
    good, bad = profiles
    assert good["segmentation"]["sentence_coverage"] == 1.0 and good["capitalisation"]["reliable"] is True
    assert bad["segmentation"]["sentences"] == 0 and bad["segmentation"]["sentence_coverage"] == 0.0
    assert bad["punctuation"]["sentence_final_marks"] == 0 and bad["capitalisation"]["reliable"] is False
    assert good["alignment"]["timed_text_share"] == 1.0 and good["speakers"]["labelled_segments_share"] == 0.0
    report = corpus_profile([{**good, "episode_id": "a"}, {**bad, "episode_id": "b"}])
    codes = {w["code"]: w["episodes"] for w in report["warnings"]}
    assert codes == {"sentence_coverage": ["b"], "capitalisation": ["b"]}
    assert report["capitalisation_reliable"] == 1


def test_lowercase_names_are_judged_generic_only_where_capitals_are_reliable():
    entities = [SimpleNamespace(corpus_entity_id=i, type="Person", observed_surfaces=[s])
                for i, s in (("plato", "plato"), ("woman", "woman"), ("kant", "Kant"))]
    assignments = [SimpleNamespace(mention_id=m, corpus_entity_id=e)
                   for m, e in (("m1", "plato"), ("m2", "woman"), ("m3", "woman"), ("m4", "kant"))]
    mentions = [SimpleNamespace(mention_id="m1", transcript_version_id="lower"),
                SimpleNamespace(mention_id="m2", transcript_version_id="lower"),
                SimpleNamespace(mention_id="m3", transcript_version_id="cased"),
                SimpleNamespace(mention_id="m4", transcript_version_id="cased")]
    assert generic_entities(entities, GenericConfig()) == {"plato", "woman"}
    attested = case_attested(assignments, mentions, {"cased"})
    assert generic_entities(entities, GenericConfig(), attested) == {"woman"}


VTT = """WEBVTT - an interview

NOTE written by hand

STYLE
::cue { color: white }

intro
00:00.500 --> 00:03.000 align:left
<v.loud Ada Lovelace>Welcome to the <i>show</i>.</v>

00:00:03.000 --> 00:00:06.000
Today: engines &amp; poetry.

00:06.000 --> 00:09.500
<v Ada Lovelace>Who are you?</v> <v Charles Babbage>I build engines.</v>
"""


def test_webvtt_voices_tags_and_blocks():
    cues = parse_webvtt(VTT)
    assert [(c.ident, c.start, c.end, c.speaker, c.text) for c in cues] == [
        ("intro", 0.5, 3.0, "Ada Lovelace", "Welcome to the show."),
        ("2", 3.0, 6.0, "Ada Lovelace", "Today: engines & poetry."),       # continues the last speaker
        ("3#1", 6.0, 9.5, "Ada Lovelace", "Who are you?"),
        ("3#2", 6.0, 9.5, "Charles Babbage", "I build engines.")]
    with pytest.raises(ValueError, match="WEBVTT"):
        parse_webvtt("00:00.000 --> 00:01.000\nno header")


def test_srt_reads_speaker_names_only_when_asked():
    srt = "1\n00:00:01,000 --> 00:00:03,500\nSarah: In today's episode,\nwe talk.\n\n2\n00:00:03,500 --> 00:00:05,000\nNote the date.\n"
    assert [(c.speaker, c.text, c.start, c.end) for c in parse_srt(srt, prefix=True)] == [
        ("Sarah", "In today's episode, we talk.", 1.0, 3.5), ("Sarah", "Note the date.", 3.5, 5.0)]
    assert [c.speaker for c in parse_srt(srt, prefix=False)] == [None, None]
    labelled = "1\n00:00:01,000 --> 00:00:02,000\nSarah: Welcome.\n\n2\n00:00:02,000 --> 00:00:03,000\nNote: the date.\n"
    assert [(c.speaker, c.text) for c in parse_srt(labelled, prefix=True, labels=frozenset({"Sarah"}))] == [
        ("Sarah", "Welcome."), ("Sarah", "Note: the date.")]


LECTURE = (b"Professor Ada Lovelace: Today we read Kant.\n\nKant says: the moral law is within us."
           b"\n\nStudent: Is it?\n\nNext point: duty.")


def lecture(profile, data=LECTURE):
    return CueAdapter("text", FileMetadata([]), profile).ingest(
        data, corpus_id="other", source_key="ep.txt", source_path="t/ep.txt", run_id="r")


def test_named_speaker_labels_keep_every_other_prefix_in_the_text():
    """A quotation or a heading in "Words: " form is text; only the labels the profile names are speakers."""
    bundle = lecture({"speaker_prefix": True, "speaker_labels": ["Student", "Professor Ada Lovelace"]})
    assert [(s.speaker_label, s.text) for s in bundle.segments] == [
        ("Professor Ada Lovelace", "Today we read Kant.\n\n"),
        ("Professor Ada Lovelace", "Kant says: the moral law is within us.\n\n"),
        ("Student", "Is it?\n\n"), ("Student", "Next point: duty.")]
    assert [s.speaker_label for s in lecture({"speaker_prefix": True}).segments] == [
        "Professor Ada Lovelace", "Kant says", "Student", "Next point"]


def test_the_transcript_version_follows_the_reading_of_the_bytes():
    """Other prefix settings read another text from the same file, so another transcript version; the
    order of the labels does not matter, and a file read without prefixes keeps its earlier id."""
    plain = lecture({})
    assert plain.transcript.transcript_version_id == stable_id(
        "tv", stable_id("ep", "other", "ep.txt"), sha256(LECTURE), "text", "1")
    ids = {lecture(profile).transcript.transcript_version_id for profile in (
        {}, {"speaker_prefix": True}, {"speaker_prefix": True, "speaker_labels": ["Student"]})}
    assert len(ids) == 3
    assert (lecture({"speaker_prefix": True, "speaker_labels": ["Student", "Professor Ada Lovelace"]}).transcript.transcript_version_id
            == lecture({"speaker_prefix": True, "speaker_labels": ["Professor Ada Lovelace", "Student"]}).transcript.transcript_version_id)
    assert (CueAdapter("webvtt", FileMetadata([]), {"speaker_prefix": True}).reading()
            == CueAdapter("webvtt", FileMetadata([]), {}).reading() == [])


@pytest.mark.parametrize("kind, profile", [
    ("text", {"speaker_labels": ["HOST"]}), ("webvtt", {"speaker_prefix": True, "speaker_labels": ["HOST"]}),
    ("text", {"speaker_prefix": True, "speaker_labels": "HOST"}), ("srt", {"speaker_prefix": True, "speaker_labels": [""]})])
def test_speaker_labels_that_would_be_ignored_or_misread_are_refused(kind, profile):
    with pytest.raises(ValueError, match="speaker_labels"):
        CueAdapter(kind, FileMetadata([]), profile)


def test_podcast_namespace_json_with_and_without_end_times():
    data = json.dumps({"version": "1.0.0", "segments": [
        {"speaker": "Darth Vader", "startTime": 0.5, "endTime": 0.75, "body": "I"},
        {"speaker": "Darth Vader", "startTime": 0.75, "body": "am"},
        {"startTime": 1.0, "endTime": 1.5, "body": "your father.\n"}]}).encode()
    assert [(c.speaker, c.start, c.end, c.text) for c in parse_podcast_json(data)] == [
        ("Darth Vader", 0.5, 0.75, "I"), ("Darth Vader", 0.75, 1.0, "am"), (None, 1.0, 1.5, "your father.")]


@pytest.mark.parametrize("kind, data, profile", [
    ("webvtt", VTT.encode(), {}),
    ("srt", b"1\n00:00:01,000 --> 00:00:02,000\nHOST: Hello there.\n\n2\n00:00:02,000 --> 00:00:03,000\nGUEST: Hi.\n",
     {"speaker_prefix": True, "speaker_roles": {"HOST": "host"}}),
    ("podcast_json", json.dumps({"version": "1.0.0", "segments": [
        {"speaker": "A", "startTime": 0, "endTime": 1, "body": "Plato"},
        {"speaker": "B", "startTime": 1, "endTime": 2, "body": "wrote."}]}).encode(), {}),
    ("text", "Plato wrote.\r\n\r\nAristotle answered. 😀".encode(), {"language": "en-GB"}),
    ("text", b"HOST: Plato wrote.\n\nGUEST: Aristotle answered.", {"speaker_prefix": True}),
])
def test_every_format_tiles_its_text_and_keeps_its_cues(kind, data, profile):
    bundle = CueAdapter(kind, FileMetadata([]), profile).ingest(
        data, corpus_id="other", source_key=f"ep.{kind}", source_path=f"t/ep.{kind}", run_id="r")
    assert "".join(s.text for s in bundle.segments) == bundle.transcript.text
    assert bundle.transcript.kind == ("plain_text" if kind == "text" else "timed_text")
    if kind == "text" and not profile.get("speaker_prefix"):
        assert bundle.transcript.text.encode() == data and bundle.episode.language == "en-GB"
    labels = [s.speaker_label for s in bundle.segments]
    if profile.get("speaker_prefix") or kind != "text":
        assert all(labels) and not any(label in bundle.transcript.text for label in set(labels) if label != "A")
    if profile.get("speaker_roles"):
        assert [s.speaker_role for s in bundle.segments] == ["host", None]


def test_a_long_unpunctuated_ending_is_not_one_sentence_for_the_later_steps():
    """As in an interview whose last minutes were transcribed without punctuation: split as part of
    the whole transcript the ending is one "sentence"; it gives no sentence boundaries, as splitting
    the passage alone does, and the profile counts it."""
    tail = " and then we talked about it for a long while without any stop at all until the very end"
    bundle = bundle_of(whisper([" Plato wrote dialogues. I read them."] * 4 + [tail]))
    passages = build_passages(bundle, CONFIG, "r")
    sentences = build_sentences(bundle, passages, [], "r")
    last = passages[-1]
    assert last.method == "sentence_packing" and [s.passage_id for s in sentences].count(last.passage_id) == 1
    bounds = passage_bounds(sentences, passages)
    assert {p.passage_id: bounds[p.passage_id] for p in passages} == {
        p.passage_id: sentence_boundaries(p.text, "en") for p in passages}
    assert bounds[last.passage_id] == [] and all(bounds[p.passage_id] for p in passages[:-1])
    segmentation = transcript_profile(bundle, passages, sentences)["segmentation"]
    assert segmentation["unpunctuated_blocks"] == 1 and segmentation["sentence_coverage"] < 1
