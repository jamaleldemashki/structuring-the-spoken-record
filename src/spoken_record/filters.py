"""Filters that need several episodes: boilerplate sentences, generic terms and example names
(the last in roles.py, because it needs a parser and the passage model).

Both only decide what counts as evidence in the graph and what the app shows. They never
change a transcript, an episode folder or an entity.

**Boilerplate**: intros, sponsor lines and sign-offs that come back in many episodes ("Hi,
I'm Peter Adamson, and you're listening to the History of Philosophy podcast, brought to you
with the support of ..."). A sentence counts as boilerplate when most of its five-word
sequences also occur in several other chosen episodes. Small changes (a new sponsor, the
episode title) don't stop that. When the corpus mixes several series, each with its own intro,
the count is made within each series (``group_by_facet``), so a small series is not measured
against the size of the whole selection. Mentions inside such a sentence are not evidence, and the
related-passage ranking leaves the sentence out.

**Generic terms**: words like "philosopher" or "woman" that the model tagged as a name. For
types that are names (Person, Place, Work, Language) an entity whose every spelling is
lowercase is generic. How often a term comes up is no sign: in a philosophy podcast "soul"
and "intellect" are in many episodes because they are the topic. Generic entities stay in
the graph and in search, but get no edges in the app.
"""

import math
import re
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from spoken_record.models import EntityType
from spoken_record.passages import sentence_boundaries
from spoken_record.roles import ExampleConfig

WORD = re.compile(r"[^\W_]+", re.UNICODE)


class BoilerplateConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    shingle_words: int = Field(default=5, ge=2)
    # A five-word sequence is repeated when it occurs in this many episodes, or in this share
    # of the chosen episodes if that is more.
    min_episodes: int = Field(default=2, ge=2)
    min_episode_share: float = Field(default=0.1, ge=0, le=1)
    # Share of a sentence's sequences that must be repeated.
    covered_share: float = Field(default=0.8, gt=0, le=1)
    min_sentence_words: int = Field(default=6, ge=1)
    # Episode facet that names the series (e.g. "sub_show"). Repetition is then counted within
    # each series, with the share taken of that series' episodes. None: one group.
    group_by_facet: str | None = None


class GenericConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    # Groups and schools are left out on purpose: in English they are often written in
    # lowercase ("the scholastics", "black nationalists").
    proper_name_types: list[EntityType] = Field(default_factory=lambda: ["Person", "Place", "Work", "Language"])


class FiltersConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    boilerplate: BoilerplateConfig = Field(default_factory=BoilerplateConfig)
    generic: GenericConfig = Field(default_factory=GenericConfig)
    # Names used for an example that is not what their type says (roles.py). None: not checked.
    examples: ExampleConfig | None = None


def sentences(transcript, language: str) -> list[tuple[int, int]]:
    bounds = sentence_boundaries(transcript.text, language)
    return list(zip(bounds, bounds[1:])) if bounds else [(0, len(transcript.text))]


def shingles(words: list[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + size]) for i in range(len(words) - size + 1)}


def boilerplate_spans(bundles, settings: BoilerplateConfig,
                      spans: dict[str, list[tuple[int, int]]] | None = None) -> dict[str, list[tuple[int, int]]]:
    """Character ranges of boilerplate sentences, per transcript version. ``spans`` are the sentences
    of each transcript version (sentences.transcript_spans); without them the text is split here."""
    def group(bundle):
        return bundle.episode.facets.get(settings.group_by_facet) if settings.group_by_facet else None

    parts = {}
    seen = defaultdict(set)
    sizes = defaultdict(int)
    for bundle in bundles:
        transcript = bundle.transcript
        key = group(bundle)
        sizes[key] += 1
        rows = []
        units = spans[transcript.transcript_version_id] if spans is not None else \
            sentences(transcript, bundle.episode.language)
        for start, end in units:
            words = [w.casefold() for w in WORD.findall(transcript.text[start:end])]
            found = shingles(words, settings.shingle_words) if len(words) >= settings.min_sentence_words else set()
            rows.append((start, end, found))
            for shingle in found:
                seen[(key, shingle)].add(bundle.episode.episode_id)
        parts[transcript.transcript_version_id] = (key, rows)
    needed = {key: max(settings.min_episodes, math.ceil(settings.min_episode_share * size))
              for key, size in sizes.items()}
    result = {}
    for transcript_id, (key, rows) in parts.items():
        result[transcript_id] = [(start, end) for start, end, found in rows if found and
                                 sum(len(seen[(key, s)]) >= needed[key] for s in found)
                                 >= settings.covered_share * len(found)]
    return result


def inside(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    return any(a <= start and end <= b for a, b in spans)


def case_attested(assignments, mentions, reliable_transcripts: set[str]) -> set[str]:
    """Corpus entities named at least once in a transcript whose capitalisation can be relied on
    (sentences.capitalisation). Only for them does a spelling without capitals mean anything: in a
    transcript written all in lowercase every name is lowercase."""
    reliable = {m.mention_id for m in mentions if m.transcript_version_id in reliable_transcripts}
    return {a.corpus_entity_id for a in assignments if a.mention_id in reliable}


def generic_entities(entities, settings: GenericConfig, attested: set[str] | None = None) -> set[str]:
    """Entities of a name type spelled without any capital. With ``attested`` (case_attested), only
    entities named in a transcript with reliable capitals are judged; the others are not generic."""
    return {entity.corpus_entity_id for entity in entities
            if entity.type in settings.proper_name_types
            and (attested is None or entity.corpus_entity_id in attested) and not any(
                character.isupper() for surface in entity.observed_surfaces for character in surface)}
