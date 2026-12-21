"""Settings and records of the discourse step: what a sentence does with what it names (master
plan 4.3) and the bounded claims it attributes to someone (4.4). See discourse.py and claims.py."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from spoken_record.models import Record

# What a sentence does with a relation it seems to state, in the order in which one reading wins
# over another when several cues are present (discourse.function_of).
Function = Literal["hypothetical_example", "analogy", "rhetorical_comparison", "enumeration", "objection",
                   "reported_disagreement", "negation", "quotation", "narrator_interpretation",
                   "philosophical_attribution", "historical_assertion"]
FUNCTIONS: tuple[str, ...] = Function.__args__
CueKind = Literal["comparison", "analogy", "hypothetical", "enumeration", "objection", "disagreement",
                  "negation", "quotation", "narrator", "attribution", "designation", "possessor", "qualification"]
Family = Literal["attributed_causation", "necessary_condition", "proposition_stance"]


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Lexicon(Frozen):
    """The words the rules look for, as spaCy lemmas in lower case. They belong to one language,
    so they are settings and not code."""
    reporting_verbs: list[str]
    comparison_prepositions: list[str]
    # Of those, the ones that share a view ("like X, Y thinks") and the ones that contrast ("unlike X").
    shared_view_prepositions: list[str]
    contrast_prepositions: list[str]
    comparison_heads: list[str]
    analogy_nouns: list[str]
    analogy_marks: list[str]
    hypothetical_verbs: list[str]
    hypothetical_cues: list[str]
    designation_nouns: list[str]
    designation_verbs: list[str]
    # Verbs that name something through "as" ("known as", "referred to as").
    designation_as_verbs: list[str]
    reciprocal_verbs: list[str]
    objection_words: list[str]
    target_prepositions: list[str]
    generic_subjects: list[str]
    disagreement_words: list[str]
    party_prepositions: list[str]
    narrator_subjects: list[str]
    narrator_phrases: list[str]
    hedges: list[str]
    quantifiers: list[str]
    modals: list[str]
    negative_determiners: list[str]
    cause_verbs: list[str]
    origin_verbs: list[str]
    requirement_verbs: list[str]
    necessity_adjectives: list[str]
    agreement_verbs: list[str]
    acceptance_verbs: list[str]
    rejection_verbs: list[str]
    proposition_nouns: list[str]
    quotation_words: list[str]


class Competing(Frozen):
    """The second hypothesis a comparison cue is checked with: the two are only compared. Entailed
    at or above the threshold, the comparison reading stands; below it the cue is taken to be about
    something else in the sentence (discourse.confirm_comparisons)."""
    template: str = "{subject} is compared with {object}."
    threshold: float = Field(default=0.5, ge=0, le=1)


class ClaimSettings(Frozen):
    """Bounded claim extraction (claims.py): which families run, the hypotheses of the concept
    relations they can give, and how far a pronoun's name may be for the check."""
    families: list[Family] = ["attributed_causation", "necessary_condition", "proposition_stance"]
    # The predicate each family gives between two concepts, if any (the registry defines them).
    concept_predicates: dict[str, str] = {"attributed_causation": "causes", "necessary_condition": "necessary_for"}
    templates: dict[str, str] = {"causes": "{object} can be caused by {subject}.",
                                 "necessary_for": "{subject} is necessary for {object}."}
    attributed_prefix: str = "According to {source}, "
    max_antecedent_sentences: int = Field(default=4, ge=1)
    max_proposition_characters: int = Field(default=400, ge=20)


class DiscourseConfig(Frozen):
    schema_version: Literal[1] = 1
    language: str = "en"
    parser: Literal["en_core_web_sm"] = "en_core_web_sm"
    parser_version: str = "3.8.0"
    lexicon: Lexicon
    # Functions whose evidence does not state the relation (an analogy, an example, a list).
    # "reported_disagreement" states an argument, so it is assertive for predicates that are one.
    non_assertive: list[Function] = ["hypothetical_example", "analogy", "rhetorical_comparison", "enumeration",
                                     "objection", "negation"]
    assertive_for_arguments: list[Function] = ["reported_disagreement"]
    competing: Competing = Competing()
    claims: ClaimSettings = ClaimSettings()


class Span(Frozen):
    text: str
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)


class Cue(Frozen):
    kind: CueKind
    text: str
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    # Which end of the relation the cue is about, if one.
    endpoint: Literal["head", "tail"] | None = None


class CompetingCheck(Frozen):
    hypothesis: str
    entailment: float = Field(ge=0, le=1)
    contradiction: float = Field(ge=0, le=1)
    confirmed: bool


class RelationReading(Record):
    """What the focal sentence of one relation candidate does with the two it names."""
    candidate_id: str
    episode_id: str
    sentence_id: str | None
    function: Function
    cues: list[Cue]
    # Ends that are a title or a name of something ("honoured with the title the Second Master").
    designation: list[Literal["head", "tail"]]
    # Both ends belong to one coreference cluster: the sentence speaks of one referent twice.
    same_cluster: bool
    # Both ends are subjects of one verb of holding a view ("Like Plato, Blund argues that ...").
    shared_view: bool = False
    attribution: Span | None = None
    qualifications: list[Span] = Field(default_factory=list)
    competing: CompetingCheck | None = None
    method: Literal["discourse/1"] = "discourse/1"


class ClaimEnd(Frozen):
    """Who a claim is attributed to, or the other party of an agreement: a named mention, a
    pronoun linked by coreference, or the speaker ("I", "we")."""
    kind: Literal["mention", "coreference_reference", "narrator"]
    source_id: str | None
    text: str
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    # The episode entity, as the episode knows it; the corpus entity is added when lifted.
    episode_entity_id: str | None = None
    # The name a pronoun stands for: the closest earlier named mention of its cluster.
    named_mention_id: str | None = None
    named_text: str | None = None


class Claim(Record):
    claim_id: str
    episode_id: str
    transcript_version_id: str
    sentence_id: str
    passage_id: str
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    family: Family
    form: str
    source: ClaimEnd
    stance: Literal["holds", "does_not_hold", "agrees", "disagrees", "accepts", "rejects"]
    other: ClaimEnd | None = None
    reporting: Span | None = None
    proposition: Span
    slots: dict[str, Span]
    slot_mentions: dict[str, list[str]]
    polarity: Literal["positive", "negative"]
    qualifications: list[Span]
    function: Function
    method: Literal["claims/1"] = "claims/1"


class ConceptCheck(Record):
    """The NLI check of a concept relation a claim gives ("judgments cause emotions")."""
    claim_id: str
    predicate: str
    subject_mention_id: str
    object_mention_id: str
    premise_start: int = Field(ge=0)
    premise_end: int = Field(gt=0)
    hypothesis: str | None
    entailment: float | None = None
    contradiction: float | None = None
    decision: Literal["supported", "contradicted", "abstain"]
    reason: str
