"""Volitelná otevřená extrakce ukládá doložené entity bez schválení nových typů."""

import copy
import json

import pytest
from pydantic import ValidationError

from kg_pipeline.entity_types import ENTITY_TYPES
from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.models import DocumentReview, EntityExtraction, ExtractedEntity
from kg_pipeline.extraction.pipeline import apply_review, entity_document, run_pipeline
from kg_pipeline.extraction.models import InputDocument
from kg_pipeline.graph import build_plan
from kg_pipeline.ingestion import load_dataset
from kg_pipeline.schema import Dataset, Document, Entity, SCHEMA_VERSION
from test_pipeline import FakeBackend, pipeline_config


def proposed_entity():
    return {'local_id': 'other1', 'type': 'Other', 'label': 'kolem poledne',
            'proposed_type': 'TimeExpression',
            'type_definition': 'Výslovný časový výraz se zachováním původní přesnosti.',
            'evidence_ids': ['ev1']}


def extraction():
    return EntityExtraction.model_validate({'entities': [proposed_entity()],
        'evidence': [{'local_id': 'ev1', 'text': 'Zápis byl sepsán kolem poledne.'}], 'relations': []})


@pytest.mark.parametrize('mutation', ['no_type', 'no_definition', 'registered_type', 'known_with_proposal', 'accepted'])
def test_invalid_proposals_are_rejected(mutation):
    data = proposed_entity()
    if mutation == 'no_type': data.pop('proposed_type')
    elif mutation == 'no_definition': data.pop('type_definition')
    elif mutation == 'registered_type': data['proposed_type'] = 'Person'
    elif mutation == 'known_with_proposal': data['type'] = 'Person'
    else: data['status'] = 'accepted'
    with pytest.raises(ValidationError): Entity.model_validate(data)


@pytest.mark.parametrize('enabled', [False, True])
def test_other_is_a_real_entity_only_when_explicitly_enabled(pipeline_config, enabled):
    config = load_config(pipeline_config)
    if enabled: config.models.entities.entity_types.append('Other')

    class Runner:
        def __init__(self): self.config = config
        def call(self, stage, scope, prompt, context, model, check, schema):
            assert ('Other' in schema['$defs']['ExtractedEntity']['properties']['type']['enum']) == enabled
            assert context['registry']['other_entities_enabled'] == enabled
            return extraction()

    data = {'source': {'id': 'doc', 'source_file': 'doc.txt', 'synthetic': True},
            'text': 'Zápis byl sepsán kolem poledne.'}
    if enabled:
        document = execute_component('entities', data, Runner())['document']
        assert document['entities'][0]['proposed_type'] == 'TimeExpression'
        assert document['entities'][0]['status'] == 'requires_review'
        assert document['evidence'][0]['start'] == 0
    else:
        with pytest.raises(ValueError, match='mimo zvolený rozsah'):
            execute_component('entities', data, Runner())


@pytest.mark.parametrize('acceptance', ['manual', 'model_review', 'confidence_threshold'])
@pytest.mark.parametrize('human_review', [False, True])
def test_supported_other_remains_pending_even_at_one_hundred_percent(acceptance, human_review):
    doc = entity_document(InputDocument(id='doc', source_file='doc.txt', synthetic=True),
                          extraction(), 'Zápis byl sepsán kolem poledne.')
    review = DocumentReview.model_validate({'entities': [{'local_id': 'other1', 'decision': 'supported',
        'confidence_percent': 100, 'reason': 'Časový výraz je uveden doslova.'}], 'events': [], 'relations': []})
    reviewed, applied = apply_review(doc, review, acceptance, human_review=human_review)
    assert reviewed.entities[0].status == 'requires_review'
    assert 'entity_type_requires_approval' in applied['entities'][0]['gates']
    review.entities[0].decision = 'rejected'
    rejected, _ = apply_review(doc, review, acceptance)
    assert rejected.entities[0].status == 'rejected'


def test_other_requires_new_schema_and_cannot_be_a_relationship_endpoint():
    data = {'schema_version': '1.6.0', 'registry_version': '1.2.0', 'dataset_id': 'other-test',
            'dataset_version': '1', 'documents': [{'id': 'doc', 'source_file': 'doc.txt', 'synthetic': True,
                **extraction().model_dump(), 'events': []}]}
    Dataset.model_validate(data)
    old = copy.deepcopy(data)
    old['schema_version'] = '1.5.0'
    with pytest.raises(ValidationError, match='1.6.0'): Dataset.model_validate(old)
    doc = data['documents'][0]
    doc['relations'] = [{'local_id': 'r1', 'relation_type': 'ANY_RELATION',
        'source_entity': 'other1', 'target_entity': 'other1', 'evidence_ids': ['ev1'], 'assertion': 'affirmed'}]
    with pytest.raises(ValidationError, match='Other'): Document.model_validate(doc)


def test_other_survives_pipeline_without_leaking_into_events_identities_or_graph(dataset_path, raw_dataset, pipeline_config, tmp_path):
    for doc in raw_dataset['documents']:
        entity = proposed_entity()
        entity['label'] = doc['events'][0]['time']['original_text']
        doc['entities'].append({**entity, 'status': 'requires_review'})

    class Backend(FakeBackend):
        def chat(self, payload):
            if payload['model'].startswith('events-'):
                context = json.loads(payload['messages'][1]['content'])
                assert all(e['type'] != 'Other' for e in context['entities'])
            if payload['model'].startswith('identity-'):
                context = json.loads(payload['messages'][1]['content'])
                assert all(e['type'] != 'Other' for d in context['documents'] for e in d['entities'])
            return super().chat(payload)

    config = load_config(pipeline_config)
    config.models.entities.entity_types = [*ENTITY_TYPES, 'Other']
    output = tmp_path / 'run'
    run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, Backend(raw_dataset), config_override=config)
    loaded = load_dataset(output / 'dataset.json')
    assert loaded.dataset.schema_version == SCHEMA_VERSION
    assert all(next(e for e in d.entities if e.type == 'Other').status == 'requires_review' for d in loaded.dataset.documents)
    assert not any(n.label in {'Other', 'TimeExpression'} for n in build_plan(loaded).nodes)
    candidates = json.loads((output / 'candidates.json').read_text())
    assert all(any(e.get('proposed_type') == 'TimeExpression' for e in d['entities']) for d in candidates['documents'])


def test_known_entities_keep_legacy_serialization():
    entity = Entity(local_id='p1', type='Person', label='Adam', evidence_ids=['ev1'])
    assert 'proposed_type' not in entity.model_dump()
    assert 'type_definition' not in entity.model_dump()
    assert 'confidence_percent' not in entity.model_dump()
