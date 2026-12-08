"""Rozšířené kategorie: celý průchod bez LLM a kontroly významu koncových typů."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from kg_pipeline.entity_types import ACTOR_TYPES, ENTITY_TYPES, LEGACY_ENTITY_TYPES, PHYSICAL_TYPES, entity_type_matches
from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.config import ModelConfig, load_config
from kg_pipeline.extraction.models import EntityExtraction
from kg_pipeline.graph import _write_plan, build_plan
from kg_pipeline.ingestion import load_dataset, validate_dataset
from kg_pipeline.ontology import NODE_TYPES
from kg_pipeline.schema import Dataset, Document
from kg_pipeline.web.projection import project_graph
from test_pipeline import FakeBackend, pipeline_config
from kg_pipeline.extraction.pipeline import run_pipeline

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples/entity_types'


def test_reference_covers_all_twenty_categories_with_exact_proofs():
    loaded = load_dataset(EXAMPLES / 'reference.json')
    assert len(ENTITY_TYPES) == 20
    assert set(e.type for d in loaded.dataset.documents for e in d.entities) == set(ENTITY_TYPES)
    plan = build_plan(loaded)
    assert plan == build_plan(loaded)
    assert set(n.label for n in plan.nodes) >= set(ENTITY_TYPES)
    for node in plan.nodes:
        if node.label in ENTITY_TYPES:
            assert any(e.source == node.id and e.type == 'SUPPORTED_BY' for e in plan.edges)
    graph = project_graph(plan.as_dict())
    assert {node['type'] for node in graph['nodes']} >= set(ENTITY_TYPES)
    # Shodná rada v různých dokumentech zůstává dvěma lokálními entitami.
    assert len([n for n in graph['nodes'] if n['type'] == 'Organization']) == 2
    assert not any(e['type'] == 'HAS_FORMER_OR_CURRENT_LOCATION' and
                   e['properties'].get('document_id') == 'land' for e in graph['edges'])
    assert all(loaded.texts[q['document_id']][q['start']:q['end']] == q['text']
               for node in graph['nodes'] for q in node['evidence'])


def test_expanded_categories_run_through_all_pipeline_stages(pipeline_config, tmp_path):
    reference = json.loads((EXAMPLES / 'reference.json').read_text())
    backend = FakeBackend(reference)
    config = load_config(pipeline_config)
    config.max_identity_context_chars = 50000
    output = tmp_path / 'run'
    summary = run_pipeline(EXAMPLES / 'input.json', pipeline_config, output, backend, config_override=config)
    loaded = load_dataset(output / 'dataset.json')
    assert summary['accepted_events'] == 3
    assert set(e.type for d in loaded.dataset.documents for e in d.entities if e.status == 'accepted') == set(ENTITY_TYPES)
    assert len([n for n in build_plan(loaded).nodes if n.label == 'Organization']) == 2
    entity_requests = [r for r in backend.requests if r['model'] == 'entities-model:local']
    assert len(entity_requests) == 4
    context = json.loads(entity_requests[0]['messages'][1]['content'])
    assert context['active_entity_types'] == list(ENTITY_TYPES)
    assert {entry['name'] for entry in context['registry']['nodes']} >= set(ENTITY_TYPES)


@pytest.mark.parametrize('entity_type', sorted(set(ENTITY_TYPES) - LEGACY_ENTITY_TYPES))
def test_new_types_cannot_be_smuggled_into_older_schema(entity_type):
    value = load_dataset(EXAMPLES / 'reference.json').dataset.model_dump()
    value.update(schema_version='1.4.0', registry_version='1.1.0', identity_links=[])
    doc = value['documents'][0]
    doc.update(entities=[{**doc['entities'][0], 'type': entity_type}], events=[], relations=[])
    value['documents'] = [doc]
    with pytest.raises(ValidationError, match='1.5.0'):
        Dataset.model_validate(value)


@pytest.mark.parametrize('actor_type', ACTOR_TYPES)
@pytest.mark.parametrize('physical_type', PHYSICAL_TYPES)
def test_acquisition_accepts_only_approved_actor_and_physical_subtypes(actor_type, physical_type):
    doc = load_dataset(EXAMPLES / 'reference.json').dataset.documents[0].model_dump()
    doc['entities'][0]['type'] = actor_type
    doc['entities'][2]['type'] = physical_type
    Document.model_validate(doc)


@pytest.mark.parametrize('entity_type', ['Place', 'Occupation', 'Currency', 'InformationObject', 'LegalDocument'])
def test_abstract_entities_are_not_physical_objects_or_actors(entity_type):
    doc = load_dataset(EXAMPLES / 'reference.json').dataset.documents[0].model_dump()
    for index in (0, 2):
        invalid = copy.deepcopy(doc)
        invalid['entities'][index]['type'] = entity_type
        with pytest.raises(ValidationError):
            Document.model_validate(invalid)


def test_location_extraction_accepts_building_without_generic_physical_type(pipeline_config):
    config = load_config(pipeline_config)
    config.models.entities.entity_types = ['Building', 'Place']
    text = 'Dům U Lípy stojí v Dubovci.'
    result = EntityExtraction.model_validate({
        'entities': [
            {'local_id': 'obj1', 'type': 'Building', 'label': 'dům U Lípy', 'evidence_ids': ['ev1']},
            {'local_id': 'place1', 'type': 'Place', 'label': 'Dubovec', 'evidence_ids': ['ev1']}],
        'evidence': [{'local_id': 'ev1', 'text': text}],
        'relations': [{'local_id': 'loc1', 'relation_type': 'HAS_FORMER_OR_CURRENT_LOCATION',
                       'source_entity': 'obj1', 'target_entity': 'place1',
                       'assertion': 'affirmed', 'evidence_ids': ['ev1']}]})

    class Runner:
        def __init__(self):
            self.config = config

        def call(self, stage, scope, prompt, context, model, check, schema):
            assert schema['$defs']['ExtractedEntity']['properties']['type']['enum'] == ['Building', 'Place']
            assert schema['properties']['relations'].get('maxItems') != 0
            names = {entry['name'] for entry in context['registry']['nodes']}
            assert 'Building' in names and 'Person' not in names
            return result

    output = execute_component('entities', {'source': {'id': 'doc', 'source_file': 'doc.txt', 'synthetic': True},
                                          'text': text}, Runner())
    assert output['document']['relations'][0]['source_entity'] == 'obj1'
    config.models.entities.entity_types = ['Place']
    with pytest.raises(ValueError, match='mimo zvolený rozsah'):
        execute_component('entities', {'source': output['source'], 'text': text},
                          type('Runner', (), {'config': config, 'call': lambda *args: result})())


def test_custom_specializations_have_separate_uris_and_standard_superclasses():
    for name in ENTITY_TYPES:
        definition = NODE_TYPES[name]
        if definition.origin == 'custom':
            assert definition.uri.startswith('urn:dp:')
            assert definition.crm_identifier is None
            assert definition.crm_superclass and definition.crm_version == '7.1.3'
    assert ModelConfig(model='local-test').entity_types == list(ENTITY_TYPES)
    assert entity_type_matches('Organization', ['Group'])
    assert entity_type_matches('Manuscript', ['PhysicalThing'])
    assert not entity_type_matches('Place', ['PhysicalThing'])
    assert not entity_type_matches('Organization', ['Person'])


def test_neo4j_import_adds_parent_labels_for_existing_physical_queries():
    plan = build_plan(load_dataset(EXAMPLES / 'reference.json'))
    calls = []

    class Result:
        def single(self, strict):
            return {'fingerprint': plan.fingerprint}

        def consume(self):
            counters = type('Counters', (), {'nodes_created': 0, 'relationships_created': 0})()
            return type('Summary', (), {'counters': counters})()

    class Transaction:
        def run(self, query, **params):
            calls.append((query, params))
            return Result()

    _write_plan(Transaction(), plan)
    assert any(':Building:PhysicalThing' in query for query, _ in calls)
    assert any(':Manuscript:HumanMadeObject:PhysicalThing' in query for query, _ in calls)
    assert any(':Organization:Group' in query for query, _ in calls)
    for query, params in calls:
        assert 'U Lípy' not in query


def test_approved_identity_for_new_types_keeps_both_sources():
    loaded = load_dataset(EXAMPLES / 'reference.json')
    value = loaded.dataset.model_dump()
    value['identity_links'] = [{
        'local_id': 'same-org', 'left': {'document_id': 'actors', 'entity_id': 'org1'},
        'right': {'document_id': 'land', 'entity_id': 'org1'}, 'status': 'accepted',
        'reason': 'Syntetická ruční anotace totožnosti rady pro tento test.', 'reviewed_by': 'test-annotator',
        'evidence': [{'document_id': doc, 'evidence_id': 'ev1'} for doc in ('actors', 'land')]}]
    graph = project_graph(build_plan(validate_dataset(Dataset.model_validate(value), loaded.texts)).as_dict())
    organization = next(n for n in graph['nodes'] if n['type'] == 'Organization')
    assert len(organization['mentions']) == 2
    assert set(organization['document_ids']) == {'actors', 'land'}
