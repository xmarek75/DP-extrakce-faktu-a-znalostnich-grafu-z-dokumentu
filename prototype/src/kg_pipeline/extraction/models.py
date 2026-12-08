"""Kontrakty jednotlivých modelových kroků; LLM nemůže přijímat vlastní výstup."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from kg_pipeline.schema import (
    CustomRelation, EntityRef, EntityType, EvidenceIds, EvidenceRef, Identifier, StrictModel,
    Text, TimeSpan, ScoredModel, require_unique,
    validate_proposed_entity_type, GenericEvent,
)


class InputDocument(StrictModel):
    id: Identifier
    source_file: Text
    synthetic: bool = False


class InputManifest(StrictModel):
    dataset_id: Identifier
    dataset_version: Identifier
    documents: Annotated[list[InputDocument], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_documents(self) -> Self:
        require_unique([doc.id for doc in self.documents], "vstupní dokumenty")
        return self


class Quote(StrictModel):
    local_id: Identifier
    text: Text


class ExtractedRelation(CustomRelation):
    """LLM nesmí přijmout vlastní výstup ani navržený typ."""
    status: Literal["requires_review"] = "requires_review"
    time: "ExtractedTimeSpan | None" = None


class ExtractedEntity(StrictModel):
    local_id: Identifier
    type: EntityType
    label: Text
    evidence_ids: EvidenceIds
    proposed_type: Text | None = None
    type_definition: Text | None = None

    @model_validator(mode="after")
    def proposed_type_metadata(self) -> Self:
        validate_proposed_entity_type(self.type, self.proposed_type, self.type_definition)
        return self


class EntityExtraction(StrictModel):
    entities: list[ExtractedEntity]
    evidence: list[Quote]
    relations: list[ExtractedRelation] = Field(default_factory=list)


class ExtractedTimeSpan(TimeSpan):
    """Generovací kontrakt: model musí vyplnit čas i jeho doslovný podklad."""

    original_text: Text = Field(description="Doslovný časový výraz z důkazu vztahující se k této události.")
    year: Annotated[int, Field(ge=1, le=9999)] | None
    approximate: bool


class ExtractedAcquisition(StrictModel):
    local_id: Identifier
    type: Literal["Acquisition"]
    assertion: Literal["affirmed", "negated", "uncertain", "attributed"]
    acquirer: Identifier | None
    former_owner: Identifier | None
    transferred_object: Identifier
    time: ExtractedTimeSpan | None
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def known_party_required(self) -> Self:
        if self.acquirer is None and self.former_owner is None:
            raise ValueError(
                f"{self.local_id}: Acquisition potřebuje alespoň jednu doloženou stranu: "
                "acquirer nebo former_owner nesmí být null. Platí i pro negovaný převod. "
                "Nevymýšlej účastníka; bez doložené strany tento tvar vynech. "
                "Jiný doložený děj zachovej jen validním typem události a rolemi z registru; "
                "ostatní podpořené záznamy zachovej."
            )
        return self


class ExtractedGenericEvent(GenericEvent):
    status: Literal['requires_review'] = 'requires_review'
    time: ExtractedTimeSpan | None


class EventExtraction(StrictModel):
    events: list[ExtractedAcquisition | ExtractedGenericEvent]
    evidence: list[Quote]
    relations: list["ExtractedRelation"] = Field(default_factory=list)


class ReviewDecision(ScoredModel):
    local_id: Identifier
    decision: Literal["supported", "requires_review", "rejected"]
    reason: Annotated[Text, Field(max_length=200)]


class EventReview(ReviewDecision):
    roles_supported: bool
    time_supported: bool
    modality_preserved: bool


class RelationReview(ReviewDecision):
    # None dovoluje načíst starší audit. Nová generování vyžadují všechny kontroly.
    relation_supported: bool | None = None
    time_supported: bool | None = None
    modality_preserved: bool | None = None


class DocumentReview(StrictModel):
    entities: list[ReviewDecision]
    events: list[EventReview]
    relations: list[RelationReview] = Field(default_factory=list)


class IdentityProposal(ScoredModel):
    local_id: Identifier
    left: EntityRef
    right: EntityRef
    reason: Text
    evidence: Annotated[list[EvidenceRef], Field(min_length=1)]
    identity_basis: Literal["explicit_reference", "unique_identifier", "context_only"] | None = None


class IdentityResolution(StrictModel):
    proposals: list[IdentityProposal]


ExtractedRelation.model_rebuild()
