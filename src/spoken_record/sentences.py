"""The sentences of an episode, and the profile of its transcript.

**Sentences.** One record per sentence, made once per episode from the boundaries the passages
were packed from (passages.sentence_boundaries on the whole transcript), so every step sees the
same sentences: the boilerplate filter, the sentence gaps of "discussed together" pairs and the
discourse roles. A sentence carries its stable ID, its order, its character range in the
transcript, the passage that holds it, the times of the source segments it overlaps, their
speaker labels and the mentions that start in it. Passages stay the reading units; a sentence never
crosses a passage, because passages are whole sentences.

A transcript without usable sentence boundaries (no punctuation, or a language without a
splitter) has no sentence records; its passages come from the fallback segmentation. Nothing is
invented for it, and the profile says so.

**Speakers.** ``speakers`` lists the labels of the source segments a sentence overlaps, in order
and each once, with None for a segment that has no label. A sentence is by one known speaker only
when that list is a single label. ``turn`` is the index of the speaker turn (a run of consecutive
segments with the same label) that holds the whole sentence, or None. Labels are what the
transcript says ("SPEAKER_00", "Peter Adamson"); they are never turned into entities, so a speaker
is kept apart from the people the conversation mentions.

**Transcript profile.** How far the steps that rely on the form of the text can be trusted for this
transcript: sentence-boundary coverage, fallback segmentation, sentence-final punctuation,
capitalisation, time alignment and speaker information (``transcript_profile``). The build adds
the profiles up and warns when a transcript falls below the levels below (``corpus_profile``).

**Capitalisation** is reliable when sentences mostly start with a capital and, in English, the
pronoun "I" is mostly written as a capital, and the text is not mostly in capitals. Each signal
needs enough cases to count (``MIN_STARTS``, ``MIN_PRONOUNS``); with neither, reliability is not
known (None) and rules that need it abstain. The signals use only the text, with regular
expressions, so they do not depend on the sentence splitter.
"""

import bisect
import re
from collections import Counter
from typing import Literal

from pydantic import Field

from spoken_record.adapters.base import stable_id
from spoken_record.languages import language_status, processing_language, supports
from spoken_record.models import Record, SourceBundle
from spoken_record.passages import unpunctuated_block

SENTENCE_VERSION = "1"
PROFILE_VERSION = "transcript-profile/1"

# Levels below which the build warns (corpus_profile) and capital-letter rules abstain.
COVERAGE_WARNING = 0.9      # share of words in passages packed from sentences
CASE_SHARE = 0.8            # share of capitalised sentence starts and of capital "I"
UPPER_SHARE = 0.5           # share of words of two or more letters written all in capitals
MIN_STARTS = 20             # sentence starts needed for that signal
MIN_PRONOUNS = 5            # occurrences of the pronoun needed for that signal

WORD = re.compile(r"[^\W\d_]+")
# A letter at the start of the text or after a sentence-final mark, closing quotes and space.
START = re.compile(r"(?:^|[.!?][\"'’”)\]]*\s+)[\"'‘“(\[]*([^\W\d_])")
FINAL_MARK = re.compile(r"[.!?]+(?=[\"'’”)\]]*(?:\s|$))")
# The pronoun: "I", "I'm", "I've", "I." at a sentence end; not "i" inside a word or a
# transliteration ("Tabataba'i", "Shi'i") and not the abbreviation "i.e.".
PRONOUN_I = re.compile(r"(?<![\w'’])[iI](?=['’][a-zA-Z]|\.(?!\w)|[^\w'’.]|$)")


class Sentence(Record):
    sentence_id: str
    episode_id: str
    transcript_version_id: str
    index: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    passage_id: str
    start_s: float | None = Field(default=None, ge=0)
    end_s: float | None = Field(default=None, ge=0)
    timing_precision: Literal["source_segment", "unavailable"]
    speakers: list[str | None]
    turn: int | None = Field(default=None, ge=0)
    mention_ids: list[str]
    segmentation_fingerprint: str


def speaker_turns(segments) -> list[int]:
    """The turn index of every segment: it grows when the speaker label changes."""
    turns, turn, previous = [], -1, object()
    for segment in segments:
        if segment.speaker_label != previous:
            turn += 1
            previous = segment.speaker_label
        turns.append(turn)
    return turns


def build_sentences(bundle: SourceBundle, passages, mentions, run_id: str) -> list[Sentence]:
    """The sentence records of one episode. ``passages`` and ``mentions`` are those of the episode."""
    from spoken_record.passages import sentence_boundaries

    text = bundle.transcript.text
    bounds = sentence_boundaries(text, bundle.episode.language)
    if not bounds:
        return []
    ordered = sorted(passages, key=lambda p: p.char_start)
    starts = [p.char_start for p in ordered]
    segments = bundle.segments
    segment_starts = [s.char_start for s in segments]
    turns = speaker_turns(segments)
    found = sorted(((m.char_start, m.char_end, m.mention_id) for m in mentions
                    if m.transcript_version_id == bundle.transcript.transcript_version_id))
    mention_starts = [row[0] for row in found]
    result = []
    for index, (a, b) in enumerate(zip(bounds, bounds[1:])):
        passage = ordered[bisect.bisect_right(starts, a) - 1]
        if not (passage.char_start <= a and b <= passage.char_end):
            raise ValueError(f"sentence {a}-{b} crosses passage {passage.passage_id}")
        first = max(0, bisect.bisect_right(segment_starts, a) - 1)
        last = bisect.bisect_left(segment_starts, b)
        # Segments that share text with the sentence; a shared space alone (Whisper segments start
        # with one, and the sentence before ends with it) does not count.
        overlapping = [i for i in range(first, last) if segments[i].char_end > a
                       and text[max(a, segments[i].char_start):min(b, segments[i].char_end)].strip()]
        timed = [segments[i] for i in overlapping]
        if timed and all(s.start_s is not None for s in timed):
            start_s, end_s, precision = min(s.start_s for s in timed), max(s.end_s for s in timed), "source_segment"
        else:
            start_s, end_s, precision = None, None, "unavailable"
        speakers = list(dict.fromkeys(segments[i].speaker_label for i in overlapping))
        held = {turns[i] for i in overlapping}
        turn = held.pop() if len(held) == 1 and speakers != [None] and None not in speakers else None
        ids = [row[2] for row in found[bisect.bisect_left(mention_starts, a):bisect.bisect_left(mention_starts, b)]]
        result.append(Sentence(
            created_by_run_id=run_id, episode_id=bundle.episode.episode_id,
            sentence_id=stable_id("s", bundle.transcript.transcript_version_id, passage.segmentation_fingerprint,
                                  str(a), str(b)),
            transcript_version_id=bundle.transcript.transcript_version_id, index=index, char_start=a, char_end=b,
            passage_id=passage.passage_id, start_s=start_s, end_s=end_s, timing_precision=precision,
            speakers=speakers, turn=turn, mention_ids=ids, segmentation_fingerprint=passage.segmentation_fingerprint))
    return result


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 6) if whole else None


def capitalisation(text: str, language: str) -> dict:
    """The capitalisation signals of a text and whether its capitals can be relied on."""
    words = WORD.findall(text)
    long_words = [w for w in words if len(w) >= 2]
    lower = sum(w.islower() for w in words)
    upper = sum(w.isupper() for w in long_words)
    starts = [m.group(1) for m in START.finditer(text)]
    pronouns = [m.group(0) for m in PRONOUN_I.finditer(text)] if language == "en" else []
    starts_share = share(sum(c.isupper() for c in starts), len(starts)) if len(starts) >= MIN_STARTS else None
    pronoun_share = share(pronouns.count("I"), len(pronouns)) if len(pronouns) >= MIN_PRONOUNS else None
    upper_share = share(upper, len(long_words))
    if upper_share is not None and upper_share > UPPER_SHARE:
        reliable, basis = False, "mostly capitals"
    else:
        signals = {name: value for name, value in (("sentence starts", starts_share), ("pronoun I", pronoun_share))
                   if value is not None}
        if not signals:
            reliable, basis = None, "too few sentence starts and pronouns to tell"
        else:
            low = [name for name, value in signals.items() if value < CASE_SHARE]
            reliable = not low
            basis = ("capitals where expected: " + ", ".join(signals)) if reliable else ("few capitals: " + ", ".join(low))
    return {"lowercase_words_share": share(lower, len(words)), "uppercase_words_share": upper_share,
            "sentence_starts": len(starts), "sentence_starts_capitalised_share": starts_share,
            "pronoun_i": len(pronouns), "pronoun_i_capitalised_share": pronoun_share,
            "reliable": reliable, "basis": basis}


def transcript_profile(bundle: SourceBundle, passages, sentences: list[Sentence]) -> dict:
    """How far the form of this transcript supports the steps that rely on it (module docstring)."""
    text = bundle.transcript.text
    language = processing_language(bundle.episode.language)
    words = len(text.split())
    methods = Counter(p.method for p in passages)
    # Words in passages whose sentence boundaries the later steps can use (passage_bounds).
    bounds = passage_bounds(sentences, passages)
    blocks = sum(p.method == "sentence_packing" and not bounds[p.passage_id] for p in passages)
    packed = sum(p.word_count for p in passages if p.method == "sentence_packing" and bounds[p.passage_id])
    segments = [s for s in bundle.segments if s.text.strip()]
    timed = [s for s in segments if s.start_s is not None]
    labelled = [s for s in segments if s.speaker_label is not None]
    turns = speaker_turns(bundle.segments)
    known_turns = {turns[i] for i, s in enumerate(bundle.segments) if s.speaker_label is not None}
    marks = len(FINAL_MARK.findall(text))
    return {
        "version": PROFILE_VERSION, "episode_id": bundle.episode.episode_id,
        "transcript_version_id": bundle.transcript.transcript_version_id,
        "language": {"source": bundle.episode.language, "processing": language,
                     "status": language_status(bundle.episode.language)},
        "words": words,
        "segmentation": {"sentences": len(sentences), "passages": len(passages),
                         "fallback_passages": sum(n for method, n in methods.items() if method != "sentence_packing"),
                         "methods": dict(sorted(methods.items())),
                         "unpunctuated_blocks": blocks,
                         "sentence_coverage": share(packed, sum(p.word_count for p in passages))},
        "punctuation": {"sentence_final_marks": marks, "words_per_mark": round(words / marks, 3) if marks else None,
                        "segments_ending_with_mark_share": share(
                            sum(bool(re.search(r"[.!?][\"'’”)\]]*\s*$", s.text)) for s in segments), len(segments))},
        "capitalisation": capitalisation(text, language),
        "alignment": {"source_segments": len(bundle.segments), "kind": bundle.transcript.kind,
                      "timed_segments_share": share(len(timed), len(segments)),
                      "timed_text_share": share(sum(len(s.text) for s in timed), sum(len(s.text) for s in segments))},
        "speakers": {"labelled_segments_share": share(len(labelled), len(segments)),
                     "labels": sorted({s.speaker_label for s in labelled}), "turns": len(known_turns)},
    }


def corpus_profile(profiles: list[dict]) -> dict:
    """The profiles of a build added up, with a warning for every level that is not reached."""
    words = sum(p["words"] for p in profiles)

    def weighted(path):
        rows = [(p["words"], value) for p in profiles if (value := pick(p, path)) is not None]
        return round(sum(w * v for w, v in rows) / sum(w for w, _ in rows), 6) if rows and sum(w for w, _ in rows) else None

    def episodes(test):
        return sorted(p["episode_id"] for p in profiles if test(p))

    low_coverage = episodes(lambda p: (p["segmentation"]["sentence_coverage"] or 0) < COVERAGE_WARNING)
    case_unreliable = episodes(lambda p: p["capitalisation"]["reliable"] is False)
    case_unknown = episodes(lambda p: p["capitalisation"]["reliable"] is None)
    unsupported = episodes(lambda p: not supports("sentence_splitting", p["language"]["processing"]))
    normalised = episodes(lambda p: p["language"]["status"] == "normalised")
    untimed = episodes(lambda p: not p["alignment"]["timed_segments_share"])
    warnings = []
    if low_coverage:
        warnings.append({"code": "sentence_coverage", "episodes": low_coverage, "message":
                         f"{len(low_coverage)} episode(s) have sentence boundaries for less than {COVERAGE_WARNING:.0%} "
                         "of their words: their passages come from the fallback segmentation, their "
                         "'discussed together' pairs cannot be graded by sentence distance (unknown, not weak), "
                         "and where punctuation is missing no relations are proposed there, as relation "
                         "contexts are whole sentences"})
    if case_unreliable or case_unknown:
        warnings.append({"code": "capitalisation", "episodes": case_unreliable + case_unknown, "message":
                         f"capitalisation is not reliable in {len(case_unreliable)} and not known in "
                         f"{len(case_unknown)} episode(s): names in them are not judged generic for being "
                         "lowercase, and coreference makes no links there, as it needs a capitalised name"})
    if unsupported:
        warnings.append({"code": "language", "episodes": unsupported, "message":
                         f"{len(unsupported)} episode(s) are not processed as English: sentence splitting and "
                         "discourse roles did not run, and the English models were applied as they are"})
    return {"version": PROFILE_VERSION, "episodes": len(profiles), "words": words,
            "sentence_coverage": weighted(("segmentation", "sentence_coverage")),
            "fallback_passages": sum(p["segmentation"]["fallback_passages"] for p in profiles),
            "words_per_mark": round(words / marks, 3) if (marks := sum(p["punctuation"]["sentence_final_marks"]
                                                                        for p in profiles)) else None,
            "capitalisation_reliable": len(episodes(lambda p: p["capitalisation"]["reliable"] is True)),
            "timed_text_share": weighted(("alignment", "timed_text_share")),
            "labelled_segments_share": weighted(("speakers", "labelled_segments_share")),
            "languages": dict(sorted(Counter(f'{p["language"]["source"]} -> {p["language"]["processing"]}'
                                             for p in profiles).items())),
            "language_normalised": normalised, "untimed": untimed,
            "warnings": warnings}


def pick(row: dict, path: tuple[str, ...]):
    for part in path:
        row = row[part]
    return row


def case_reliable(profiles: list[dict]) -> set[str]:
    """Episode IDs whose capitalisation can be relied on."""
    return {p["episode_id"] for p in profiles if p["capitalisation"]["reliable"] is True}


def passage_bounds(sentences: list[Sentence], passages) -> dict[str, list[int]]:
    """Sentence boundaries inside each passage, relative to its start, in the form of
    passages.sentence_boundaries: [] when the passage has no sentences, or when it is one long
    block without punctuation (passages.unpunctuated_block), as splitting the passage alone gives.
    A transcript split as a whole can hold such a block as one "sentence" of thousands of words;
    two names in it are not said to be in one sentence."""
    inside: dict[str, list[int]] = {p.passage_id: [] for p in passages}
    for s in sorted(sentences, key=lambda s: (s.transcript_version_id, s.char_start)):
        if s.passage_id in inside:
            inside[s.passage_id].append(s.char_start)
    result = {}
    for p in passages:
        starts = inside[p.passage_id]
        usable = starts and not unpunctuated_block(p.text, len(starts))
        result[p.passage_id] = [x - p.char_start for x in starts] + [p.char_end - p.char_start] if usable else []
    return result


def transcript_spans(sentences: list[Sentence], bundles) -> dict[str, list[tuple[int, int]]]:
    """The sentence ranges of each transcript version, or the whole text when it has none (the
    unit the boilerplate filter compares)."""
    spans: dict[str, list[tuple[int, int]]] = {b.transcript.transcript_version_id: [] for b in bundles}
    for s in sorted(sentences, key=lambda s: (s.transcript_version_id, s.index)):
        spans.setdefault(s.transcript_version_id, []).append((s.char_start, s.char_end))
    for b in bundles:
        if not spans[b.transcript.transcript_version_id]:
            spans[b.transcript.transcript_version_id] = [(0, len(b.transcript.text))]
    return spans
