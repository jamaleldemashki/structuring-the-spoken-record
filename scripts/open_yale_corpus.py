"""Prepares the second corpus of the transfer experiment: philosophy lectures of Open Yale Courses.

Open Yale Courses publishes most of its lectures and course material under the Creative Commons
Attribution-NonCommercial-ShareAlike 3.0 licence (https://oyc.yale.edu/terms, section 4). Each
lecture page holds the full transcript as HTML: chapter headings with the time the chapter starts
("Chapter 1. ... [00:00:00]"), paragraphs that begin with the speaker in bold when the speaker
changes ("Professor Shelly Kagan:", "Student:"), and the line "[end of transcript]". The page also
links the lecture's MP3, whose file name carries the date of the class (phil176_01_011607.mp3).

    fetch    reads the course pages and every lecture page, one request every few seconds, and keeps
             the pages exactly as served, with a log of every request (url, time, status, sha256)
    durations reads the first kilobytes of every lecture's MP3 (an HTTP range request) and takes the
             length of the audio from the MPEG header: the frame count of a Xing or Info header, or
             else the file size and the bit rate of a constant-rate file
    convert  writes each transcript as plain text in the form the pipeline's text reader takes
             with speaker prefixes: one paragraph per block, "Name: " where the source names the
             speaker; and the metadata rows the reader matches by file name

The conversion changes the form, not the words. The headings (course, lecture and chapter titles)
are the publisher's, not speech, so they are not part of the text; the chapters and their times go
to chapters.jsonl next to the metadata. The text keeps everything the transcript paragraphs say,
bracketed notes of the transcriber included; the sources of quoted texts that some pages list after
the end line are left out with the headings. Nothing is fetched or written outside OUT.

    .venv/bin/python scripts/open_yale_corpus.py fetch
    .venv/bin/python scripts/open_yale_corpus.py convert [--every-paragraph]
    .venv/bin/python scripts/open_yale_corpus.py durations
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.request
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

SITE = "https://oyc.yale.edu"
COURSES = {
    "PHIL 176": {"page": "/death/phil-176", "title": "Death", "lecturer": "Shelly Kagan"},
    "PHIL 181": {"page": "/philosophy/phil-181",
                 "title": "Philosophy and the Science of Human Nature", "lecturer": "Tamar Gendler"},
}
LICENCE = "CC BY-NC-SA 3.0"
LICENCE_URL = "https://creativecommons.org/licenses/by-nc-sa/3.0/"
OUT = Path("OpenYale")
AGENT = "research-corpus-fetch/1.0"
DELAY_SECONDS = 3.0
CHAPTER = re.compile(r"^\s*Chapter\s+(\d+)\.\s*(.*?)\s*\[(\d{1,2}):(\d{2})\s*:(\d{2})\]\s*$")
HEADING = re.compile(r"^Chapter\s+\d+\.")
MP3_DATE = re.compile(r"_(\d{2})(\d{2})(\d{2})\.mp3$")
END = "[end of transcript]"
# The text reader's rule for a speaker prefix (adapters/timed_text.py, PREFIX); a paragraph the
# source gives without a speaker but that starts like one would be read as a speaker change.
READER_PREFIX = re.compile(r"^([^\W\d_][\w.'’-]*(?:[ \t][\w.'’-]+){0,4}):[ \t]+(?=\S)")


def slug(course: str) -> str:
    return course.lower().replace(" ", "-")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request(url: str, log: Path, byte_range: tuple[int, int] | None = None) -> tuple[bytes, int | None]:
    """The body of one GET, logged; with ``byte_range`` only those bytes, and the full size."""
    headers = {"User-Agent": AGENT}
    if byte_range:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
        data, status = response.read(), response.status
        content_range = response.headers.get("Content-Range") or ""
    row = {"url": url, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "status": status, "bytes": len(data), "sha256": sha256(data)}
    if byte_range:
        row.update({"range": headers["Range"], "content_range": content_range})
    with log.open("a", encoding="utf-8") as out:
        out.write(json.dumps(row) + "\n")
    time.sleep(DELAY_SECONDS)
    total = int(content_range.rsplit("/", 1)[1]) if "/" in content_range else None
    return data, total


def get(url: str, log: Path) -> bytes:
    return request(url, log)[0]


def fetch() -> None:
    raw = OUT / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    log = OUT / "requests.jsonl"
    for course, info in COURSES.items():
        folder = raw / slug(course)
        folder.mkdir(exist_ok=True)
        page = folder / "course.html"
        if not page.exists():
            page.write_bytes(get(SITE + info["page"], log))
        links = sorted(set(re.findall(r'href="(/[^"]*/lecture-(\d+))"', page.read_text(encoding="utf-8"))),
                       key=lambda pair: int(pair[1]))
        for link, number in links:
            target = folder / f"lecture-{int(number):02d}.html"
            if not target.exists():
                target.write_bytes(get(SITE + link, log))
        print(course, len(links), "lectures")


class Transcript(HTMLParser):
    """The transcript block of a lecture page (the element with id "inline_content")."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0          # div depth inside the transcript block; 0 is outside
        self.heading: str | None = None
        self.headings: list[tuple[str, str]] = []
        self.paragraph: list[str] | None = None
        self.speaker: list[str] | None = None
        self.speaker_done = False
        self.paragraphs: list[tuple[str | None, str]] = []

    def flush(self):
        if self.paragraph is not None:
            text = " ".join("".join(self.paragraph).split())
            name = " ".join("".join(self.speaker or []).split()).rstrip(":").strip() or None
            if name and HEADING.match(name):
                # PHIL 181 sets its chapter headings as a bold paragraph; a heading cut by the
                # markup ("[00:35" in bold, ":27]" after it) is joined again.
                self.headings.append(("h3", f"{name} {text}" if text.startswith(":") else name))
                text, name = ("" if text.startswith(":") else text), None
            if text or name:
                self.paragraphs.append((name, text))
        self.paragraph, self.speaker, self.speaker_done = None, None, False

    def handle_starttag(self, tag, attrs):
        if self.depth == 0:
            if tag == "div" and dict(attrs).get("id") == "inline_content":
                self.depth = 1
            return
        if tag == "div":
            self.depth += 1
        elif tag in ("h1", "h2", "h3"):
            self.flush()
            self.heading = tag
            self.headings.append((tag, ""))
        elif tag == "p":
            self.flush()
            self.paragraph = []
        elif tag == "strong" and self.paragraph is not None and not "".join(self.paragraph).strip() \
                and not self.speaker_done:
            self.speaker = []
        elif tag == "br" and self.paragraph is not None:
            self.paragraph.append(" ")

    def handle_endtag(self, tag):
        if self.depth == 0:
            return
        if tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self.flush()
        elif tag in ("h1", "h2", "h3"):
            self.heading = None
        elif tag == "strong" and self.speaker is not None:
            self.speaker_done = True
        elif tag == "p":
            self.flush()

    def handle_data(self, data):
        if self.depth == 0:
            return
        if self.heading:
            kind, text = self.headings[-1]
            self.headings[-1] = (kind, text + data)
        elif self.speaker is not None and not self.speaker_done:
            self.speaker.append(data)
        elif self.paragraph is not None:
            self.paragraph.append(data)


def page_title(html: str) -> str:
    match = re.search(r"<title>(.*?)</title>", html, re.S)
    title = " ".join(match[1].split()) if match else ""
    return re.sub(r"\s*\|\s*Open Yale Courses\s*$", "", title).replace("&#039;", "'").replace("&amp;", "&")


def convert(every_paragraph: bool = False) -> None:
    """With ``every_paragraph`` each paragraph carries the speaker the source gave last, written into
    text-every-paragraph/: the same reading of the source, in a form where a paragraph that starts
    like "Kant says: ..." cannot be taken for a change of speaker."""
    text_dir = OUT / ("text-every-paragraph" if every_paragraph else "text")
    rows, chapters, report = [], [], {"courses": {}, "speakers": {}, "reader_prefix_without_speaker": 0,
                                       "bracketed_notes": 0, "paragraphs": 0, "words": 0,
                                       "unlabelled_before_first_speaker": 0}
    for course, info in COURSES.items():
        folder = OUT / "raw" / slug(course)
        out = text_dir / slug(course)
        out.mkdir(parents=True, exist_ok=True)
        pages = sorted(folder.glob("lecture-*.html"))
        report["courses"][course] = len(pages)
        for page in pages:
            html = page.read_text(encoding="utf-8")
            parser = Transcript()
            parser.feed(html)
            parser.close()
            # Some pages add the sources of quoted texts after the end line; they are not speech.
            ends = [i for i, (_, text) in enumerate(parser.paragraphs) if text == END]
            if len(ends) != 1:
                raise ValueError(f"{page}: {len(ends)} end-of-transcript lines, the page may be cut off")
            paragraphs = parser.paragraphs[:ends[0]]
            report["after_end"] = report.get("after_end", 0) + len(parser.paragraphs) - ends[0] - 1
            blocks, current = [], None
            for name, text in paragraphs:
                if name:
                    report["speakers"][name] = report["speakers"].get(name, 0) + 1
                    current = name
                elif READER_PREFIX.match(text):
                    report["reader_prefix_without_speaker"] += 1
                report["unlabelled_before_first_speaker"] += current is None
                report["bracketed_notes"] += len(re.findall(r"\[[^\]]+\]", text))
                report["words"] += len(text.split())
                label = current if every_paragraph else name
                blocks.append(f"{label}: {text}" if label else text)
            report["paragraphs"] += len(blocks)
            target = out / (page.stem + ".txt")
            target.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
            mp3 = re.search(r'href="([^"]+\.mp3)"', html)
            audio = (mp3[1] if mp3[1].startswith("http") else SITE + mp3[1]) if mp3 else None
            day = MP3_DATE.search(audio or "")
            when = date(2000 + int(day[3]), int(day[1]), int(day[2])).isoformat() if day else None
            canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html)
            rows.append({"file": f"{slug(course)}/{target.name}", "title": page_title(html), "date": when,
                         "audio_url": audio, "page_url": canonical[1] if canonical else None, "language": "en",
                         "facets": {"course": course, "course_title": info["title"], "lecturer": info["lecturer"],
                                    "licence": LICENCE}})
            for kind, heading in parser.headings:
                match = CHAPTER.match(heading) if kind == "h3" else None
                if match:
                    chapters.append({"file": rows[-1]["file"], "chapter": int(match[1]), "title": match[2],
                                     "start_s": int(match[3]) * 3600 + int(match[4]) * 60 + int(match[5])})
    metadata = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    if every_paragraph:
        # Same file names and metadata as the first form; the metadata file is only checked.
        if (OUT / "metadata.jsonl").read_text(encoding="utf-8") != metadata:
            raise ValueError("metadata differs from metadata.jsonl; convert the first form again")
    else:
        (OUT / "metadata.jsonl").write_text(metadata, encoding="utf-8")
        with (OUT / "chapters.jsonl").open("w", encoding="utf-8") as out:
            out.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in chapters)
    report["episodes"] = len(rows)
    report["without_date"] = sum(1 for row in rows if not row["date"])
    report["without_audio"] = sum(1 for row in rows if not row["audio_url"])
    report["chapters"] = len(chapters)
    (OUT / ("conversion-every-paragraph.json" if every_paragraph else "conversion.json")).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


# MPEG audio, layer III: bit rates (kbit/s) by version and index, sample rates, samples per frame.
BITRATES = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
            2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
RATES = {1: [44100, 48000, 32000], 2: [22050, 24000, 16000], 25: [11025, 12000, 8000]}


def id3_size(head: bytes) -> int:
    if head[:3] != b"ID3":
        return 0
    size = 0
    for byte in head[6:10]:
        size = (size << 7) | (byte & 0x7F)
    return 10 + size + (10 if head[5] & 0x10 else 0)


def mp3_seconds(data: bytes, audio_bytes: int) -> tuple[float, str]:
    """Length of an MP3 from its first frame: a Xing/Info frame count, or a constant bit rate."""
    i = next(i for i in range(len(data) - 4) if data[i] == 0xFF and data[i + 1] & 0xE0 == 0xE0
             and (data[i + 1] >> 1) & 3 == 1 and (data[i + 2] >> 4) not in (0, 15) and (data[i + 2] >> 2) & 3 != 3)
    bits = (data[i + 1] >> 3) & 3
    version = {3: 1, 2: 2, 0: 25}[bits]
    bitrate = BITRATES[1 if version == 1 else 2][data[i + 2] >> 4] * 1000
    rate = RATES[version][(data[i + 2] >> 2) & 3]
    samples = 1152 if version == 1 else 576
    for tag in (b"Xing", b"Info"):
        at = data.find(tag, i, i + 200)
        if at >= 0 and data[at + 7] & 1:
            frames = int.from_bytes(data[at + 8:at + 12], "big")
            return frames * samples / rate, tag.decode().lower() + " frame count"
    return (audio_bytes - i) * 8 / bitrate, f"constant bit rate {bitrate // 1000} kbit/s"


def durations() -> None:
    log = OUT / "requests.jsonl"
    rows = [json.loads(line) for line in (OUT / "metadata.jsonl").open(encoding="utf-8")]
    found = []
    for row in rows:
        if not row["audio_url"]:
            found.append({"file": row["file"], "seconds": None, "method": "no audio file"})
            continue
        head, total = request(row["audio_url"], log, (0, 16383))
        skip = id3_size(head)
        if skip:
            head, _ = request(row["audio_url"], log, (skip, skip + 16383))
        seconds, method = mp3_seconds(head, (total or 0) - skip)
        found.append({"file": row["file"], "seconds": round(seconds, 1), "method": method, "bytes": total})
    with (OUT / "durations.jsonl").open("w", encoding="utf-8") as out:
        out.writelines(json.dumps(row) + "\n" for row in found)
    known = [row["seconds"] for row in found if row["seconds"]]
    print(f"{len(known)} of {len(found)} lectures, {sum(known) / 3600:.2f} hours")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["fetch", "convert", "durations"])
    parser.add_argument("--every-paragraph", action="store_true",
                        help="convert: write the speaker before every paragraph (text-every-paragraph/)")
    args = parser.parse_args()
    if args.step == "convert":
        convert(args.every_paragraph)
    else:
        {"fetch": fetch, "durations": durations}[args.step]()


if __name__ == "__main__":
    main()
