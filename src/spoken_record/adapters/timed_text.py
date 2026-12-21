"""Transcripts that are not Whisper JSON: WebVTT, SRT, the JSON format of the Podcast Namespace,
and plain text (adapter names ``webvtt``, ``srt``, ``podcast_json``, ``text``). These are the transcript types a podcast feed can link with ``<podcast:transcript>``
(text/vtt, application/x-subrip, application/json, text/plain).

Each format is read into cues: an identifier, times when the format has them, a speaker label when
the format gives one, and the text. Speakers are read only where the format marks them:

    WebVTT        a voice span, ``<v Name>`` or ``<v.class Name>`` (W3C WebVTT, section 4.2.2)
    Podcast JSON  the ``speaker`` of a segment
    SRT, text     a "Name: " at the start of a card or paragraph, the convention of the Podcast
                  Namespace, read only when the profile sets ``"speaker_prefix": true``: without
                  it a line such as "Note: ..." would be taken for a speaker. A profile that also
                  names the labels (``"speaker_labels": ["HOST", "GUEST"]``) has only these read as
                  speakers; any other "Words: " stays text, as in "Kant says: ...".

The Podcast Namespace gives a name "when they change", so in WebVTT, SRT and plain text a cue
without a marker continues the speaker of the cue before; before the first marker the speaker is
unknown. A WebVTT cue with several voice spans becomes one cue per voice, with the cue's times.
A speaker that is not marked stays unknown (None); nothing is guessed. The profile may name a role
for a label (``"speaker_roles": {"SPEAKER_00": "host"}``); the label is kept as written.

The transcript text is the cue texts joined: tags of WebVTT removed, line breaks inside a cue read as
spaces, a space between cues of one speaker and a line break where the speaker changes. Plain text
is kept exactly as it is, one segment per paragraph, unless speaker prefixes are read: a prefix is
not part of the text, so a speaker's name is never read as a mention. The source file is not changed; its hash is the transcript's
``source_sha256``, and each segment keeps the cue's identifier and times, so every passage can be
traced to the cues it came from. The same bytes read with other prefix settings give another text,
so these settings are part of the transcript version id.

Episode metadata comes from the same JSONL file as for Whisper JSON (whisper_json.FileMetadata).
The language is taken from the metadata, else from the profile's ``language``, else "und".
"""

import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from spoken_record.adapters.base import sha256, stable_id
from spoken_record.adapters.whisper_json import FileMetadata
from spoken_record.models import Episode, SourceBundle, SourceSegment, TranscriptVersion

VERSION = "1"
FORMATS = {"webvtt": (".vtt",), "srt": (".srt",), "podcast_json": (".json",), "text": (".txt",)}

TIME = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})")
TIMING = re.compile(rf"^\s*({TIME.pattern})\s+-->\s+({TIME.pattern})")
VOICE = re.compile(r"<v(?:\.[^\s>]+)*[ \t]+([^>]+)>")
TAG = re.compile(r"</?[a-z]+(?:\.[^\s>]*)*(?:[ \t][^>]*)?>|<\d[\d:.]*>")
PREFIX = re.compile(r"^([^\W\d_][\w.'’-]*(?:[ \t][\w.'’-]+){0,4}):[ \t]+(?=\S)")
ENTITIES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&nbsp;": " ", "&lrm;": "", "&rlm;": ""}


@dataclass
class Cue:
    ident: str
    start: float | None
    end: float | None
    speaker: str | None
    text: str


def seconds(match: re.Match, offset: int) -> float:
    hours, minutes, secs, millis = (match.group(offset + i) for i in range(4))
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(secs) + int(millis) / 1000


def blocks(text: str) -> list[list[str]]:
    return [part.split("\n") for part in re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n").replace("\r", "\n"))
            if part.strip()]


def unescape(text: str) -> str:
    for entity, value in ENTITIES.items():
        text = text.replace(entity, value)
    return text


def speaker_prefix(text: str, labels: frozenset[str] | None = None) -> tuple[str | None, str]:
    """The speaker of a "Name: " prefix and the text after it; with ``labels``, only these names."""
    match = PREFIX.match(text)
    if not match or (labels is not None and match.group(1).strip() not in labels):
        return None, text
    return match.group(1).strip(), text[match.end():]


def parse_webvtt(text: str) -> list[Cue]:
    parts = blocks(text.lstrip("\ufeff"))
    if not parts or not re.match(r"WEBVTT(?:[ \t].*)?$", parts[0][0]):
        raise ValueError("not a WebVTT file: the first line must be WEBVTT")
    cues = []
    for lines in parts[1:]:
        if re.match(r"(NOTE|STYLE|REGION)(?:[ \t]|$)", lines[0]):
            continue
        at = 0 if TIMING.match(lines[0]) else 1
        if at >= len(lines) or not (timing := TIMING.match(lines[at])):
            raise ValueError(f"WebVTT cue without timing: {lines[0][:60]!r}")
        body = " ".join(line.strip() for line in lines[at + 1:])
        ident = lines[0].strip() if at else str(len(cues) + 1)
        pieces, last, current = [], 0, None
        for voice in VOICE.finditer(body):
            if body[last:voice.start()].strip():
                pieces.append((current, body[last:voice.start()]))
            current, last = voice.group(1).strip(), voice.end()
        pieces.append((current, body[last:]))
        for k, (speaker, piece) in enumerate(pieces):
            cues.append(Cue(ident if len(pieces) == 1 else f"{ident}#{k + 1}", seconds(timing, 2), seconds(timing, 7),
                            speaker, unescape(TAG.sub("", piece)).strip()))
    return carry(cues)


def carry(cues: list[Cue]) -> list[Cue]:
    """A cue without a speaker marker continues the last marked speaker (module docstring)."""
    current = None
    for cue in cues:
        current = cue.speaker = cue.speaker or current
    return cues


def parse_srt(text: str, prefix: bool, labels: frozenset[str] | None = None) -> list[Cue]:
    cues = []
    for lines in blocks(text.lstrip("\ufeff")):
        at = 1 if len(lines) > 1 and TIMING.match(lines[1]) else 0
        if not (timing := TIMING.match(lines[at])):
            raise ValueError(f"SRT card without timing: {lines[0][:60]!r}")
        body = " ".join(line.strip() for line in lines[at + 1:])
        speaker, body = speaker_prefix(body, labels) if prefix else (None, body)
        cues.append(Cue(lines[0].strip() if at else str(len(cues) + 1), seconds(timing, 2), seconds(timing, 7),
                        speaker, re.sub(r"</?[biu]>|<font[^>]*>|</font>", "", body).strip()))
    return carry(cues)


def parse_podcast_json(data: bytes) -> list[Cue]:
    raw = json.loads(data)
    if not isinstance(raw, dict) or not isinstance(raw.get("segments"), list):
        raise ValueError("not a Podcast Namespace JSON transcript: no 'segments' list")
    rows = raw["segments"]
    cues = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get("body"), str) \
                or not isinstance(row.get("startTime"), (int, float)):
            raise ValueError(f"segment {i} needs a 'body' and a numeric 'startTime'")
        start = float(row["startTime"])
        # endTime is optional in the format: the segment then lasts until the next one starts.
        end = row.get("endTime")
        if not isinstance(end, (int, float)):
            end = float(rows[i + 1]["startTime"]) if i + 1 < len(rows) and isinstance(
                rows[i + 1].get("startTime"), (int, float)) else start
        speaker = row.get("speaker") if isinstance(row.get("speaker"), str) and row["speaker"].strip() else None
        cues.append(Cue(str(i), start, max(float(end), start), speaker.strip() if speaker else None,
                        " ".join(row["body"].split())))
    return cues


def parse_plain_text(text: str, prefix: bool, labels: frozenset[str] | None = None) -> list[Cue]:
    cues = []
    for lines in blocks(text.lstrip("\ufeff")):
        body = " ".join(line.strip() for line in lines if line.strip())
        speaker, body = speaker_prefix(body, labels) if prefix else (None, body)
        cues.append(Cue(str(len(cues) + 1), None, None, speaker, body))
    return carry(cues)


def joined(cues: list[Cue], paragraph: str) -> list[tuple[Cue, str]]:
    """Each cue with its text as it stands in the transcript, separator included, so the segment
    texts joined give the transcript exactly."""
    kept = [cue for cue in cues if cue.text]
    result = []
    for i, cue in enumerate(kept):
        if i + 1 == len(kept):
            separator = ""
        elif paragraph:
            separator = paragraph
        else:
            separator = " " if kept[i + 1].speaker == cue.speaker else "\n"
        result.append((cue, cue.text + separator))
    return result


class CueAdapter:
    """One of the formats above, with metadata matched by file name."""

    def __init__(self, kind: str, metadata: FileMetadata, profile: dict):
        if kind not in FORMATS:
            raise ValueError(f"unknown cue format {kind!r}")
        self.kind, self.metadata, self.profile = kind, metadata, profile
        self.version = VERSION
        self.suffixes = FORMATS[kind]
        self.prefix = bool(profile.get("speaker_prefix", False))
        self.roles = dict(profile.get("speaker_roles", {}))
        labels = profile.get("speaker_labels")
        if labels is not None:
            if not isinstance(labels, list) or not all(isinstance(x, str) and x.strip() for x in labels):
                raise ValueError("speaker_labels must be a list of names")
            if not (self.prefix and kind in ("srt", "text")):
                raise ValueError("speaker_labels is read only with speaker_prefix, in SRT and plain text")
        self.labels = frozenset(x.strip() for x in labels) if labels is not None else None

    def reading(self) -> list[str]:
        """The settings that decide which text is read from the same bytes (module docstring)."""
        if not (self.prefix and self.kind in ("srt", "text")):
            return []
        return ["speaker_prefix", json.dumps(sorted(self.labels) if self.labels is not None else None)]

    def cues(self, data: bytes) -> list[Cue]:
        if self.kind == "podcast_json":
            return parse_podcast_json(data)
        text = data.decode("utf-8")
        if self.kind == "webvtt":
            return parse_webvtt(text)
        if self.kind == "srt":
            return parse_srt(text, self.prefix, self.labels)
        return parse_plain_text(text, self.prefix, self.labels)

    def ingest(self, data: bytes, *, corpus_id: str, source_key: str, source_path: str, run_id: str) -> SourceBundle:
        if self.kind == "text" and not self.prefix:
            text = data.decode("utf-8")
            cuts = sorted({0, len(text), *(m.end() for m in re.finditer(r"\r?\n[ \t]*\r?\n\s*", text))})
            cues = [(Cue(str(i + 1), None, None, None, text[a:b]), text[a:b]) for i, (a, b) in enumerate(zip(cuts, cuts[1:]))]
        else:
            cues = joined(self.cues(data), "\n\n" if self.kind == "text" else "")
        if not cues:
            raise ValueError("empty transcript: no cue has text")
        meta, status, method = self.metadata.match(source_key)
        meta = meta or {}
        ep_id = stable_id("ep", corpus_id, source_key)
        digest = sha256(data)
        tv_id = stable_id("tv", ep_id, digest, self.kind, VERSION, *self.reading())
        segments, offset = [], 0
        for index, (cue, text) in enumerate(cues):
            segments.append(SourceSegment(
                created_by_run_id=run_id, segment_id=stable_id("seg", tv_id, str(index)), transcript_version_id=tv_id,
                source_segment_id=cue.ident, index=index, char_start=offset, char_end=offset + len(text), text=text,
                start_s=cue.start, end_s=cue.end, speaker_label=cue.speaker,
                speaker_role=self.roles.get(cue.speaker) if cue.speaker else None))
            offset += len(text)
        episode = Episode(
            created_by_run_id=run_id, episode_id=ep_id, corpus_id=corpus_id, source_key=source_key,
            source_path=source_path, title=meta.get("title") or PurePosixPath(source_key).stem,
            language=meta.get("language") or self.profile.get("language") or "und",
            source_url=meta.get("page_url"), audio_url=meta.get("audio_url"), publication_date=meta.get("date"),
            metadata_status=status, metadata_method=method, facets=dict(meta.get("facets", {})))
        transcript = TranscriptVersion(
            created_by_run_id=run_id, transcript_version_id=tv_id, episode_id=ep_id,
            kind="plain_text" if self.kind == "text" else "timed_text", text="".join(t for _, t in cues),
            source_sha256=digest, adapter=self.kind, adapter_version=VERSION)
        return SourceBundle(episode=episode, transcript=transcript, segments=segments)
