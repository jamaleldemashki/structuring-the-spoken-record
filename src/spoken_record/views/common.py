"""What every view reads from the app data: topics, passages, where topics are named, and lifetimes.

The views read the same JSON the app reads (web_export.py), so what they compute always refers to
topics and passages the app can show. Topics marked generic by the filters are left out, and so
are names used as an example of something else (roles.py, "Hiawatha" the giraffe), which are not
the people their type says, and identities marked for review whose counts would describe a mixture
of people (identity_review.py, `exclude`). How many of each were left out is part of every view's
contract (CONTRACTS).
"""

from collections import Counter, defaultdict

import numpy as np


def left_out(entity: dict) -> str | None:
    """Why the views leave an entity out of their populations, or None."""
    if entity.get("generic"):
        return "generic"
    if entity.get("role"):
        return "example_name"
    if (entity.get("review") or {}).get("exclude_from_views"):
        return "identity_under_review"
    return None


class Archive:
    def __init__(self, data: dict):
        reasons = {e["id"]: left_out(e) for e in data["entities.json"]}
        self.left_out = dict(sorted(Counter(r for r in reasons.values() if r).items()))
        self.entities = [e for e in data["entities.json"] if reasons[e["id"]] is None]
        self.entity = {e["id"]: e for e in self.entities}
        self.passages = data["passages.json"]
        self.passage = {p["id"]: p for p in self.passages}
        self.episodes = data["episodes.json"]
        self.edges = [g for g in data["edges.json"]
                      if g["source"] in self.entity and g["target"] in self.entity and g["source"] != g["target"]]
        # The relations between two ideas that attributed claims give are experimental: the views
        # do not draw conclusions from them (web_export.claim_edges).
        self.relations = [g for g in self.edges if g["kind"] == "relation" and not g.get("experimental")]
        self.together = [g for g in self.edges if g["kind"] == "co_discussed"]
        # Every topic named in each passage, with where.
        self.named = defaultdict(list)
        for e in self.entities:
            for o in e["occurrences"]:
                self.named[o["passage_id"]].append((o["start"], o["end"], e["id"]))
        self.topics_in = {p: {t for *_, t in spans} for p, spans in self.named.items()}
        self.passages_of = {e["id"]: sorted({o["passage_id"] for o in e["occurrences"]}) for e in self.entities}

    def of_type(self, *types: str) -> list[dict]:
        return [e for e in self.entities if e["type"] in types]

    def dated(self, entity_id: str) -> bool:
        return bool(self.entity[entity_id].get("life"))

    def middle(self, entity_id: str) -> float | None:
        """The middle of a life from the years that are known: both, or only the start or the
        end (Wikidata can know a death year without a birth year). None when neither is known."""
        life = self.entity[entity_id].get("life") or {}
        known = [year for year in (life.get("start"), life.get("end")) if year is not None]
        return sum(known) / len(known) if known else None


def sentence_at(text: str, char: int) -> str:
    """The sentence around a character."""
    start = max(text.rfind(".", 0, char), text.rfind("?", 0, char), text.rfind("!", 0, char)) + 1
    ends = [x for x in (text.find(".", char), text.find("?", char), text.find("!", char)) if x >= 0]
    return text[start:(min(ends) if ends else len(text) - 1) + 1].strip()


def unit(vectors) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=float)
    return vectors / np.maximum(1e-9, np.linalg.norm(vectors, axis=-1, keepdims=True))


def rounded(value: float, places: int = 3) -> float:
    return round(float(value), places)


class Unavailable(Exception):
    """A view that the archive does not allow: too few concepts for a map, no dated people, ...
    It says why and what the view would need, and build_views writes that instead of a result.
    Only this is caught there; any other error still stops the build."""

    def __init__(self, reason: str, **needs):
        super().__init__(reason)
        self.reason, self.needs = reason, needs

    def record(self) -> dict:
        return {"unavailable": {"reason": self.reason, "needs": self.needs}}


CONTRACT_VERSION = "view-contract/1"

# What every view states about itself, in the same fields, so a reader (and the thesis) can see
# what a number counts, what it rests on, whom it covers and what it cannot say. The views
# describe how the podcast discusses its subjects; none of them is a finding about history.
CONTRACTS = {
    "centuries.json": {
        "describes": "people placed by when they lived, and which of them the podcast names together or relates",
        "unit": "a pair of people and the passages naming both, or a stated relation between them",
        "evidence": "passages naming both; relations stated in a passage and supported by the check model",
        "uncertainty": "lifetimes are Wikidata's and may be approximate; being named together is not a relation",
        "does_not_show": ["influence", "agreement", "importance"]},
    "genealogy.json": {
        "describes": "who the podcast says built on or argued against whom",
        "unit": "a stated relation between two people",
        "evidence": "relations stated in a passage and supported by the check model",
        "uncertainty": "each line is checked against both lifetimes and flagged, never dropped, when they do not fit",
        "does_not_show": ["relations the podcast does not state", "relations inferred from being named together"]},
    "fingerprints.json": {
        "describes": "the areas{of_subject} a thinker is discussed with, against what their own episodes would lead one to expect",
        "unit": "a passage naming the thinker, weighted by the areas of the concepts named near them",
        "evidence": "concepts in the same or an adjacent sentence as the thinker",
        "uncertainty": "small profiles are pulled towards the expectation; thin areas are marked",
        "does_not_show": ["what the thinker held", "how important they are"]},
    "concepts-in-time.json": {
        "describes": "how much a concept is discussed in each period of history, and whether its wording differs between periods",
        "unit": "a passage, placed by the lifetimes of the dated people it names; a sentence naming the concept",
        "evidence": "sentences naming the concept, compared by their mean vectors",
        "uncertainty": "permutation tests that move whole episodes, adjusted for the many tests (Benjamini-Hochberg q)",
        "does_not_show": ["a change in meaning", "when an episode was published"]},
    "atlas.json": {
        "describes": "concepts laid out by how alike they are in name, context and company, with regions and bridges",
        "unit": "a concept named in enough passages",
        "evidence": "names, the passages around them and how they are named together",
        "uncertainty": "the layout keeps only part of each neighbourhood (trustworthiness and continuity are given)",
        "does_not_show": ["historical influence", "exact distances"]},
    "table.json": {
        "describes": "the thinkers most discussed with a concept, and what the podcast states about their position",
        "unit": "a thinker and a concept, with the passages naming both or stating a relation",
        "evidence": "relations with the thinker as subject, stated in a passage and supported by the check model",
        "uncertainty": "only predicates that state a direction give a stance; the rest stay unspecified or undetermined",
        "does_not_show": ["a position the extraction could not read", "agreement inferred from being named together"]},
}


def contract(name: str, archive: "Archive", subject: str | None = None) -> dict:
    """The contract of one view file, with the population the archive left out. ``subject`` is
    what the areas divide (AreasConfig.subject), named where a contract speaks of areas."""
    of_subject = f" of {subject}" if subject else ""
    return {"version": CONTRACT_VERSION, **{k: v.replace("{of_subject}", of_subject) if isinstance(v, str) else v
                                           for k, v in CONTRACTS[name].items()},
            "population": {"topics": len(archive.entities), "left_out": archive.left_out}}
