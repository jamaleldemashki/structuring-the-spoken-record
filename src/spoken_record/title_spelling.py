"""Spellings of names from the episode titles.

The transcripts come from speech recognition, which spells a rare name the way it sounds:
"Robert Kilwordby" for Robert Kilwardby, "Grossetest" for Grosseteste. Such a name merges
with nothing and finds nothing on Wikidata. The titles of the episodes are written by hand,
so they spell the names right.

A name heard in the transcripts takes the spelling of a title only when the titles have
exactly one run of words that fits: the same number of words, all equal but one, and that
one at most one edit per five letters away (at least one edit, and both words at least five
letters long).

Only names of two or more words are corrected on their own. A single word fits too many
ordinary title words ("Beard" and "Heard", "Simplicius" and "Simplicity"). It is corrected
only when the same word was corrected inside a longer name: "Kilwordby" follows "Robert
Kilwordby". On the HoP titles every correction of a longer name was right, and every wrong
one was a single word without such support.

The correction becomes an automatic alias rule of the corpus build, so the existing
identity rules do the merging, and each rule is written to the build with the title it
came from. Nothing in an episode folder changes.
"""

import re
import unicodedata
from collections import defaultdict

from spoken_record.adapters.base import stable_id
from spoken_record.resolution import normalize_surface, rule_keys
from spoken_record.resolution_models import AliasRule

# Only proper names are corrected. Concepts are ordinary words, where a near spelling is
# usually another word.
TYPES = ("Person", "Work")
MIN_LETTERS = 5
LETTERS_PER_EDIT = 5
# Parts of a title that never run into each other: "230. A Light That Never Goes Out: Robert
# Grosseteste" gives "A Light That Never Goes Out" and "Robert Grosseteste".
TITLE_BREAKS = re.compile(r'\s+[-–—]\s+|[:;"“”()\[\]]')
NUMBER = re.compile(r"^\s*\d+\s*[.\-–]?\s*")
EDGE = "'’‘.,!?"


def clean_word(word: str) -> str:
    """A word without the punctuation around it and without a possessive ending."""
    word = word.strip(EDGE)
    for ending in ("'s", "’s"):
        if word.casefold().endswith(ending):
            word = word[:-len(ending)]
    return word.strip(EDGE)


def words(text: str) -> list[str]:
    return [w for w in (clean_word(part) for part in text.split()) if w]


def key(text_words: list[str]) -> tuple[str, ...]:
    return tuple(unicodedata.normalize("NFC", w).casefold() for w in text_words)


def edit_distance(left: str, right: str) -> int:
    """Levenshtein distance: insertions, deletions and substitutions."""
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def close(heard: str, written: str) -> bool:
    """A spelling error, not another word: near enough, and both words long enough."""
    if heard == written or min(len(heard), len(written)) < MIN_LETTERS:
        return False
    return edit_distance(heard, written) <= max(1, len(written) // LETTERS_PER_EDIT)


def title_runs(titles: list[str]) -> dict[int, dict[tuple[str, ...], tuple[str, str]]]:
    """Every run of consecutive words in a part of a title, by its number of words.
    Each run keeps its written form and the first title it was found in."""
    runs: dict[int, dict[tuple[str, ...], tuple[str, str]]] = defaultdict(dict)
    for title in titles:
        for part in TITLE_BREAKS.split(NUMBER.sub("", title)):
            written = words(part)
            for size in range(1, len(written) + 1):
                for start in range(len(written) - size + 1):
                    run = written[start:start + size]
                    runs[size].setdefault(key(run), (" ".join(run), title))
    return runs


def spelling_for(heard: tuple[str, ...], runs) -> tuple[str, str] | None:
    """The one title spelling of a heard name, or None when there is none or more than one,
    or when a title already spells it exactly this way."""
    same_size = runs.get(len(heard), {})
    if heard in same_size:
        return None
    found = {}
    for written_key, (written, title) in same_size.items():
        differing = [i for i, (a, b) in enumerate(zip(heard, written_key)) if a != b]
        if len(differing) == 1 and close(heard[differing[0]], written_key[differing[0]]):
            found.setdefault(written_key, (written, title))
    return next(iter(found.values())) if len(found) == 1 else None


def title_alias_rules(corpus_id: str, titles: list[str], mentions, reviewed: list[AliasRule]) -> list[AliasRule]:
    """Automatic alias rules: the title spelling, and every heard spelling it corrects.

    A heard name that a reviewed rule already covers is left alone. When the title spelling
    is itself a name of a reviewed rule, the automatic rule joins that rule's identity, so
    the two can't disagree.
    """
    runs = title_runs(titles)
    reviewed_keys = {(rule.type, value): rule for rule in reviewed if rule.decision == "merge"
                     for value in rule_keys(rule)}
    covered = {(rule.type, value) for rule in reviewed for value in rule_keys(rule)}
    groups: dict[tuple[str, str], dict] = {}
    found = []
    for mention in sorted(mentions, key=lambda m: m.mention_id):
        if mention.type not in TYPES:
            continue
        heard = words(mention.text)
        if not heard or (mention.type, normalize_surface(mention.text)) in covered:
            continue
        match = spelling_for(key(heard), runs)
        if match is not None:
            found.append((mention, key(heard), match))
    # The single words that a longer name corrected: heard word to written word.
    supported = {(mention.type, heard_key[i], key(words(match[0]))[i])
                 for mention, heard_key, match in found if len(heard_key) > 1
                 for i in range(len(heard_key)) if heard_key[i] != key(words(match[0]))[i]}
    for mention, heard_key, (written, title) in found:
        if len(heard_key) == 1 and (mention.type, heard_key[0], key(words(written))[0]) not in supported:
            continue
        group = groups.setdefault((mention.type, normalize_surface(written)),
                                  {"written": written, "titles": set(), "aliases": set(), "passages": set()})
        group["titles"].add(title)
        # The text as heard: alias rules compare the mention text itself.
        group["aliases"].add(mention.text)
        group["passages"].update(mention.passage_ids)
    rules = []
    for (entity_type, written_key), group in sorted(groups.items()):
        joined = reviewed_keys.get((entity_type, written_key))
        aliases = sorted({a for a in group["aliases"] if normalize_surface(a) != written_key},
                         key=lambda value: (normalize_surface(value), value))
        rules.append(AliasRule(alias_id=stable_id("alias-title", corpus_id, entity_type, written_key),
            corpus_id=corpus_id, type=entity_type,
            identity_id=joined.identity_id if joined else f"{corpus_id}-title-{entity_type.lower()}-{written_key}",
            canonical_label=joined.canonical_label if joined else group["written"], aliases=aliases,
            decision="merge", scope="corpus", evidence_passage_ids=sorted(group["passages"]),
            reviewer="automatic", reviewed_at="",
            note="spelling from the title " + " | ".join(f'"{t}"' for t in sorted(group["titles"]))))
    return rules
