"""Verzovaný meziformát; validita struktury nepotvrzuje pravdivost tvrzení."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator, model_serializer
from kg_pipeline.entity_types import ACTOR_TYPES, PHYSICAL_TYPES, LEGACY_ENTITY_TYPES, ENTITY_TYPES, EntityType, RegisteredEntityType, entity_type_matches

SCHEMA_VERSION = "1.8.0"
REGISTRY_VERSION = "1.3.0"
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
EvidenceIds = Annotated[list[Identifier], Field(min_length=1)]
Status = Literal["accepted", "requires_review", "unsupported_type", "rejected"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


ConfidencePercent = Annotated[int, Field(ge=0, le=100, description=(
    "Nekalibrovaný odhad modelu v celých procentech, že celý záznam věrně odpovídá důkazům; "
    "u identity odhad totožnosti. Není to pravděpodobnost historické pravdivosti."
))]


class ScoredModel(StrictModel):
    confidence_percent: ConfidencePercent | None = None

    @model_serializer(mode="wrap")
    def compatible_score_dump(self, handler):
        value = handler(self)
        # Staré audity i jejich otisky zůstanou beze změny; chybějící skóre není nula.
        if self.confidence_percent is None:
            value.pop("confidence_percent", None)
        if value.get("identity_basis", "present") is None:
            value.pop("identity_basis", None)
        return value


class Evidence(StrictModel):
    local_id: Identifier
    text: Text
    start: Annotated[int, Field(ge=0)] | None = None
    end: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def paired_offsets(self) -> Self:
        if (self.start is None) != (self.end is None):
            raise ValueError("Důkaz musí mít oba offsety, nebo žádný.")
        if self.start is not None and self.end <= self.start:
            raise ValueError("Konec důkazu musí následovat po začátku.")
        return self


def validate_proposed_entity_type(entity_type: str, proposed_type: str | None, definition: str | None) -> None:
    if entity_type == "Other":
        if not proposed_type or not definition:
            raise ValueError("Other vyžaduje proposed_type a type_definition.")
        if proposed_type.strip().casefold() in {t.casefold() for t in (*ENTITY_TYPES, 'Other')}:
            raise ValueError("Other nesmí duplikovat již registrovaný typ entity.")
    elif proposed_type is not None or definition is not None:
        raise ValueError("Návrh typu patří pouze k entitě Other.")


class Entity(ScoredModel):
    local_id: Identifier
    type: EntityType
    label: Text
    status: Status = "requires_review"
    evidence_ids: EvidenceIds
    proposed_type: Text | None = None
    type_definition: Text | None = None

    @model_validator(mode="after")
    def proposed_type_policy(self) -> Self:
        validate_proposed_entity_type(self.type, self.proposed_type, self.type_definition)
        if self.type == "Other" and self.status == "accepted":
            raise ValueError("Other je kandidátní entita; navržený typ vyžaduje schválení registru.")
        return self

    @model_serializer(mode="wrap")
    def compatible_entity_dump(self, handler):
        value = handler(self)
        if self.confidence_percent is None:
            value.pop("confidence_percent", None)
        for field in ("proposed_type", "type_definition"):
            if getattr(self, field) is None:
                value.pop(field, None)
        return value


class TimeSpan(StrictModel):
    original_text: Text | None = None
    year: Annotated[int, Field(ge=1, le=9999)] | None = None
    precision: Literal["year", "unknown"]
    approximate: bool = False

    @model_validator(mode="after")
    def preserve_precision(self) -> Self:
        if self.precision == "year" and (self.year is None or not self.original_text):
            raise ValueError("Roční datace potřebuje rok i původní formulaci.")
        if self.precision == "unknown" and self.year is not None:
            raise ValueError("Neznámá datace nesmí obsahovat normalizovaný rok.")
        return self


class Acquisition(ScoredModel):
    local_id: Identifier
    type: Literal["Acquisition"]
    status: Status = "requires_review"
    assertion: Literal["affirmed", "negated", "uncertain", "attributed"] = "affirmed"
    acquirer: Identifier | None = None
    former_owner: Identifier | None = None
    transferred_object: Identifier
    time: TimeSpan | None = None
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def accepted_assertion(self) -> Self:
        if self.status == "accepted" and self.assertion != "affirmed":
            raise ValueError("Negované, údajné a připsané tvrzení vyžaduje revizi.")
        if self.acquirer is None and self.former_owner is None:
            raise ValueError("Převod potřebuje alespoň jednoho doloženého účastníka.")
        return self


class EventParticipant(StrictModel):
    entity_id: Identifier
    role: Identifier


class GenericEvent(ScoredModel):
    local_id: Identifier
    type: Literal['Event']
    event_type: Identifier
    label: Text
    participants: Annotated[list[EventParticipant], Field(min_length=1)]
    time: TimeSpan | None = None
    assertion: Literal['affirmed', 'negated', 'uncertain', 'attributed']
    evidence_ids: EvidenceIds
    status: Status = 'requires_review'
    proposed_definition: Text | None = None

    @model_validator(mode='after')
    def event_policy(self) -> Self:
        from kg_pipeline.event_types import EVENT_TYPES
        if self.event_type in {'Acquisition', 'Event', 'Other'}:
            raise ValueError('Pro převod použij Acquisition; obecná událost potřebuje vlastní významový event_type.')
        pairs = [(p.entity_id, p.role) for p in self.participants]
        if len(pairs) != len(set(pairs)):
            raise ValueError('Duplicitní účastník se stejnou rolí.')
        definition = EVENT_TYPES.get(self.event_type)
        if definition:
            roles = {p.role for p in self.participants}
            if not roles <= definition.roles.keys() or not set(definition.required_roles) <= roles:
                raise ValueError('Událost má neznámou roli nebo chybějí povinné role podle registru.')
        elif self.event_type.casefold() in {name.casefold() for name in EVENT_TYPES}:
            raise ValueError('Návrh nesmí přejmenovávat známý typ události změnou velikosti písmen.')
        elif not self.proposed_definition or self.status == 'accepted':
            raise ValueError('Neznámý typ události potřebuje proposed_definition a musí zůstat kandidátem.')
        if self.status == 'accepted' and self.assertion != 'affirmed':
            raise ValueError('Přijetí události vyžaduje kladné tvrzení.')
        return self


class Candidate(ScoredModel):
    """Nepodporované informace a návrhy typů; nikdy se neimportují jako hrany."""

    local_id: Identifier
    kind: Literal["claim", "type_proposal"]
    proposed_type: Text
    status: Literal["requires_review", "unsupported_type", "rejected"]
    description: Text
    evidence_ids: EvidenceIds


class ApprovedRelation(StrictModel):
    """Explicitně schválená aplikační definice, oddělená od CIDOC CRM."""
    name: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{1,60}$")]
    uri: Annotated[str, Field(pattern=r"^urn:dp:")]
    definition: Text
    source_types: Annotated[list[RegisteredEntityType], Field(min_length=1)]
    target_types: Annotated[list[RegisteredEntityType], Field(min_length=1)]
    status: Literal["approved"] = "approved"
    origin: Literal["custom"] = "custom"
    direction: Literal["source_to_target"] = "source_to_target"
    symmetric: bool = False
    inverse: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    registry_version: Text
    schema_version: Literal["custom-1"] = "custom-1"
    approved_on: Text
    reviewer: Text
    standard_check: Text
    custom_reason: Text
    source_evidence: list[dict] = Field(default_factory=list)
    compatibility: Text
    crm_version: Text


class CustomRelation(ScoredModel):
    local_id: Identifier
    relation_type: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{1,60}$")]
    source_entity: Identifier
    target_entity: Identifier
    evidence_ids: EvidenceIds
    assertion: Literal["affirmed", "negated", "uncertain", "attributed"]
    status: Status = "requires_review"
    time: TimeSpan | None = None
    proposed_definition: Text | None = None

    @model_serializer(mode='wrap')
    def compatible_relation_dump(self, handler):
        value = handler(self)
        for field in ('time', 'proposed_definition', 'confidence_percent'):
            if getattr(self, field) is None:
                value.pop(field, None)
        return value


def require_unique(values: list[str], context: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicitní ID: {context}.")


class Document(StrictModel):
    id: Identifier
    source_file: Text
    synthetic: bool
    entities: list[Entity]
    evidence: list[Evidence]
    events: list[Acquisition | GenericEvent]
    candidates: list[Candidate] = Field(default_factory=list)
    relations: list[CustomRelation] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def compatible_dump(self, handler):
        value = handler(self)
        if not self.relations:
            value.pop("relations", None)
        return value

    @model_validator(mode="after")
    def local_references(self) -> Self:
        for name in ("entities", "evidence", "events", "candidates", "relations"):
            require_unique([item.local_id for item in getattr(self, name)], f"{self.id}/{name}")
        entities = {item.local_id: item for item in self.entities}
        evidence = {item.local_id: item for item in self.evidence}
        for item in [*self.entities, *self.events, *self.candidates, *self.relations]:
            if not set(item.evidence_ids) <= evidence.keys():
                raise ValueError(f"{self.id}/{item.local_id}: neexistující důkaz.")
        for relation in self.relations:
            endpoints = [entities.get(relation.source_entity), entities.get(relation.target_entity)]
            if any(entity is None for entity in endpoints):
                raise ValueError("Vlastní vztah odkazuje na neexistující entitu.")
            if any(entity.type == "Other" for entity in endpoints):
                raise ValueError("Vztah nesmí používat kandidátní entitu Other.")
            if relation.status == "accepted" and (relation.assertion != "affirmed" or
                                                  any(entity.status != "accepted" for entity in endpoints)):
                raise ValueError("Přijatý vztah potřebuje kladné tvrzení a přijaté entity.")
            if relation.relation_type == "HAS_FORMER_OR_CURRENT_LOCATION":
                if endpoints[0].type not in PHYSICAL_TYPES or endpoints[1].type != "Place":
                    raise ValueError(
                        f"{relation.local_id}: Poloha potřebuje fyzický objekt "
                        f"(typ z {list(PHYSICAL_TYPES)}) a cíl Place. "
                        f"Zvolené konce: {relation.source_entity}={endpoints[0].type}, "
                        f"{relation.target_entity}={endpoints[1].type}. "
                        "Ověř ID i důkaz polohy; chybějící objekt nenahrazuj jinou entitou."
                    )
            if relation.time and relation.time.original_text and not any(
                    relation.time.original_text in evidence[eid].text for eid in relation.evidence_ids):
                raise ValueError(
                    f'{self.id}/{relation.local_id}: Původní datace vztahu není součástí jeho důkazu. '
                    f'time.original_text={relation.time.original_text!r}; evidence_ids={relation.evidence_ids}. '
                    'Ověř příslušnost času k tomuto vztahu a vyber jeho skutečný důkaz, jinak ponech time=null.'
                )
            if relation.relation_type in {'HAS_PARENT', 'HAS_PART', 'SPOUSE_OF', 'FRIEND_OF'} and relation.source_entity == relation.target_entity:
                raise ValueError('Tento vztah potřebuje dvě odlišné entity.')
        for event in self.events:
            from kg_pipeline.event_types import EVENT_TYPES
            if isinstance(event, Acquisition):
                roles = [(event.acquirer, ACTOR_TYPES), (event.former_owner, ACTOR_TYPES),
                         (event.transferred_object, PHYSICAL_TYPES)]
            else:
                definition = EVENT_TYPES.get(event.event_type)
                roles = [(p.entity_id, definition.roles[p.role] if definition else ENTITY_TYPES) for p in event.participants]
            for entity_id, expected_types in roles:
                if entity_id is None:
                    continue
                entity = entities.get(entity_id)
                if entity is None or not entity_type_matches(entity.type, expected_types):
                    raise ValueError(f"{self.id}/{event.local_id}: neplatná reference {entity_id} ({expected_types}).")
                if event.status == "accepted" and entity.status != "accepted":
                    raise ValueError("Přijatá událost smí odkazovat jen na přijaté entity.")
            if event.time and event.time.original_text:
                if not any(event.time.original_text in evidence[eid].text for eid in event.evidence_ids):
                    raise ValueError(
                        f'{self.id}/{event.local_id}: Původní datace není součástí důkazu události. '
                        f'time.original_text={event.time.original_text!r}; evidence_ids={event.evidence_ids}. '
                        'Ověř příslušnost času k tomuto ději a vyber jeho skutečný důkaz, jinak ponech time=null.'
                    )
        return self


class EntityRef(StrictModel):
    document_id: Identifier
    entity_id: Identifier


class EvidenceRef(StrictModel):
    document_id: Identifier
    evidence_id: Identifier


class IdentityLink(ScoredModel):
    local_id: Identifier
    left: EntityRef
    right: EntityRef
    status: Literal["accepted", "requires_review", "rejected"]
    reason: Text
    reviewed_by: Text | None = None
    evidence: Annotated[list[EvidenceRef], Field(min_length=1)]
    identity_basis: Literal["explicit_reference", "unique_identifier", "context_only"] | None = None


class RunProvenance(StrictModel):
    run_id: Identifier
    extraction_method: Literal["ollama_pipeline", "llm_pipeline"]
    pipeline_version: Text
    prompt_version: Text
    acceptance_policy: Text
    created_at: Text
    models: dict[str, str]
    model_digests: dict[str, str]
    providers: dict[str, Literal['ollama', 'openrouter']] = Field(default_factory=dict)
    audit_manifest: Text = "run.json"

    @model_serializer(mode='wrap')
    def compatible_providers_dump(self, handler):
        value = handler(self)
        if not self.providers:
            value.pop('providers', None)
        return value


class Dataset(StrictModel):
    schema_version: Literal["1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.4.0", "1.5.0", "1.6.0", "1.7.0", "1.8.0"]
    registry_version: Literal["1.0.0", "1.1.0", "1.2.0", "1.3.0"]
    dataset_id: Identifier
    dataset_version: Identifier
    documents: Annotated[list[Document], Field(min_length=1)]
    identity_links: list[IdentityLink] = Field(default_factory=list)
    provenance: RunProvenance | None = None
    custom_registry: list[ApprovedRelation] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def compatible_dump(self, handler):
        value = handler(self)
        if not self.custom_registry:
            value.pop("custom_registry", None)
        return value

    @model_validator(mode="after")
    def identity_references(self) -> Self:
        from kg_pipeline.ontology import ENTITY_RELATION_TYPES, FACT_RELATION_TYPES, RELATION_TYPES
        require_unique([entry.name for entry in self.custom_registry], "vlastní registr")
        scored = [*self.identity_links, *(item for doc in self.documents for field in
                  (doc.entities, doc.events, doc.relations, doc.candidates) for item in field)]
        if self.schema_version not in {"1.4.0", "1.5.0", "1.6.0", "1.7.0", "1.8.0"} and (any(item.confidence_percent is not None for item in scored)
                or any(link.identity_basis is not None for link in self.identity_links)):
            raise ValueError("Skóre jistoty vyžaduje schéma 1.4.0.")
        if self.custom_registry and self.schema_version not in {"1.2.0", "1.3.0", "1.4.0", "1.5.0", "1.6.0", "1.7.0", "1.8.0"}:
            raise ValueError("Vlastní registr vyžaduje schéma od verze 1.2.0.")
        if self.schema_version in {"1.3.0", "1.4.0"} and self.registry_version != "1.1.0":
            raise ValueError("Schéma 1.3.0 a 1.4.0 vyžaduje registr 1.1.0.")
        if self.schema_version in {"1.5.0", "1.6.0", "1.7.0"} and self.registry_version != "1.2.0":
            raise ValueError("Schéma od verze 1.5.0 vyžaduje registr 1.2.0.")
        if self.registry_version == "1.2.0" and self.schema_version not in {"1.5.0", "1.6.0", "1.7.0", "1.8.0"}:
            raise ValueError("Registr 1.2.0 vyžaduje schéma od verze 1.5.0.")
        if self.schema_version not in {"1.6.0", "1.7.0", "1.8.0"} and any(e.type == "Other" for d in self.documents for e in d.entities):
            raise ValueError("Other vyžaduje schéma 1.6.0.")
        expanded_types = any(e.type not in LEGACY_ENTITY_TYPES for d in self.documents for e in d.entities)
        expanded_types |= any(t not in LEGACY_ENTITY_TYPES for entry in self.custom_registry
                              for t in entry.source_types + entry.target_types)
        if self.schema_version not in {"1.5.0", "1.6.0", "1.7.0", "1.8.0"} and expanded_types:
            raise ValueError("Rozšířené typy entit vyžadují schéma 1.5.0 a registr 1.2.0.")
        if self.schema_version not in {"1.3.0", "1.4.0", "1.5.0", "1.6.0", "1.7.0", "1.8.0"} and (any(e.type == "Place" for d in self.documents for e in d.entities)
                or any(r.relation_type in ENTITY_RELATION_TYPES for d in self.documents for r in d.relations)
                or any('Place' in entry.source_types + entry.target_types for entry in self.custom_registry)):
            raise ValueError("Místa a jejich vztahy vyžadují schéma 1.3.0.")
        if self.schema_version == '1.8.0' and self.registry_version != '1.3.0':
            raise ValueError('Schéma 1.8.0 vyžaduje registr 1.3.0.')
        if self.registry_version == '1.3.0' and self.schema_version != '1.8.0':
            raise ValueError('Registr 1.3.0 vyžaduje schéma 1.8.0.')
        if self.schema_version != '1.8.0' and (any(isinstance(e, GenericEvent) for d in self.documents for e in d.events)
                or any(r.time is not None or r.proposed_definition is not None or
                       (r.relation_type in FACT_RELATION_TYPES and r.relation_type != 'HAS_FORMER_OR_CURRENT_LOCATION'
                        and r.relation_type not in {entry.name for entry in self.custom_registry})
                       for d in self.documents for r in d.relations)):
            raise ValueError('Obecné vztahy a události vyžadují schéma 1.8.0.')
        approved = {entry.name: entry for entry in self.custom_registry}
        legacy_relations = {'TRANSFERRED_TITLE_TO', 'TRANSFERRED_TITLE_FROM', 'TRANSFERRED_TITLE_OF',
                            'HAS_TIME_SPAN', 'HAS_FORMER_OR_CURRENT_LOCATION', 'SUPPORTED_BY', 'FOUND_IN', 'SAME_ENTITY_AS'}
        reserved = {name.casefold() for name in (RELATION_TYPES if self.schema_version == '1.8.0' else legacy_relations)}
        used = set(reserved)
        for entry in self.custom_registry:
            names = {entry.name.casefold(), *(s.casefold() for s in entry.synonyms)}
            if names & used:
                raise ValueError("Duplicitní název nebo synonymum typu v registru.")
            used |= names
        for doc in self.documents:
            entities = {entity.local_id: entity for entity in doc.entities}
            for relation in doc.relations:
                allowed = FACT_RELATION_TYPES if self.schema_version == '1.8.0' else ENTITY_RELATION_TYPES
                definition = RELATION_TYPES.get(relation.relation_type) if relation.relation_type in allowed else approved.get(relation.relation_type)
                if definition is None:
                    if relation.relation_type in RELATION_TYPES:
                        raise ValueError('Technické hrany nelze použít jako extrahované vztahy.')
                    if not relation.proposed_definition or relation.status == 'accepted':
                        raise ValueError("Vztah používá neschválený typ; potřebuje proposed_definition a stav kandidáta.")
                    continue
                if (not entity_type_matches(entities[relation.source_entity].type, definition.source_types) or
                        not entity_type_matches(entities[relation.target_entity].type, definition.target_types)):
                    raise ValueError("Vlastní vztah má neplatnou doménu nebo obor hodnot.")
                if relation.relation_type in {'HAS_PARENT', 'HAS_PART', 'SPOUSE_OF', 'FRIEND_OF'} and relation.source_entity == relation.target_entity:
                    raise ValueError('Tento vztah potřebuje dvě odlišné entity.')
        if self.schema_version == "1.0.0" and self.provenance is not None:
            raise ValueError("Metadata automatické extrakce vyžadují schéma 1.1.0.")
        if self.provenance and (self.provenance.providers or self.provenance.extraction_method == 'llm_pipeline') and self.schema_version not in {'1.7.0', '1.8.0'}:
            raise ValueError('Provenience poskytovatelů vyžaduje schéma 1.7.0.')
        require_unique([doc.id for doc in self.documents], "documents")
        require_unique([link.local_id for link in self.identity_links], "identity_links")
        docs = {doc.id: doc for doc in self.documents}
        pairs: set[tuple[tuple[str, str], ...]] = set()
        for link in self.identity_links:
            pair = tuple(sorted((ref.document_id, ref.entity_id) for ref in (link.left, link.right)))
            if pair in pairs:
                raise ValueError("Duplicitní propojení stejné dvojice identit; sjednoť důkazy do jednoho záznamu.")
            pairs.add(pair)
            resolved = []
            for ref in (link.left, link.right):
                doc = docs.get(ref.document_id)
                entity = next((e for e in doc.entities if e.local_id == ref.entity_id), None) if doc else None
                if entity is None:
                    raise ValueError(f"{link.local_id}: neexistující identita.")
                resolved.append(entity)
            if any(entity.type == "Other" for entity in resolved):
                raise ValueError("Totožnost kandidátních entit Other vyžaduje nejprve schválení jejich typu.")
            if link.left == link.right or resolved[0].type != resolved[1].type:
                raise ValueError("Propojení identit potřebuje dvě různé entity stejného typu.")
            for ref in link.evidence:
                doc = docs.get(ref.document_id)
                if doc is None or not any(e.local_id == ref.evidence_id for e in doc.evidence):
                    raise ValueError(f"{link.local_id}: neexistující důkaz identity.")
            if link.status == "accepted":
                if not link.reviewed_by or any(e.status != "accepted" for e in resolved):
                    raise ValueError("Přijaté propojení vyžaduje revizi a přijaté entity.")
                if not {link.left.document_id, link.right.document_id} <= {r.document_id for r in link.evidence}:
                    raise ValueError("Přijaté propojení potřebuje důkazy z obou dokumentů.")
        return self
