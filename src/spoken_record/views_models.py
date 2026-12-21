"""Settings for the analytical views of the app (views/).

Every number that changes what the views show is here, so a view can be rebuilt with other
settings and the settings travel with the build. The two vocabularies in this file, the areas
of philosophy and the periods of history, are inputs to the methods, not results: the areas are
the top level of the PhilPapers taxonomy, each described by its usual terms, and the periods are
the conventional divisions used to group the material. Which concept falls in which area, and
which passage in which period, is computed (views/areas.py, views/history.py).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class CenturiesConfig(Frozen):
    """People named in the same passages, placed by when they lived."""
    types: list[str] = ["Person"]
    min_shared_passages: int = Field(default=2, ge=1)
    evidence_per_pair: int = Field(default=12, ge=1)
    # Stated relations of these predicates are drawn as disagreement.
    against: list[str] = ["criticized", "rejected"]


class GenealogyConfig(Frozen):
    """Stated relations of descent. In each predicate the subject is the later thinker."""
    builds_on: list[str] = ["influenced_by", "student_of", "commented_on"]
    against: list[str] = ["criticized", "rejected"]
    types: list[str] = ["Person"]
    evidence_per_line: int = Field(default=4, ge=1)
    # Chronology checks (views/genealogy.py). They flag a line, never drop it.
    contemporary: list[str] = ["student_of"]
    reversed_margin: int = Field(default=25, ge=0)


class Area(Frozen):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str
    terms: list[str] = Field(min_length=3)


class AreasConfig(Frozen):
    """Concepts placed in areas, and each thinker's profile over the areas."""
    taxonomy: str
    areas: list[Area] = Field(min_length=2)
    # A concept whose name matches this names a tradition, not a theme, and is left out. What
    # counts as a tradition belongs to the subject, so there is no default: HoP's settings name
    # "...philosophy", "...ism", "...ist(s)", "...tradition" and "...thought".
    tradition_pattern: str | None = None
    # The subject the areas divide ("philosophy"), named in what the view says it describes.
    subject: str | None = None
    # Placement by meaning needs the best area to beat the second by this much (cosine).
    margin: float = Field(default=0.03, ge=0)
    # Closeness to an area: the mean of the k terms nearest to the concept.
    nearest_terms: int = Field(default=3, ge=1)
    # Weight of the name and of the sentences the concept is used in.
    name_weight: float = Field(default=0.5, ge=0, le=1)
    usage_sentences: int = Field(default=12, ge=1)
    # Profiles: thinkers named at least this often, in this many passages that have an area.
    min_mentions: int = Field(default=8, ge=1)
    min_passages: int = Field(default=3, ge=1)
    # Pseudo-passages that pull a small profile towards its expectation (shrinkage).
    alpha: float = Field(default=5, ge=0)
    # Expectation: the thinker's own episodes' mix, with this share of the whole archive.
    archive_share: float = Field(default=0.15, ge=0, le=1)
    # An area with fewer passages than this is drawn as uncertain.
    thin_passages: int = Field(default=3, ge=1)
    concepts_per_area: int = Field(default=12, ge=1)
    quotes_per_area: int = Field(default=3, ge=1)
    # Which concepts of a passage count for a thinker named in it: those within `max_sentence_gap`
    # sentences of the thinker ("near"), or all of them ("passage", the rule before 2026-12).
    attribution: Literal["near", "passage"] = "near"
    max_sentence_gap: int = Field(default=1, ge=0, le=1)


class Period(Frozen):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    label: str
    start: int
    end: int


class HistoryConfig(Frozen):
    """Concepts over historical time: the time of the material, not of the broadcast."""
    periods: list[Period] = Field(min_length=2)
    min_dated_passages: int = Field(default=4, ge=1)
    min_sentence_words: int = Field(default=5, ge=1)
    min_sentences: int = Field(default=6, ge=2)
    permutations: int = Field(default=1000, ge=10)
    controls: int = Field(default=300, ge=10)
    seed: int = 7
    # What a permutation moves: all sentences of an episode in a period together ("episode"), or
    # each sentence on its own ("sentence", before 2026-12). See views/history.py.
    permutation_unit: Literal["episode", "sentence"] = "episode"
    # A period with fewer placed passages than this is marked: its shares rest on few passages.
    few_passages: int = Field(default=30, ge=1)


class ConnectConfig(Frozen):
    """Paths between two things on the atlas, found in the app when someone asks for them.

    A link is a step if the podcast states it, or names the two together in two or more
    passages with a weight of at least `strong_link`. Its cost is 1 / weight, plus
    `hub_penalty` x log(1 + links) for each topic passed through, so a path is not just
    "both are named with Aristotle". Broad terms are never steps. Each next path avoids the
    middle steps of the ones before.
    """
    strong_link: float = Field(default=1.0, ge=0)
    max_steps: int = Field(default=5, ge=1)
    hub_penalty: float = Field(default=0.12, ge=0)
    alternatives: int = Field(default=3, ge=1)


class AtlasConfig(Frozen):
    """A terrain of concepts, with the other topics placed among them, and its bridges."""
    min_passages: int = Field(default=2, ge=1)
    # Likeness of two concepts: names, what is said around them, how they are named together.
    weights: dict[Literal["name", "context", "together"], float] = {"name": 0.4, "context": 0.3, "together": 0.3}
    stated_relation_weight: float = Field(default=2, ge=0)
    perplexity: float = Field(default=20, gt=1)
    seed: int = 1
    neighbours: int = Field(default=10, ge=2)
    graph_neighbours: int = Field(default=8, ge=2)
    resolutions: list[float] = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2]
    max_regions: int = Field(default=8, ge=2)
    min_region: int = Field(default=6, ge=2)
    community_seed: int = 7
    # A region is named by an area only when it leads with this share and margin.
    area_lead_share: float = Field(default=0.4, ge=0, le=1)
    area_lead_ratio: float = Field(default=1.5, ge=1)
    placed_types: list[str] = ["Person", "School", "Work"]
    anchors: int = Field(default=8, ge=1)
    spacing: float = Field(default=16, ge=0)
    spacing_rounds: int = Field(default=80, ge=0)
    min_subregion: int = Field(default=4, ge=2)
    # Bridges: participation over territories, beyond what the number of passages predicts,
    # stable over several link weightings and territory definitions.
    bridge_min_passages: int = Field(default=4, ge=1)
    bridge_top: int = Field(default=30, ge=1)
    alternative_resolutions: list[float] = [0.6, 1.0, 1.3]
    shrinkage: float = Field(default=3, ge=0)
    # Betweenness is reported next to the bridges for comparison only (views/centrality.py): exact
    # for research builds, an estimate from sampled sources, or not computed. It never changes
    # which topics are bridges.
    betweenness: Literal["exact", "sampled", "off"] = "exact"
    betweenness_samples: int = Field(default=500, ge=1)
    betweenness_seed: int = 7
    evidence_per_link: int = Field(default=2, ge=1)
    passages_per_mark: int = Field(default=12, ge=1)
    connect: ConnectConfig = ConnectConfig()


class TableConfig(Frozen):
    """The Philosophers' Table: the thinkers most discussed with a concept, and what the podcast
    states about their position on it (views/table.py).

    A seat goes to a topic of `seat_types` that is linked to Wikidata, has a known lifetime and is
    not living (in a podcast archive the living people named are mostly scholars, guests and the
    host, and an unlinked or undated "person" is often a misreading or a figure of fiction). Seats
    are ranked by the distinct passages that name both, or that state a relation between them.

    Stance comes only from stated relations with the thinker as subject and the concept as object,
    of a verified status. Each predicate is mapped to a stance here; anything else, and being named
    together however often, says nothing about a position, so it gives "undetermined".
    """
    seat_types: list[str] = ["Person"]
    centre_types: list[str] = ["Concept"]
    seats: int = Field(default=10, ge=1)
    require_link: bool = True
    require_lifetime: bool = True
    exclude_living: bool = True
    # A thinker without a stated position needs this many passages naming both to be seated.
    min_shared_passages: int = Field(default=2, ge=1)
    # Concepts offered: the most discussed, each named in at least this many passages and with at
    # least `min_seated` thinkers to seat.
    max_concepts: int = Field(default=200, ge=1)
    min_concept_passages: int = Field(default=10, ge=1)
    min_seated: int = Field(default=3, ge=1)
    statuses: list[str] = ["nli_supported"]
    # What each predicate says about the thinker's position (views/table.py). Only predicates that
    # state a direction are supportive or critical; putting an idea forward and holding an
    # undirected view are kept apart from both.
    supportive: list[str] = []
    critical: list[str] = ["rejected"]
    introduced: list[str] = ["introduced"]
    unspecified: list[str] = ["view_on"]
    # Stated relations between two seated thinkers of these predicates are drawn as disagreement,
    # the others as a line of thought (the app draws them from the archive's relations).
    against: list[str] = ["criticized", "rejected"]
    evidence_per_seat: int = Field(default=10, ge=1)
    evidence_per_relation: int = Field(default=4, ge=1)
    # Thinkers beyond the seats who can take the free seat, with fewer passages each.
    max_guests: int = Field(default=60, ge=0)
    evidence_per_guest: int = Field(default=4, ge=1)


class ViewsConfig(Frozen):
    schema_version: Literal[1] = 1
    centuries: CenturiesConfig = CenturiesConfig()
    genealogy: GenealogyConfig = GenealogyConfig()
    areas: AreasConfig
    history: HistoryConfig
    atlas: AtlasConfig = AtlasConfig()
    table: TableConfig = TableConfig()
