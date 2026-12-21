"""Discourse roles: names the archive uses for something other than what their type says.

A podcast about ideas often gives an example a name. In History of Philosophy "Hiawatha" is a
giraffe that stands for any individual ("a given individual giraffe such as Hiawatha", "Hiawatha
the Giraffe"), in 22 episodes. The entity recognizer types the name as a person, the linker finds
the Iroquois leader of that name, and the relation extraction states that Bernard "criticized"
Hiawatha. Nothing in the name tells these apart; the sentences do.

The check reads the sentences an entity is named in, with the part-of-speech tags and the
dependency parse of spaCy's English model (``en_core_web_sm``, already used for the term keys):

  category    the common noun a sentence uses for the name: an apposition ("Hiawatha the
              giraffe"), "a giraffe such as Hiawatha" or "like Hiawatha", "Hiawatha is a giraffe";
  recurring   one category noun names the entity in at least ``min_sentences`` sentences of at
              least ``min_episodes`` episodes, and in at least ``min_share`` of all its category
              sentences; scattered nouns ("Aristotle, the text", "Socrates, an animal") are how
              any person is talked about and do not count;
  not a word  that noun is not a word for a person: its MPNet vector (the passage model of the
  for one     build) is closer to the phrases in ``other_phrases`` ("an animal", "an object", "a
              thing") than to those in ``person_phrases`` ("a person", "a human being").

An entity that passes all three is marked ``example`` with the noun and the passages as evidence.
It stays in the graph, in search and with its passages, but the app does not show its Wikidata
link, life or image, draws no named relations to it, and the analytical views leave it out.
A real person used in examples ("Groucho smokes cigars") is not marked: their category nouns are
words for a person, and the link to them is right.

Marks are suggestions made by rules over two models; none of them is reviewed.
"""

from collections import Counter, defaultdict
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from spoken_record.models import EntityType

ROLE_METHOD = "category-noun-parse-mpnet/1"


class ExampleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    types: list[EntityType] = Field(default_factory=lambda: ["Person"])
    # Entities with fewer mentions outside boilerplate are not read; they have too few sentences.
    min_mentions: int = Field(default=3, ge=1)
    min_sentences: int = Field(default=3, ge=1)
    min_episodes: int = Field(default=2, ge=1)
    min_share: float = Field(default=0.5, gt=0, le=1)
    parser: Literal["en_core_web_sm"] = "en_core_web_sm"
    person_phrases: list[str] = Field(default_factory=lambda: ["a person", "a human being", "someone"], min_length=1)
    other_phrases: list[str] = Field(default_factory=lambda: ["an animal", "an object", "a thing"], min_length=1)


def category_nouns(doc, start: int, end: int) -> list[str]:
    """Lemmas of the common nouns that name the span from ``start`` to ``end`` in a parsed sentence."""
    span = doc.char_span(start, end, alignment_mode="expand")
    if span is None:
        return []
    root, out = span.root, []
    for child in root.children:
        if child.dep_ == "appos" and child.pos_ == "NOUN":
            out.append(child.lemma_.lower())
    if root.dep_ == "appos" and root.head.pos_ == "NOUN":
        out.append(root.head.lemma_.lower())
    # "a giraffe such as Hiawatha", "a giraffe like Hiawatha"
    if root.dep_ == "pobj" and root.head.lower_ in ("as", "like"):
        noun = root.head.head
        if noun.lower_ == "such":
            noun = noun.head
        if noun.pos_ == "NOUN":
            out.append(noun.lemma_.lower())
    # "Hiawatha is a giraffe"
    if root.dep_ == "nsubj" and root.head.lemma_ == "be":
        out.extend(c.lemma_.lower() for c in root.head.children if c.dep_ == "attr" and c.pos_ == "NOUN")
    return out


def sentence_of(text: str, bounds: list[int], start: int) -> tuple[int, int]:
    """The sentence of ``text`` (with ``bounds`` from passages.sentence_boundaries) holding ``start``."""
    if not bounds:
        return 0, len(text)
    for a, b in zip(bounds, bounds[1:]):
        if a <= start < b:
            return a, b
    return bounds[-2], bounds[-1]


def load_parser(name: str):
    import spacy
    return spacy.load(name, disable=["ner"])


def example_roles(nodes: list[dict], passages: dict[str, dict], config: ExampleConfig, encode, parse=None) -> list[dict]:
    """The entities marked ``example``, one record each. ``nodes`` are graph nodes (with their
    mentions outside boilerplate), ``passages`` the graph passages by ID, ``encode`` the passage
    encoder of the build (texts to records with a "vector"), ``parse`` a spaCy pipeline (loaded
    from ``config.parser`` when not given). A passage may carry its sentence ``bounds``
    (sentences.passage_bounds) and its episode's ``language``; the parse is English, so passages in
    another language are left out (languages.SUPPORT)."""
    from spoken_record.languages import processing_language, supports
    from spoken_record.passages import sentence_boundaries

    wanted = [n for n in nodes if n["type"] in config.types and len(n["mentions"]) >= config.min_mentions
              and not n.get("generic")]
    if not wanted:
        return []
    bounds = {}
    jobs = []  # (entity id, passage id, sentence text, start, end) per distinct sentence and mention
    for node in wanted:
        seen = set()
        for m in node["mentions"]:
            pid = m["passage_id"]
            text = passages[pid]["text"]
            language = passages[pid].get("language", "en")
            if not supports("discourse_roles", processing_language(language)):
                continue
            if pid not in bounds:
                bounds[pid] = passages[pid]["bounds"] if "bounds" in passages[pid] else sentence_boundaries(text, language)
            a, b = sentence_of(text, bounds[pid], m["start"])
            if (pid, a) in seen:
                continue
            seen.add((pid, a))
            jobs.append((node["id"], pid, text[a:b], m["start"] - a, min(m["end"], b) - a))
    parse = parse or load_parser(config.parser)
    found = defaultdict(list)  # per entity: (noun, passage id) pairs
    for (entity_id, pid, _, start, end), doc in zip(jobs, parse.pipe((job[2] for job in jobs), batch_size=64)):
        for noun in category_nouns(doc, start, end):
            found[entity_id].append((noun, pid))
    episode_of = {pid: p["episode_id"] for pid, p in passages.items()}
    candidates = {}
    for entity_id, rows in found.items():
        counts = Counter(noun for noun, _ in rows)
        noun, n = min(counts.items(), key=lambda item: (-item[1], item[0]))
        where = sorted({pid for word, pid in rows if word == noun})
        episodes = {episode_of[pid] for pid in where}
        if n >= config.min_sentences and len(episodes) >= config.min_episodes and n >= config.min_share * len(rows):
            candidates[entity_id] = (noun, n, len(rows), where, len(episodes))
    if not candidates:
        return []
    nouns = sorted({noun for noun, *_ in candidates.values()})
    vectors = np.array([row["vector"] for row in encode([f"a {noun}" for noun in nouns]
                                                         + config.person_phrases + config.other_phrases)])
    k, p = len(nouns), len(config.person_phrases)
    person, other = vectors[k:k + p].mean(0), vectors[k + p:].mean(0)
    lean = {noun: float(vectors[i] @ person - vectors[i] @ other) for i, noun in enumerate(nouns)}
    out = []
    for entity_id, (noun, n, total, where, episodes) in sorted(candidates.items()):
        if lean[noun] >= 0:
            continue
        out.append({"corpus_entity_id": entity_id, "role": "example", "noun": noun, "sentences": n,
                    "category_sentences": total, "episodes": episodes, "person_lean": round(lean[noun], 4),
                    "evidence": where, "method": ROLE_METHOD})
    return out
