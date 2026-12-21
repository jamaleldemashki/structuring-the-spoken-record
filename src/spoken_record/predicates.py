"""The predicate registry: what each named relation means, in one file.

What a predicate is was spread over five settings: the prompt GLiREL proposes it with
(relations), the hypothesis NLI checks it with (verify), the words the app shows (web), the
predicates the views read as building on or arguing against (views) and the identity review's
chronology check (web.identity_review). Each of those files feeds the key of the step that reads
it, so they stay where they are (ADR-0024). The registry states everything about a predicate once,
including what none of them held (a definition, the kind of statement it is, temporal
restrictions, the Wikidata property it corresponds to), and `problems` lists every place where a
setting says something else. A build with a registry refuses to start while there is one, so the
meaning, the wording the models read and the wording people read cannot drift apart. The semantic
export reads the registry for its vocabulary (ADR-0027).
"""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from spoken_record.models import EntityType

# What kind of statement a predicate makes (master plan 3.3). A claim is a position attributed to a
# thinker; historical and bibliographical relations are about people, schools and texts; agreement
# and disagreement are between thinkers. Rhetorical comparisons have no predicate yet (Phase 4).
# "conceptual": a relation between two ideas that a thinker's claim states (claims.py), attributed
# to the claim's source and not to its subject.
Category = Literal["claim", "historical", "bibliographical", "agreement", "disagreement", "comparison", "conceptual"]


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Extraction(Frozen):
    """The words GLiREL is given for the predicate (relations settings)."""
    prompt_label: str = Field(min_length=1)
    wordings: list[str] = Field(default_factory=list)


class Verification(Frozen):
    """The hypothesis NLI checks. A directed predicate also has its reverse checked, and both
    directions entailed is no support (relation_verification.evidence_policy)."""
    template: str
    reverse_check: bool

    @model_validator(mode="after")
    def names_both(self) -> Self:
        if "{subject}" not in self.template or "{object}" not in self.template:
            raise ValueError("a verification template names {subject} and {object}")
        return self


class Evidence(Frozen):
    """What a statement of the predicate needs before it is shown as supported."""
    min_supported_passages: int = Field(default=1, ge=1)
    # Whether an endpoint may be a pronoun resolved by coreference. Such evidence is marked, so a
    # statement resting only on it can be found (the semantic export's dependsOnCoreference).
    pronoun_endpoints: bool = True


class Temporal(Frozen):
    """Restrictions on when the two people lived (assertion_checks.chronology). A statement that
    breaks one is withheld from the app with its reason, and kept in the records."""
    # The subject is the later thinker: a line of descent drawn backwards in time is flagged.
    subject_later: bool = False
    # Subject and object were alive at the same time (a student and a teacher).
    overlap: bool = False
    # The object was born before the subject died: one can criticize or reject a person who died
    # long before, but not one born after one's own death. Implied by subject_later.
    object_not_after: bool = False


class Display(Frozen):
    """How the app shows the predicate."""
    group: str | None = None
    hidden: bool = False


class External(Frozen):
    """The Wikidata property with the closest meaning, read in the given direction: "inverse"
    when Wikidata states it on the object (P50 author is stated on the work)."""
    wikidata_property: str | None = Field(default=None, pattern=r"^P[1-9][0-9]*$")
    direction: Literal["same", "inverse"] | None = None

    @model_validator(mode="after")
    def both_or_neither(self) -> Self:
        if (self.wikidata_property is None) != (self.direction is None):
            raise ValueError("a Wikidata property needs a direction, and a direction a property")
        return self


class Examples(Frozen):
    """Sentences that state the predicate and sentences that only seem to (master plan 4.5). They
    are written for the registry, not taken from a transcript."""
    positive: list[str] = Field(default_factory=list)
    negative: list[str] = Field(default_factory=list)


class Predicate(Frozen):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    definition: str = Field(min_length=1)
    wording: str = Field(min_length=1)
    inverse_wording: str = Field(min_length=1)
    subject_types: list[EntityType] = Field(min_length=1)
    object_types: list[EntityType] = Field(min_length=1)
    # Whether the order of subject and object carries meaning and is checked.
    directed: bool
    # Whether "A p B" says the same as "B p A".
    symmetric: bool
    category: Category
    # Where candidates come from: GLiREL proposals checked by NLI ("relations"), or the bounded
    # claims of the discourse step ("claims", claims.py). Claim predicates are experimental.
    source: Literal["relations", "claims"] = "relations"
    experimental: bool = False
    # A negated statement still states it: a view about X is a view, whatever it says about X.
    polarity_neutral: bool = False
    # What the statement says about the thinker's position on an idea (the Table view).
    stance: Literal["supportive", "critical", "introduced", "unspecified"] | None = None
    # Whether a statement between two thinkers is a line of thought or an argument (the
    # Genealogy, Centuries and Table views and the identity review's chronology check).
    lineage: Literal["builds_on", "against"] | None = None
    extraction: Extraction | None = None
    verification: Verification
    evidence: Evidence = Evidence()
    temporal: Temporal = Temporal()
    display: Display = Display()
    external: External = External()
    examples: Examples = Examples()

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.extraction is None) != (self.source == "claims"):
            raise ValueError(f"{self.id}: a predicate GLiREL proposes has extraction settings, a claim predicate none")
        if self.directed and self.symmetric:
            raise ValueError(f"{self.id}: a symmetric predicate is not directed")
        if self.verification.reverse_check != self.directed:
            raise ValueError(f"{self.id}: the reverse is checked exactly for directed predicates")
        if (self.temporal.subject_later or self.temporal.overlap or self.temporal.object_not_after) and not (
                "Person" in self.subject_types and "Person" in self.object_types):
            raise ValueError(f"{self.id}: temporal restrictions need people on both sides")
        return self


class Chronology(Frozen):
    """How lifetimes are compared (assertion_checks.chronology). The lifespans are the widest the
    Wikidata claims allow (enrichment.py); an approximate one (from a floruit or a "circa") is
    widened further, so only a clear contradiction counts."""
    margin_years: int = Field(default=0, ge=0)
    approximate_margin_years: int = Field(default=25, ge=0)
    # A link made on a weak name is withdrawn when the relations the episodes state make its
    # item's lifetime impossible: one that no direction allows, or this many making this share of
    # the checked ones (assertion_checks.identity_conflicts).
    withdraw_min_conflicts: int = Field(default=2, ge=1)
    withdraw_min_share: float = Field(default=0.5, gt=0, le=1)


class PredicateRegistry(Frozen):
    schema_version: Literal[1] = 1
    version: str = Field(min_length=1)
    predicates: list[Predicate] = Field(min_length=1)
    chronology: Chronology = Chronology()

    @model_validator(mode="after")
    def unique(self) -> Self:
        ids = [p.id for p in self.predicates]
        if len(set(ids)) != len(ids):
            raise ValueError("predicate ids are unique")
        return self

    def get(self, predicate_id: str) -> Predicate:
        return next(p for p in self.predicates if p.id == predicate_id)


def problems(registry: PredicateRegistry, relations, verification, web, views=None, discourse=None) -> list[str]:
    """Every place where a setting says something else about a predicate than the registry."""
    found = []
    ids = [p.id for p in registry.predicates if p.source == "relations"]
    claimed = sorted(p.id for p in registry.predicates if p.source == "claims")
    by_id = {p.id: p for p in registry.predicates}

    def compare(what, expected, actual):
        if expected != actual:
            found.append(f"{what}: the registry has {expected!r}, the settings {actual!r}")

    labels = {label.canonical_predicate: label for label in relations.labels}
    compare("predicates proposed (relations)", sorted(ids), sorted(labels))
    compare("predicates verified (verify templates)", sorted(ids), sorted(verification.templates))
    for p in registry.predicates:
        if p.id in labels:
            label = labels[p.id]
            compare(f"{p.id} prompt (relations)", p.extraction.prompt_label, label.prompt_label)
            compare(f"{p.id} wordings (relations)", p.extraction.wordings, label.wordings)
            compare(f"{p.id} subject types (relations)", p.subject_types, list(label.allowed_head))
            compare(f"{p.id} object types (relations)", p.object_types, list(label.allowed_tail))
            compare(f"{p.id} directed (relations asymmetric)", p.directed, label.asymmetric)
        if p.id in verification.templates:
            compare(f"{p.id} hypothesis (verify)", p.verification.template, verification.templates[p.id])
        if p.source == "relations":
            compare(f"{p.id} pronoun endpoints (relations)", p.evidence.pronoun_endpoints,
                    relations.include_linked_coreference)
        elif discourse is not None:
            compare(f"{p.id} hypothesis (discourse claims)", p.verification.template,
                    discourse.claims.templates.get(p.id))
        # The app's fallbacks (web_export.relation_edges) are part of what it shows.
        label = web.predicate_labels.get(p.id, p.id.replace("_", " "))
        compare(f"{p.id} wording (web)", p.wording, label)
        compare(f"{p.id} inverse wording (web)", p.inverse_wording, web.inverse_labels.get(p.id, f"{label} (by)"))
        compare(f"{p.id} group (web)", p.display.group, web.predicate_groups.get(p.id))
        compare(f"{p.id} hidden (web)", p.display.hidden, p.id in web.hidden_predicates)
    for name, keys in (("predicate_labels", web.predicate_labels), ("inverse_labels", web.inverse_labels),
                       ("predicate_groups", web.predicate_groups)):
        for key in sorted(set(keys) - set(by_id)):
            found.append(f"web {name} names {key!r}, which the registry does not have")
    for key in sorted(set(web.hidden_predicates) - set(by_id)):
        found.append(f"web hidden_predicates names {key!r}, which the registry does not have")

    def having(test):
        return sorted(p.id for p in registry.predicates if test(p))

    if discourse is not None:
        compare("concept predicates (discourse claims)", claimed, sorted(discourse.claims.concept_predicates.values()))
    builds_on, against = having(lambda p: p.lineage == "builds_on"), having(lambda p: p.lineage == "against")
    compare("building on (identity review)", builds_on, sorted(web.identity_review.builds_on))
    if views is not None:
        compare("building on (genealogy)", builds_on, sorted(views.genealogy.builds_on))
        compare("against (genealogy)", against, sorted(views.genealogy.against))
        compare("against (centuries)", against, sorted(views.centuries.against))
        compare("against (table)", against, sorted(views.table.against))
        compare("contemporaries (genealogy)", having(lambda p: p.temporal.overlap), sorted(views.genealogy.contemporary))
        compare("later subject (genealogy)", builds_on, having(lambda p: p.temporal.subject_later))
        for stance in ("supportive", "critical", "introduced", "unspecified"):
            compare(f"{stance} (table)", having(lambda p, s=stance: p.stance == s), sorted(getattr(views.table, stance)))
    return found


def load_problems(read, steps) -> list[str]:
    """Problems of the registry named in a corpus config, `read(path)` giving a settings file."""
    from spoken_record.relation_models import RelationExtractionConfig
    from spoken_record.verification_models import VerificationConfig
    from spoken_record.views_models import ViewsConfig
    from spoken_record.web_models import WebExportConfig

    from spoken_record.discourse_models import DiscourseConfig

    registry = PredicateRegistry.model_validate_json(read(steps.predicates))
    return problems(registry, RelationExtractionConfig.model_validate_json(read(steps.relations)),
                    VerificationConfig.model_validate_json(read(steps.verify)),
                    WebExportConfig.model_validate_json(read(steps.web)),
                    ViewsConfig.model_validate_json(read(steps.views)) if steps.views else None,
                    DiscourseConfig.model_validate_json(read(steps.discourse)) if getattr(steps, "discourse", None) else None)
