"""Settings of the semantic export (corpus profile: where the archive's IRIs live, what it may
publish; ADR-0024)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class OkfConfig(Frozen):
    """The Open Knowledge Format bundle (okf.py)."""
    title: str | None = None
    description: str = Field(min_length=1)
    # SPDX expression of the bundle content's licence. None writes no licence: the transcripts
    # quoted in it are the podcast's, and the project cannot license them.
    license: str | None = None
    # "Discussed together" partners listed on an entity's page, closest first.
    associations_per_entity: int = Field(default=12, ge=0)
    # Passages cited for one relation on an entity's page.
    evidence_per_relation: int = Field(default=3, ge=1)


class SemanticConfig(Frozen):
    schema_version: Literal[1] = 1
    # Every resource of the archive gets an IRI under this base. The ontology has its own
    # namespace (terms.ONTOLOGY).
    base_iri: str = Field(pattern=r"^https?://[^\s<>\"{}|\\^`]+/$")
    # Passage text in the RDF and the bundle. None follows the app data (web include_passage_text).
    include_text: bool | None = None
    okf: OkfConfig
