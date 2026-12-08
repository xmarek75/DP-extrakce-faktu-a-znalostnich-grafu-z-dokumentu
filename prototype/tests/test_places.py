"""Místa, důkazy polohy a potvrzená totožnost pojmenovaných fyzických objektů."""

import copy
import hashlib
import json

import pytest
from pydantic import ValidationError

from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.models import DocumentReview, EntityExtraction, EventExtraction, InputDocument
from kg_pipeline.extraction.pipeline import apply_review, entity_document, event_document, run_pipeline
from kg_pipeline.extraction.runner import StageRunner
from kg_pipeline.graph import build_plan
from kg_pipeline.ingestion import validate_dataset
from kg_pipeline.ontology import NODE_TYPES, RELATION_TYPES
from kg_pipeline.entity_types import PHYSICAL_TYPES
from kg_pipeline.schema import Dataset, REGISTRY_VERSION, SCHEMA_VERSION
from kg_pipeline.web.projection import project_graph
from test_pipeline import FakeBackend, pipeline_config


def add_places(raw):
    value = copy.deepcopy(raw)
    value.update(schema_version=SCHEMA_VERSION, registry_version=REGISTRY_VERSION)
    for doc in value['documents'][:2]:
        doc['entities'].append({'local_id': 'place1', 'type': 'Place', 'label': 'Brno',
                                'status': 'accepted', 'evidence_ids': ['ev1']})
        doc['relations'] = [{'local_id': 'loc1', 'relation_type': 'HAS_FORMER_OR_CURRENT_LOCATION',
            'source_entity': 'obj1', 'target_entity': 'place1', 'status': 'accepted',
            'assertion': 'affirmed', 'evidence_ids': ['ev1']}]
    value['documents'][0]['entities'][2]['label'] = 'dům U Modré hvězdy'
    return value


def test_places_preserve_claim_provenance_and_confirmed_house_identity(raw_dataset, loaded):
    data = add_places(raw_dataset)
    plan = build_plan(validate_dataset(Dataset.model_validate(data), loaded.texts))
    assert NODE_TYPES['Place'].crm_identifier == 'E53_Place'
    definition = RELATION_TYPES['HAS_FORMER_OR_CURRENT_LOCATION']
    assert definition.crm_identifier == 'P53_has_former_or_current_location'
    assert definition.origin == 'cidoc' and definition.source_types == PHYSICAL_TYPES
    graph = project_graph(plan.as_dict())
    houses = [node for node in graph['nodes'] if node['type'] == 'PhysicalThing' and 'Modré' in node['label']]
    assert len(houses) == 1 and len(houses[0]['mentions']) == 2
    assert houses[0]['label'] == 'dům U Modré hvězdy'
    assert len(houses[0]['aliases']) == 2
    location_edges = [e for e in graph['edges'] if e['type'] == 'HAS_FORMER_OR_CURRENT_LOCATION']
    assert len(location_edges) == 2
    assert all(e['source'] == houses[0]['id'] and e['evidence'] and e['mapping'].startswith('P53_') for e in location_edges)
    assert {q['document_id'] for edge in location_edges for q in edge['evidence']} == {'doc_001', 'doc_002'}
    assert all(len(edge['evidence']) == 1 for edge in location_edges)
    # Ani města se neslučují jen podle stejného názvu.
    assert len([n for n in graph['nodes'] if n['type'] == 'Place']) == 2


def test_identical_house_names_without_approved_identity_are_separate(raw_dataset, loaded):
    data = add_places(raw_dataset)
    for link in data['identity_links']:
        link['status'] = 'requires_review'
    graph = project_graph(build_plan(validate_dataset(Dataset.model_validate(data), loaded.texts)).as_dict())
    assert len([n for n in graph['nodes'] if n['type'] == 'PhysicalThing' and 'Modré' in n['label']]) == 2


@pytest.mark.parametrize('mutation', ['reverse', 'person_source', 'missing_place', 'no_evidence', 'old_schema', 'wrong_registry', 'uncertain_accepted'])
def test_invalid_location_is_rejected(raw_dataset, mutation):
    data = add_places(raw_dataset)
    relation = data['documents'][0]['relations'][0]
    if mutation == 'reverse':
        relation['source_entity'], relation['target_entity'] = relation['target_entity'], relation['source_entity']
    elif mutation == 'person_source':
        relation['source_entity'] = 'p1'
    elif mutation == 'missing_place':
        relation['target_entity'] = 'unknown'
    elif mutation == 'no_evidence':
        relation['evidence_ids'] = []
    elif mutation == 'old_schema':
        data['schema_version'] = '1.2.0'
    elif mutation == 'wrong_registry':
        data['registry_version'] = '1.0.0'
    else:
        relation['assertion'] = 'uncertain'
    with pytest.raises(ValidationError):
        Dataset.model_validate(data)


def test_location_survives_event_extraction_and_requires_own_review(raw_dataset, loaded):
    data = add_places(raw_dataset)
    source_data = data['documents'][0]
    source = InputDocument(id=source_data['id'], source_file=source_data['source_file'], synthetic=True)
    result = EntityExtraction.model_validate({
        'entities': [{k: v for k, v in e.items() if k != 'status'} for e in source_data['entities']],
        'evidence': source_data['evidence'],
        'relations': [{**source_data['relations'][0], 'status': 'requires_review'}]})
    doc = entity_document(source, result, loaded.texts[source.id])
    event_result = EventExtraction.model_validate({'events': [{k: v for k, v in event.items() if k != 'status'} for event in source_data['events']],
                                                  'evidence': []})
    doc = event_document(doc, event_result, loaded.texts[source.id])
    assert len(doc.relations) == 1
    review_data = {'entities': [{'local_id': e.local_id, 'decision': 'supported', 'reason': 'Zmínka je doložena.'} for e in doc.entities],
                  'events': [{'local_id': e.local_id, 'decision': 'supported', 'reason': 'Role a čas odpovídají.', 'roles_supported': True, 'time_supported': True, 'modality_preserved': True} for e in doc.events],
                  'relations': [{'local_id': 'loc1', 'decision': 'rejected', 'reason': 'Vztah není podpořen vlastní citací.',
                                 'relation_supported': True, 'time_supported': True, 'modality_preserved': True}]}
    reviewed, applied = apply_review(doc, DocumentReview.model_validate(review_data), 'model_review')
    assert reviewed.relations[0].status == 'rejected'
    assert reviewed.events[0].status == 'accepted'
    review_data['relations'][0]['decision'] = 'supported'
    accepted, _ = apply_review(doc, DocumentReview.model_validate(review_data), 'model_review')
    assert accepted.relations[0].status == 'accepted'
    manual, _ = apply_review(doc, DocumentReview.model_validate(review_data), 'manual')
    assert manual.relations[0].status == 'requires_review'
    review_data['entities'][-1]['decision'] = 'requires_review'
    pending, _ = apply_review(doc, DocumentReview.model_validate(review_data), 'model_review')
    assert pending.relations[0].status == 'requires_review'


def test_full_pipeline_keeps_approved_standard_location(raw_dataset, dataset_path, pipeline_config, tmp_path):
    reference = add_places(raw_dataset)

    class Backend(FakeBackend):
        def chat(self, payload):
            response = super().chat(payload)
            role = payload['model'].split('-model:')[0]
            context = json.loads(payload['messages'][1]['content'])
            doc_id = context.get('document_id') or context.get('extraction', {}).get('id')
            if doc_id not in {'doc_001', 'doc_002'}:
                return response
            value = json.loads(response['message']['content'])
            if role == 'entities':
                value['relations'] = [{**self.docs[doc_id]['relations'][0], 'status': 'requires_review'}]
            elif role == 'review':
                value['relations'] = [{'local_id': 'loc1', 'decision': 'supported', 'reason': 'Citát výslovně uvádí dům v Brně.', 'relation_supported': True, 'time_supported': True, 'modality_preserved': True}]
            response['message']['content'] = json.dumps(value)
            return response

    output = tmp_path / 'places'
    run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, Backend(reference))
    data = json.loads((output / 'dataset.json').read_text())
    assert data['schema_version'] == SCHEMA_VERSION and data['registry_version'] == REGISTRY_VERSION
    assert data['documents'][0]['relations'][0]['status'] == 'accepted'
    assert data['documents'][1]['relations'][0]['status'] == 'accepted'
    plan = json.loads((output / 'graph-plan.json').read_text())
    assert len([e for e in plan['edges'] if e['type'] == 'HAS_FORMER_OR_CURRENT_LOCATION']) == 2
    assert all(e['properties']['origin'] == 'cidoc' for e in plan['edges'] if e['type'] == 'HAS_FORMER_OR_CURRENT_LOCATION')


def test_old_fingerprint_is_unchanged_by_place_support(raw_dataset, loaded):
    # Hash známého referenčního datasetu před rozšířením o místa.
    assert loaded.fingerprint == 'a15a9010b877ba812bf661a048174654b9c6a6987ac264b0c9fd1cdcfa64258a'
    old_dump = loaded.dataset.model_dump(); old_dump.pop('provenance', None)
    assert 'custom_registry' not in old_dump
    assert all('relations' not in d for d in old_dump['documents'])
    assert not any(e['type'] == 'Place' for d in old_dump['documents'] for e in d['entities'])


def test_location_edge_uses_its_own_proof_not_all_object_mentions(raw_dataset, loaded):
    data = add_places(raw_dataset)
    text = 'Tentýž dům stál v Brně.'
    data['documents'][0]['evidence'].append({'local_id': 'loc-proof', 'text': text})
    data['documents'][0]['relations'][0]['evidence_ids'] = ['loc-proof']
    texts = {**loaded.texts, 'doc_001': loaded.texts['doc_001'] + '\n' + text}
    graph = project_graph(build_plan(validate_dataset(Dataset.model_validate(data), texts)).as_dict())
    edge = next(e for e in graph['edges'] if e['type'] == 'HAS_FORMER_OR_CURRENT_LOCATION' and e['evidence'][0]['document_id'] == 'doc_001')
    assert [q['text'] for q in edge['evidence']] == [text]
    assert all(q['text'] == texts[q['document_id']][q['start']:q['end']] for q in edge['evidence'])


def test_confirmed_identity_has_its_own_review_and_evidence(raw_dataset, loaded):
    data = add_places(raw_dataset)
    graph = project_graph(build_plan(validate_dataset(Dataset.model_validate(data), loaded.texts)).as_dict())
    house = next(n for n in graph['nodes'] if n['type'] == 'PhysicalThing' and 'Modré' in n['label'])
    assert len(house['identity_links']) == 1
    identity = house['identity_links'][0]
    assert identity['reason'] and identity['reviewed_by']
    assert {q['document_id'] for q in identity['evidence']} == {'doc_001', 'doc_002'}
    assert any('tento dům jsou totožní' in q['text'] for q in identity['evidence'])
