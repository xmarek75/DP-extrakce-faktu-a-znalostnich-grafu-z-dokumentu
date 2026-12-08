"""Společné kontrakty komponent pro CLI, orchestraci i webové experimenty."""

from kg_pipeline.extraction import prompts
from kg_pipeline.extraction.identity import (identity_request, restore_identity_references, validate_identity, validate_model_identity, merge_identity_links, identity_profile)
from kg_pipeline.extraction.runner import write_json
from kg_pipeline.extraction.models import DocumentReview, EntityExtraction, EventExtraction, IdentityResolution, InputDocument
from kg_pipeline.extraction.pipeline import (
    apply_review, check_review, compact_registry, entity_document, event_document,
    evidence_schema, event_schema, review_context, review_schema,
)
from kg_pipeline.graph import build_plan
from kg_pipeline.ingestion import validate_dataset, verify_evidence
from kg_pipeline.ontology import ENTITY_RELATION_TYPES, FACT_RELATION_TYPES, registry_dict
from kg_pipeline.event_types import EVENT_TYPES
from kg_pipeline.entity_types import PHYSICAL_TYPES
from kg_pipeline.schema import Dataset, Document

ROLES = ('entities', 'events', 'review', 'identity')
DOCUMENT_STAGES = ('ingestion', 'entities', 'events', 'review', 'validation')
COLLECTION_STAGES = ('identity', 'validation', 'ontology', 'graph', 'import')
PROMPTS = {role: getattr(prompts, role.upper()) for role in ROLES}


def execute_component(stage: str, data: dict, runner) -> dict:
    """Vstup dokumentových kroků: {source, text, document?}; kolekce: {dataset, texts}."""
    if stage == 'identity':
        dataset = Dataset.model_validate(data['dataset'])
        texts = data['texts']
        validate_dataset(dataset, texts)
        dataset = identity_profile(dataset)
        context, schema, mapping = identity_request(dataset, texts)
        import json
        if len(json.dumps(context, ensure_ascii=False)) > runner.config.max_identity_context_chars:
            raise ValueError('Kontext identit překračuje max_identity_context_chars.')
        # Náhled promptu zachytává volání bez auditního adresáře a bez zápisů.
        if getattr(runner, 'root', None) is not None:
            write_json(runner.root / 'identity-reference-map.json', mapping)
        def checked_links(value):
            return merge_identity_links(dataset, validate_model_identity(value, mapping, dataset, runner.config))

        result = runner.call(stage, 'collection', PROMPTS[stage], context, IdentityResolution, checked_links, schema)
        links = checked_links(result)
        return {'dataset': {**dataset.model_dump(), 'identity_links': [link.model_dump() for link in links]},
                'texts': texts, 'result': restore_identity_references(result, mapping).model_dump(),
                'identity_reference_map': mapping}
    if stage in {'validation', 'ontology', 'graph'} and 'dataset' in data:
        dataset = Dataset.model_validate(data['dataset'])
        loaded = validate_dataset(dataset, data['texts'])
        output = registry_dict() if stage == 'ontology' else build_plan(loaded).as_dict() if stage == 'graph' else {
            'valid': True, 'fingerprint': loaded.fingerprint}
        return {**data, 'result': output}
    text = data['text']
    source = InputDocument.model_validate(data['source'])
    if len(text) > runner.config.max_document_chars:
        raise ValueError('Dokument překračuje max_document_chars.')
    if stage == 'ingestion':
        return {**data, 'result': {'characters': len(text), 'source': source.model_dump()}}
    if stage == 'entities':
        settings = runner.config.models.entities
        schema = evidence_schema(EntityExtraction, text)
        if not settings.entity_types:
            raise ValueError('Vyber alespoň jeden podporovaný typ entity.')
        schema['$defs']['ExtractedEntity']['properties']['type']['enum'] = settings.entity_types
        schema['$defs']['ExtractedRelation']['properties']['relation_type']['enum'] = sorted(ENTITY_RELATION_TYPES)
        location_enabled = 'Place' in settings.entity_types and bool(set(PHYSICAL_TYPES) & set(settings.entity_types))
        relation_types = sorted(ENTITY_RELATION_TYPES) if location_enabled else []
        if not location_enabled:
            schema['properties']['relations']['maxItems'] = 0

        def check(result):
            if any(e.type not in settings.entity_types for e in result.entities):
                raise ValueError('Výstup obsahuje typ mimo zvolený rozsah extrakce.')
            if result.relations and not location_enabled:
                raise ValueError('Vztah objekt–místo potřebuje oba aktivní typy.')
            return entity_document(source, result, text)

        result = runner.call(stage, source.id, PROMPTS[stage],
                             {'document_id': source.id, 'text': text,
                              'registry': compact_registry(settings.entity_types, include_events=False,
                                                           relationship_names=set(relation_types)),
                              'active_entity_types': settings.entity_types,
                              'active_relation_types': relation_types}, EntityExtraction, check, schema)
        document = check(result)
    else:
        document = Document.model_validate(data['document'])
        if document.id != source.id:
            raise ValueError('ID dokumentu neodpovídá zdroji.')
        verify_evidence(document, text)
        if stage == 'events':
            entity_types = {entity.type for entity in document.entities if entity.type != 'Other'}
            from kg_pipeline.entity_types import entity_type_matches
            from kg_pipeline.ontology import RELATION_TYPES
            relation_types = {entry.name for entry in runner.config.custom_registry}
            relation_types |= {name for name in FACT_RELATION_TYPES
                               if any(entity_type_matches(kind, RELATION_TYPES[name].source_types) for kind in entity_types)
                               and any(entity_type_matches(kind, RELATION_TYPES[name].target_types) for kind in entity_types)}
            context = {'document_id': source.id, 'text': text,
                       'registry': compact_registry(sorted(entity_types), relationship_names=relation_types,
                                                    custom_registry=runner.config.custom_registry),
                       'active_event_types': ['Acquisition', *EVENT_TYPES], 'active_relation_types': sorted(relation_types),
                       'allow_type_proposals': True,
                       'entities': [e.model_dump(exclude={'status', 'confidence_percent'})
                                    for e in document.entities if e.type != 'Other'],
                       'evidence': [e.model_dump() for e in document.evidence],
                       'existing_relations': [r.model_dump(exclude={'status', 'confidence_percent'}) for r in document.relations]}
            schema = event_schema(document, text)
            # Neznámé názvy lze zachovat strukturovaně, nikdy je automaticky nepřijmout.
            result = runner.call(stage, source.id, PROMPTS[stage], context, EventExtraction,
                                 lambda value: event_document(document, value, text, runner.config.custom_registry), schema)
            document = event_document(document, result, text, runner.config.custom_registry)
        elif stage == 'review':
            review = runner.call(stage, source.id, PROMPTS[stage], review_context(document, text, runner.config.custom_registry), DocumentReview,
                                 lambda value: check_review(value, document, require_explicit_checks=True), review_schema(document))
            document, applied = apply_review(document, review, runner.config.acceptance, runner.config.confidence_threshold_percent,
                                             custom_registry=runner.config.custom_registry)
            return {**data, 'document': document.model_dump(), 'result': review.model_dump(), 'applied': applied}
        elif stage != 'validation':
            raise ValueError('Neznámá komponenta.')
    offsets = verify_evidence(document, text)
    for quote in document.evidence:
        quote.start, quote.end = offsets[source.id, quote.local_id]
    return {**data, 'document': document.model_dump(), 'result': document.model_dump()}
