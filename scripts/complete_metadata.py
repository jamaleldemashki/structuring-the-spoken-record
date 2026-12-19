"""Completes the episode metadata that the first scrape left out.

The scrape of June 2026 read the episode list of historyofphilosophy.net and then each episode's
page, but stopped after 544 pages: 214 records kept only their link and menu name, with no title,
date, audio link or file name. Without a file name the corpus audit can join their transcripts
only by episode number (tier 2), and the app shows them without title and audio.

For every record without an audio link this script
  1. reads the episode's page (from the page cache, or fetched once and added to it, one request
     a second, every request logged in hop_requests.jsonl like the first scrape),
  2. takes the title from the page title and the audio link from the page's .mp3 link,
  3. takes the publication date from the podcast feeds, matched by the audio file's name, which is
     the same in the feed and on the page; no match by number or title, so nothing is guessed.
Complete records are never changed. HoP/ is only read: the completed metadata, the pages fetched
and the request log go to data/metadata/ (the page cache there is not in git).

    .venv/bin/python scripts/complete_metadata.py --feeds feed.xml hopwag2.xml [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

# Read only: the supervisor-provided folder. Everything this script fetches or writes goes to OUT.
INFOS = Path("HoP/00_infos")
SOURCE = INFOS / "hop_episodes_cache.jsonl"
FIRST_PAGES = INFOS / "hop_page_cache"
OUT = Path("data/metadata")
METADATA = OUT / "hop_episodes_completed.jsonl"
PAGES = OUT / "page_cache"
REQUESTS = OUT / "requests.jsonl"
SITE_SUFFIX = " | History of Philosophy without any gaps"
USER_AGENT = "spoken-record-metadata/1.0 (research use)"
PAUSE_S = 1.0


def cache_name(url: str) -> str:
    """The page cache's file name for a URL, as the first scrape named them."""
    p = urlparse(url)
    return re.sub(r"[^A-Za-z0-9-]", "_", p.netloc + p.path.rstrip("/")) + ".html"


def stem(url: str) -> str:
    return PurePosixPath(urlparse(url).path).stem


def read_page(url: str, dry_run: bool) -> str | None:
    for cached in (FIRST_PAGES / cache_name(url), PAGES / cache_name(url)):
        if cached.exists():
            return cached.read_text(encoding="utf-8", errors="replace")
    path = PAGES / cache_name(url)
    if dry_run:
        return None
    PAGES.mkdir(parents=True, exist_ok=True)
    time.sleep(PAUSE_S)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    entry = {"url": url, "fetched_at": datetime.now().isoformat()}
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
            entry.update(status=response.status, content_length=len(body),
                         content_type=response.headers.get("Content-Type"), cache_file=path.name)
    except Exception as error:  # logged and left incomplete; a later run tries again
        entry.update(status=getattr(error, "code", None), error=str(error)[:200])
        body = None
    with REQUESTS.open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")
    if body is None or entry.get("status") != 200:
        return None
    path.write_bytes(body)
    return body.decode("utf-8", errors="replace")


def from_page(html: str, known: set[str] = frozenset()) -> dict:
    """Title and audio link of an episode page. A page can also link other recordings (a lecture,
    an interview elsewhere): then the one link whose file is in the podcast feeds is the episode's."""
    out = {}
    if m := re.search(r"<title>([^<]+)</title>", html):
        title = m.group(1).replace(SITE_SUFFIX, "").strip()
        out["title"] = re.sub(r"&amp;", "&", title).replace("&#039;", "'").replace("&quot;", '"')
    links = sorted(set(re.findall(r"""https?://[^"'\s<>]+?\.mp3""", html)))
    if len(links) > 1 and len(in_feed := [u for u in links if stem(u) in known]) == 1:
        links = in_feed
    if len(links) == 1:
        out["audio_url"] = links[0]
        out["filename"] = PurePosixPath(urlparse(links[0]).path).name
    elif links:
        out["audio_candidates"] = links  # more than one: left for a person to decide
    return out


def feed_dates(paths: list[Path]) -> dict[str, str]:
    """Publication date of every feed item, by the stem of its audio file."""
    dates: dict[str, str] = {}
    for path in paths:
        for item in ET.parse(path).findall(".//item"):
            enclosure, when = item.find("enclosure"), item.findtext("pubDate")
            if enclosure is None or not when:
                continue
            dates[stem(enclosure.get("url", ""))] = parsedate_to_datetime(when).astimezone(timezone.utc).isoformat()
    return dates


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--feeds", type=Path, nargs="+", required=True, help="saved podcast RSS feeds")
    parser.add_argument("--dry-run", action="store_true", help="use only cached pages, write nothing")
    args = parser.parse_args()

    # Starts from the completed copy if there is one, so a second run only does what is still open.
    start = METADATA if METADATA.exists() else SOURCE
    records = [json.loads(line) for line in start.open(encoding="utf-8")]
    dates = feed_dates(args.feeds)
    todo = [r for r in records if not r.get("audio_url")]
    known = set(dates)
    done = dated = several = failed = 0
    for i, record in enumerate(todo, 1):
        html = read_page(record["link"], args.dry_run)
        found = from_page(html, known) if html else {}
        if "audio_url" in found:
            record.pop("audio_candidates", None)
            record.update(found, completed_at=datetime.now().isoformat(), completed_by="complete_metadata.py")
            if date := dates.get(stem(found["audio_url"])):
                record["pub_date"] = date
                dated += 1
            done += 1
        elif "audio_candidates" in found:
            record["audio_candidates"] = found["audio_candidates"]
            record.setdefault("title", found.get("title"))
            several += 1
        else:
            failed += 1
        if i % 25 == 0 or i == len(todo):
            print(f"[{i}/{len(todo)}] completed {done}, dated {dated}, several audio links {several}, no page or link {failed}", flush=True)

    if args.dry_run:
        print("dry run: nothing written")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = METADATA.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as out:
        for record in records:
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
    tmp.replace(METADATA)
    print(f"written {METADATA}; {SOURCE} is unchanged")


if __name__ == "__main__":
    main()
