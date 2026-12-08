"""Krátké modelové reference; globální identity ani důkazy se tím nemění."""

import re

from kg_pipeline.extraction.config import PipelineConfig
from kg_pipeline.extraction.models import IdentityResolution
from kg_pipeline.ontology import compact_registry
from kg_pipeline.schema import Acquisition, Dataset, Document, Entity, GenericEvent, IdentityLink


def identity_metadata(dataset: Dataset) -> dict:
    """Identity nepřepisují definice staršího registru kvůli novému výchozímu profilu."""
    if dataset.schema_version == '1.8.0':
        return dataset.model_dump()
    # 1.7 umí skóre i podklad identity a zachovává starší vlastní názvy vztahů.
    return {**dataset.model_dump(), 'schema_version': '1.7.0', 'registry_version': '1.2.0'}


def identity_profile(dataset: Dataset) -> Dataset:
    return Dataset.model_validate(identity_metadata(dataset))


def eligible_entity(entity: Entity) -> bool:
    return entity.type != 'Other' and entity.status not in {'rejected', 'unsupported_type'}


def fact_entities(event: Acquisition | GenericEvent) -> set[str]:
    if event.type == 'Event':
        return {p.entity_id for p in event.participants}
    return {value for value in (event.acquirer, event.former_owner, event.transferred_object) if value}


def supporting_evidence(doc: Document, entity: Entity) -> list[str]:
    """Kontrola příslušnosti citací, nikoli důkaz sémantické správnosti identity."""
    ids = set(entity.evidence_ids)
    for event in doc.events:
        if event.status == 'accepted' and entity.local_id in fact_entities(event):
            ids.update(event.evidence_ids)
    for relation in doc.relations:
        if relation.status == 'accepted' and entity.local_id in {relation.source_entity, relation.target_entity}:
            ids.update(relation.evidence_ids)
    return sorted(ids)


def identity_pair(link: IdentityLink) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((ref.document_id, ref.entity_id) for ref in (link.left, link.right)))


def merge_identity_links(dataset: Dataset, proposed: list[IdentityLink]) -> list[IdentityLink]:
    """Nový modelový běh nesmí změnit dřívější rozhodnutí ani ztratit jiné dvojice."""
    links = list(dataset.identity_links)
    pairs = {identity_pair(link) for link in links}
    used_ids = {link.local_id for link in links}
    for link in proposed:
        if identity_pair(link) in pairs:
            continue
        if link.local_id in used_ids:
            raise ValueError(f'{link.local_id}: ID návrhu už patří jiné dvojici; použij nové ID.')
        links.append(link)
        pairs.add(identity_pair(link))
        used_ids.add(link.local_id)
    Dataset.model_validate({**identity_profile(dataset).model_dump(), 'identity_links': [link.model_dump() for link in links]})
    return links


def identity_request(dataset: Dataset, texts: dict[str, str]) -> tuple[dict, dict, dict[str, str]]:
    """Oddělí snadno opisovatelné reference modelu od trvalých ID aplikace."""
    mapping = {}
    documents = []
    entity_choices = []
    evidence_choices = []

    def choice(alias: str, field: str, ids: list[str]) -> dict:
        return {"type": "object", "additionalProperties": False,
                "properties": {"document_id": {"type": "string", "const": alias},
                               field: {"type": "string", "enum": ids}},
                "required": ["document_id", field]}

    for index, doc in enumerate(sorted(dataset.documents, key=lambda item: item.id), 1):
        alias = f"source_{index:02d}"
        mapping[alias] = doc.id
        text = texts[doc.id]
        documents.append({"document_id": alias, "source_file": doc.source_file,
            "source_heading": next((line.strip()[:300] for line in text.splitlines() if line.strip()), ""),
            "text": text,
            "entities": [{"local_id": entity.local_id, "type": entity.type, "label": entity.label,
                          "evidence_ids": entity.evidence_ids,
                          "supporting_evidence_ids": supporting_evidence(doc, entity),
                          "reference": {"document_id": alias, "entity_id": entity.local_id}}
                         for entity in doc.entities if eligible_entity(entity)],
            "facts": {
                'events': [event.model_dump(exclude={'status', 'confidence_percent'}) for event in doc.events if event.status == 'accepted'],
                'relations': [relation.model_dump(exclude={'status', 'confidence_percent'}) for relation in doc.relations if relation.status == 'accepted'],
            },
            "evidence": [quote.model_dump() for quote in doc.evidence]})
        known_entities = [entity.local_id for entity in doc.entities if eligible_entity(entity)]
        if known_entities:
            entity_choices.append(choice(alias, "entity_id", known_entities))
        if doc.evidence:
            evidence_choices.append(choice(alias, "evidence_id", [quote.local_id for quote in doc.evidence]))
    schema = IdentityResolution.model_json_schema()
    if len(entity_choices) < 2:
        schema["properties"]["proposals"]["maxItems"] = 0
    if entity_choices:
        schema["$defs"]["EntityRef"] = {"anyOf": entity_choices}
    if evidence_choices:
        schema["$defs"]["EvidenceRef"] = {"anyOf": evidence_choices}
    schema["$defs"]["IdentityProposal"]["required"].append("identity_basis")
    types = sorted({entity['type'] for doc in documents for entity in doc['entities']})
    names = {r.relation_type for doc in dataset.documents for r in doc.relations if r.status == 'accepted'}
    has_events = any(e.status == 'accepted' for doc in dataset.documents for e in doc.events)
    event_names = {e.event_type for doc in dataset.documents for e in doc.events if e.type == 'Event' and e.status == 'accepted'}
    aliases = {persistent: alias for alias, persistent in mapping.items()}
    previous = [{'local_id': link.local_id, 'left': {'document_id': aliases[link.left.document_id], 'entity_id': link.left.entity_id},
                 'right': {'document_id': aliases[link.right.document_id], 'entity_id': link.right.entity_id}, 'status': link.status}
                for link in dataset.identity_links]
    # Technické uzly nepatří do nabídky identit; definice událostí jsou jen kontext.
    registry = compact_registry(types, include_events=False, relationship_names=names, custom_registry=dataset.custom_registry)
    if has_events:
        from kg_pipeline.event_types import EVENT_TYPES
        registry['event_types'] = [entry.as_dict() for entry in EVENT_TYPES.values() if entry.name in event_names]
    return {"documents": documents, 'existing_identity_links': previous,
            "registry": registry}, schema, mapping


def restore_identity_references(result: IdentityResolution, mapping: dict[str, str]) -> IdentityResolution:
    """Překládá jen přesné reference; nikdy neopravuje modelu zvolenou dvojici."""
    value = result.model_dump()
    for proposal in value["proposals"]:
        for ref in [proposal["left"], proposal["right"], *proposal["evidence"]]:
            alias = ref["document_id"]
            if alias not in mapping:
                raise ValueError(f"{proposal['local_id']}: neznámý document_id {alias}; použij {sorted(mapping)}.")
            ref["document_id"] = mapping[alias]
    return IdentityResolution.model_validate(value)


def validate_model_identity(result: IdentityResolution, mapping: dict[str, str], dataset: Dataset,
                            config: PipelineConfig | None = None) -> list[IdentityLink]:
    try:
        return validate_identity(restore_identity_references(result, mapping), dataset, config)
    except ValueError as exc:
        message = str(exc)
        for alias, document_id in mapping.items():
            message = re.sub(r'(?<![A-Za-z0-9_.-])' + re.escape(document_id) + r'(?![A-Za-z0-9_.-])', alias, message)
        raise ValueError(message) from None


def validate_identity(result: IdentityResolution, dataset: Dataset, config: PipelineConfig | None = None) -> list[IdentityLink]:
    docs = {doc.id: doc for doc in dataset.documents}

    def describe(ref) -> str:
        doc = docs.get(ref.document_id)
        entity = next((entity for entity in doc.entities if entity.local_id == ref.entity_id), None) if doc else None
        return f"{ref.document_id}/{ref.entity_id} ({entity.label if entity else 'neexistující entita'})"

    links = []
    for proposal in result.proposals:
        if proposal.left.document_id == proposal.right.document_id:
            raise ValueError(f"{proposal.local_id}: návrh identity musí propojovat různé dokumenty.")
        required = {proposal.left.document_id, proposal.right.document_id}
        supplied = {ref.document_id for ref in proposal.evidence}
        if not required <= supplied:
            raise ValueError(f"{proposal.local_id}: Návrh identity potřebuje důkazy z obou dokumentů. "
                f"Vybraná dvojice: {describe(proposal.left)} a {describe(proposal.right)}. "
                f"Důkazy pocházejí z {sorted(supplied)}; chybí {sorted(required - supplied)}. "
                "Zkontroluj volbu left/right podle textů; nepřidávej nesouvisející důkaz jen pro splnění kontroly.")
        for ref in (proposal.left, proposal.right):
            doc = docs.get(ref.document_id)
            entity = next((e for e in doc.entities if e.local_id == ref.entity_id), None) if doc else None
            if entity is None or not eligible_entity(entity):
                raise ValueError(f'{proposal.local_id}: neexistující nebo nezpůsobilá entita {describe(ref)}.')
            cited = {e.evidence_id for e in proposal.evidence if e.document_id == ref.document_id}
            allowed = supporting_evidence(doc, entity)
            if not cited & set(allowed):
                raise ValueError(f'{proposal.local_id}: dolož konkrétní konec {describe(ref)} alespoň jedním z {allowed}; '
                                 'nesouvisející citát ze stejného dokumentu nestačí.')
        links.append(IdentityLink.model_validate({**proposal.model_dump(), "status": "requires_review"}))
    meta = identity_metadata(dataset)
    Dataset.model_validate({**meta, "identity_links": [link.model_dump() for link in links]})
    threshold = config.identity_confidence_threshold_percent if config and config.acceptance != "manual" else None
    accepted = {(doc.id, entity.local_id) for doc in dataset.documents for entity in doc.entities if entity.status == "accepted"}
    for link in links:
        if (threshold is not None and link.confidence_percent is not None and link.confidence_percent >= threshold
                and link.identity_basis in {"explicit_reference", "unique_identifier"}
                and all((ref.document_id, ref.entity_id) in accepted for ref in (link.left, link.right))):
            link.status = "accepted"
            link.reviewed_by = f"automatic:confidence-review-v4:identity>={threshold}%"
    Dataset.model_validate({**meta, "identity_links": [link.model_dump() for link in links]})
    return links
