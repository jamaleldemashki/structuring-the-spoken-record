"""Data models for the automatic identity refinement stage."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from spoken_record.models import EntityType
from spoken_record.models import Record


RetrievalMethod = Literal[
    "exact_key",
    "person_name_containment",
    "person_initial_alignment",
    "person_name_block",
    "person_surname_variant",
    "fuzzy_surface",
    # The two were already merged as one entity inside an episode.
    "same_episode_entity",
    # A first name and the one full name in the episode that starts with it ("Alexander" and
    # "Alexander of Hales").
    "person_first_name",
]

Contradiction = Literal[
    "conflicting_numbers",
    "conflicting_person_qualifier",
    "conflicting_person_forename",
    "conflicting_reviewed_identity",
]


class IdentityRefinementConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    candidate_types: list[EntityType]
    merge_methods: list[RetrievalMethod]
    fuzzy_similarity_floor: float = Field(ge=0, le=1)
    person_surname_similarity_floor: float = Field(default=.9, ge=0, le=1)
    merge_threshold: float = Field(ge=0, le=1)
    minimum_context_similarity: float = Field(ge=0, le=1)
    surface_weight: float = Field(ge=0, le=1)
    lexical_context_weight: float = Field(ge=0, le=1)
    neighbor_weight: float = Field(ge=0, le=1)
    block_conflicting_numbers: bool = True
    separate_incompatible_person_names: bool = True
    maximum_component_entities: int = Field(ge=2)
    # Every two names of one merged entity must fit each other by form (identity_refinement.names_fit),
    # so a shared short name cannot chain "Prophet Muhammad" and "Muhammad ibn al-Lait" into one
    # person, and a short name that fits two such names joins neither. Off keeps the older rule,
    # under which only an explicit separate decision stopped a chain.
    require_fitting_names: bool = False
    # Two person names that differ only in particles ("de" and "of") or in words at least this alike
    # (SequenceMatcher ratio) are spelling variants, not two people, so they get no separate decision
    # and a shared confident Wikidata item can join them ("William of Occam", "William of Ockham").
    # None: every difference separates, as before.
    person_variant_similarity_floor: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def valid_values(self) -> Self:
        if len(set(self.candidate_types)) != len(self.candidate_types):
            raise ValueError("duplicate candidate type")
        if len(set(self.merge_methods)) != len(self.merge_methods):
            raise ValueError("duplicate merge method")
        if abs(self.surface_weight + self.lexical_context_weight + self.neighbor_weight - 1) > 1e-9:
            raise ValueError("refinement score weights must sum to one")
        return self


class IdentityCandidateDecision(Record):
    candidate_id: str
    type: EntityType
    left_corpus_entity_id: str
    right_corpus_entity_id: str
    left_label: str
    right_label: str
    episode_ids: list[str] = Field(min_length=1)
    retrieval_methods: list[RetrievalMethod] = Field(min_length=1)
    surface_similarity: float = Field(ge=0, le=1)
    lexical_context_similarity: float = Field(ge=0, le=1)
    neighbor_similarity: float = Field(ge=0, le=1)
    combined_score: float = Field(ge=0, le=1)
    contradictions: list[Contradiction] = Field(default_factory=list)
    decision: Literal["merge", "separate", "abstain"]
    reason: str
    evidence_passage_ids: list[str] = Field(min_length=1)
    method: Literal["indexed-name-tfidf-context-v1"] = "indexed-name-tfidf-context-v1"


class EntityRedirect(Record):
    from_corpus_entity_id: str
    to_corpus_entity_id: str
    candidate_ids: list[str] = Field(min_length=1)
    reason: Literal["provisional_automatic_merge", "same_wikidata_item"] = "provisional_automatic_merge"
