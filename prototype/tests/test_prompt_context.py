"""Kontrakty promptů a kontextu; tyto testy neměří kvalitu skutečného LLM."""

import hashlib
import json
from pathlib import Path

import pytest

from kg_pipeline.extraction import prompts
from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.identity import identity_request
from kg_pipeline.extraction.models import DocumentReview, EntityExtraction
from kg_pipeline.extraction.pipeline import apply_review, review_context
from kg_pipeline.extraction.runner import StageRunner, compose_prompt
from kg_pipeline.ontology import EVENT_ROLE_RELATIONS
from kg_pipeline.schema import ApprovedRelation, Document

CONFIG = Path(__file__).resolve().parents[1] / 'pipeline.toml'
SOURCE = {'id': 'synthetic', 'source_file': 'synthetic.txt', 'synthetic': True}


def relation_definition():
    return ApprovedRelation(name='REPRESENTS', uri='urn:dp:REPRESENTS',
        definition='Osoba v daném zápisu výslovně zastupuje organizaci.',
        source_types=['Person'], target_types=['Organization'], registry_version='test-v1',
        approved_on='2026-12-08', reviewer='synthetic-test', crm_version='7.1.3',
        standard_check='Pouze test předání schválené definice, nikoli nová projektová ontologie.',
        custom_reason='Syntetický test kontextu.', compatibility='Pouze testovací data.')


class CaptureRunner:
    def __init__(self, value):
        self.config = load_config(CONFIG)
        self.value = value
        self.context = None
        self.schema = None

    def call(self, stage, scope, prompt, context, model, check, schema):
        self.context, self.schema = context, schema
        return model.model_validate(self.value)


def entity(local_id, kind, label):
    return {'local_id': local_id, 'type': kind, 'label': label, 'evidence_ids': ['ev1']}


@pytest.mark.parametrize('types,expected', [
    (['Person'], []), (['Other'], []), (['Building', 'Place'], ['HAS_FORMER_OR_CURRENT_LOCATION']),
])
def test_entity_context_has_only_active_definitions_and_extractable_edges(types, expected):
    runner = CaptureRunner({'entities': [], 'evidence': [], 'relations': []})
    runner.config.models.entities.entity_types = types
    execute_component('entities', {'source': SOURCE, 'text': 'Syntetický test bez doložených entit.'}, runner)
    assert {node['name'] for node in runner.context['registry']['nodes']} == set(types) - {'Other'}
    assert runner.context['active_relation_types'] == expected
    assert [rel['name'] for rel in runner.context['registry']['relationships']] == expected
    if expected:
        definition = runner.context['registry']['relationships'][0]
        assert definition['source_types'] == ['Building']
        assert definition['target_types'] == ['Place']
    if not expected:
        assert runner.schema['properties']['relations']['maxItems'] == 0


def test_events_receive_existing_relations_and_review_receives_their_definitions():
    text = 'FIKTIVNÍ: Alice zastupuje muzeum Sever. Budova muzea stojí v Borově.'
    entities = [entity('p1', 'Person', 'Alice'), entity('org1', 'Organization', 'muzeum Sever'),
                entity('obj1', 'Building', 'budova muzea'), entity('place1', 'Place', 'Borov')]
    location = {'local_id': 'loc1', 'relation_type': 'HAS_FORMER_OR_CURRENT_LOCATION',
                'source_entity': 'obj1', 'target_entity': 'place1', 'assertion': 'affirmed', 'evidence_ids': ['ev1']}
    doc = Document.model_validate({**SOURCE, 'entities': entities, 'events': [],
                                  'evidence': [{'local_id': 'ev1', 'text': text}], 'relations': [location]})
    doc.entities[0].confidence_percent = 11
    representation = {'local_id': 'rel1', 'relation_type': 'REPRESENTS', 'source_entity': 'p1',
                      'target_entity': 'org1', 'assertion': 'affirmed', 'evidence_ids': ['ev1']}
    runner = CaptureRunner({'events': [], 'evidence': [], 'relations': [representation]})
    runner.config.custom_registry = [relation_definition()]
    output = execute_component('events', {'source': SOURCE, 'text': text, 'document': doc.model_dump()}, runner)
    assert {'Acquisition', 'Birth', 'Move', 'Creation'} <= set(runner.context['active_event_types'])
    assert {'REPRESENTS', 'HAS_FORMER_OR_CURRENT_LOCATION', 'HAS_MEMBER'} <= set(runner.context['active_relation_types'])
    assert runner.context['existing_relations'][0]['local_id'] == 'loc1'
    assert all(not {'status', 'confidence_percent'} & record.keys() for record in runner.context['entities'])
    offered = {rel['name'] for rel in runner.context['registry']['relationships']}
    assert offered == set(runner.context['active_relation_types']) - {'REPRESENTS'}
    assert offered.isdisjoint(EVENT_ROLE_RELATIONS)
    merged = Document.model_validate(output['document'])
    assert len(merged.evidence) == 1
    assert {rel.local_id for rel in merged.relations} == {'loc1', 'rel1'}
    context = review_context(merged, text, runner.config.custom_registry)
    definition = context['registry']['custom_relationships'][0]
    assert definition['definition'] == relation_definition().definition
    assert definition['source_types'] == ['Person'] and definition['target_types'] == ['Organization']
    assert 'reviewer' not in definition
    assert not {'status', 'confidence_percent'} & context['extraction']['entities'][0].keys()


def test_generated_event_references_only_offer_existing_entities_and_typed_acquisition_roles():
    import re
    from kg_pipeline.extraction.models import EventExtraction
    from kg_pipeline.extraction.pipeline import event_schema
    from kg_pipeline.extraction.openrouter import strict_schema

    doc = Document.model_validate({**SOURCE, 'entities': [entity('p1', 'Person', 'Anna'),
        entity('org1', 'Organization', 'muzeum'), entity('obj1', 'Manuscript', 'rukopis'),
        entity('id1', 'Identifier', 'X-1'), entity('work1', 'LegalDocument', 'dohoda')],
        'events': [], 'evidence': [{'local_id': 'ev1', 'text': 'Fiktivní popis.'}],
        'relations': [{'local_id': 'rel_new_1', 'relation_type': 'HAS_IDENTIFIER',
                       'source_entity': 'obj1', 'target_entity': 'id1',
                       'evidence_ids': ['ev1'], 'assertion': 'affirmed'}]})
    schema = event_schema(doc, 'Fiktivní popis.')
    acquisition = schema['$defs']['ExtractedAcquisition']['properties']
    assert acquisition['transferred_object']['enum'] == ['obj1']
    for field in ('acquirer', 'former_owner'):
        assert acquisition[field]['anyOf'][0]['enum'] == ['p1', 'org1']
        assert acquisition[field]['anyOf'][1] == {'type': 'null'}
    assert schema['$defs']['EventParticipant']['properties']['entity_id']['enum'] == ['p1', 'org1', 'obj1', 'id1', 'work1']
    assert strict_schema(schema)['$defs']['ExtractedAcquisition']['properties']['transferred_object']['enum'] == ['obj1']
    new_id_pattern = schema['$defs']['ExtractedRelation']['properties']['local_id']['pattern']
    assert re.fullmatch(new_id_pattern, doc.relations[0].local_id) is None
    assert re.fullmatch(new_id_pattern, 'new_rel_new_2') is not None
    # Vlastní datový model se nezměnil; jde o omezení konkrétního modelového požadavku.
    assert 'enum' not in EventExtraction.model_json_schema()['$defs']['ExtractedAcquisition']['properties']['transferred_object']


def test_event_generation_without_physical_objects_does_not_offer_acquisition():
    from kg_pipeline.extraction.pipeline import event_schema

    doc = Document.model_validate({**SOURCE, 'entities': [entity('p1', 'Person', 'Anna')],
        'events': [], 'evidence': [{'local_id': 'ev1', 'text': 'Fiktivní zmínka osoby.'}]})
    schema = event_schema(doc, 'Fiktivní zmínka osoby.')
    assert schema['properties']['events']['items']['anyOf'] == [{'$ref': '#/$defs/ExtractedGenericEvent'}]
    empty = doc.model_copy(update={'entities': []})
    schema = event_schema(empty, 'Fiktivní text.')
    assert schema['properties']['events']['maxItems'] == 0
    assert schema['properties']['relations']['maxItems'] == 0


@pytest.mark.parametrize('text,assertion,dating', [
    ('FICTIONAL NEWS: In 2024, Mira donated the telescope to the North Museum.', 'affirmed',
     {'original_text': 'In 2024', 'year': 2024, 'precision': 'year', 'approximate': False}),
    ('FIKTIVNÍ DOPIS: Následujícího jara prý Mira darovala dalekohled muzeu Sever.', 'uncertain',
     {'original_text': 'Následujícího jara', 'year': None, 'precision': 'unknown', 'approximate': False}),
    ('FIKTIVNÍ ZÁPIS: Mira nedarovala dalekohled muzeu Sever.', 'negated', None),
    ('FIKTIVNÍ OPIS: Podle kronikáře Mira darovala dalekohled muzeu Sever.', 'attributed', None),
])
def test_varied_claims_keep_time_modality_and_candidate_status(text, assertion, dating):
    doc = Document.model_validate({**SOURCE, 'entities': [entity('p1', 'Person', 'Mira'),
        entity('org1', 'Organization', 'North Museum'), entity('obj1', 'HumanMadeObject', 'telescope')],
        'evidence': [{'local_id': 'ev1', 'text': text}], 'events': []})
    event = {'local_id': 'acq1', 'type': 'Acquisition', 'assertion': assertion,
             'former_owner': 'p1', 'acquirer': 'org1', 'transferred_object': 'obj1',
             'time': dating, 'evidence_ids': ['ev1']}
    runner = CaptureRunner({'events': [event], 'evidence': []})
    output = execute_component('events', {'source': SOURCE, 'text': text, 'document': doc.model_dump()}, runner)
    assert 'HAS_FORMER_OR_CURRENT_LOCATION' not in runner.context['active_relation_types']
    assert runner.context['allow_type_proposals'] is True
    extracted = Document.model_validate(output['document'])
    review = DocumentReview.model_validate({
        'entities': [{'local_id': e.local_id, 'decision': 'supported', 'reason': 'Syntetická anotace.'}
                     for e in doc.entities],
        'events': [{'local_id': 'acq1', 'decision': 'supported', 'reason': 'Syntetická anotace.',
                    'roles_supported': True, 'time_supported': True, 'modality_preserved': True}]})
    result, _ = apply_review(extracted, review, 'model_review')
    assert result.events[0].assertion == assertion
    assert result.events[0].time == extracted.events[0].time
    assert result.events[0].status == ('accepted' if assertion == 'affirmed' else 'requires_review')


def test_empty_document_can_pass_all_document_model_stages():
    data = {'source': SOURCE, 'text': 'FIKTIVNÍ TEST: Pouze obecné poučení bez konkrétních referentů.'}
    data = execute_component('entities', data, CaptureRunner({'entities': [], 'evidence': []}))
    data = execute_component('events', data, CaptureRunner({'events': [], 'evidence': []}))
    data = execute_component('review', data, CaptureRunner({'entities': [], 'events': [], 'relations': []}))
    assert Document.model_validate(data['document']).entities == []


def test_date_repair_feedback_identifies_record_expression_and_its_evidence(tmp_path):
    from kg_pipeline.extraction.models import EventExtraction
    from kg_pipeline.extraction.pipeline import event_document, evidence_schema

    dated = 'Fiktivní zpráva: Roku 1600 Anna darovala muzeu truhlu.'
    undated = 'Zápis také popisuje strany tohoto převodu.'
    text = dated + '\n' + undated
    doc = Document.model_validate({**SOURCE, 'entities': [entity('p1', 'Person', 'Anna'),
        entity('org1', 'Organization', 'muzeum'), entity('obj1', 'HumanMadeObject', 'truhla')],
        'evidence': [{'local_id': 'ev1', 'text': dated}, {'local_id': 'ev2', 'text': undated}], 'events': []})
    event = {'local_id': 'gift1', 'type': 'Acquisition', 'assertion': 'affirmed',
        'acquirer': 'org1', 'former_owner': 'p1', 'transferred_object': 'obj1',
        'time': {'original_text': 'Roku 1600', 'year': 1600, 'precision': 'year', 'approximate': False},
        'evidence_ids': ['ev1']}
    requests = []

    class Backend:
        def chat(self, payload):
            requests.append(payload)
            value = {**event, 'evidence_ids': ['ev2'] if len(requests) == 1 else ['ev1']}
            return {'done': True, 'message': {'content': json.dumps({
                'events': [value], 'relations': [], 'evidence': []})}}

    runner = StageRunner(Backend(), load_config(CONFIG), tmp_path)
    result = runner.call('events', SOURCE['id'], prompts.EVENTS, {}, EventExtraction,
        lambda value: event_document(doc, value, text), evidence_schema(EventExtraction, text))
    assert len(requests) == 2
    feedback = requests[1]['messages'][-1]['content']
    assert 'synthetic/gift1' in feedback
    assert 'Roku 1600' in feedback
    assert 'ev2' in feedback
    assert result.events[0].evidence_ids == ['ev1']


def test_technical_edge_repair_identifies_record_and_preserves_claim_as_event(tmp_path):
    from kg_pipeline.extraction.models import EventExtraction
    from kg_pipeline.extraction.pipeline import event_document, evidence_schema

    text = 'Fiktivní zpráva: Anna zastupovala muzeum při jednání.'
    doc = Document.model_validate({**SOURCE, 'entities': [entity('p1', 'Person', 'Anna'),
        entity('org1', 'Organization', 'muzeum')], 'events': [],
        'evidence': [{'local_id': 'ev1', 'text': text}]})
    requests = []

    class Backend:
        def chat(self, payload):
            requests.append(payload)
            if len(requests) == 1:
                value = {'events': [], 'relations': [{'local_id': 'bad_participation',
                    'relation_type': 'HAS_PARTICIPANT', 'source_entity': 'org1', 'target_entity': 'p1',
                    'assertion': 'affirmed', 'evidence_ids': ['ev1']}]}
            else:
                value = {'events': [{'local_id': 'activity1', 'type': 'Event', 'event_type': 'Activity',
                    'label': 'Doložené jednání', 'participants': [{'entity_id': 'p1', 'role': 'agent'},
                        {'entity_id': 'org1', 'role': 'subject'}], 'time': None,
                    'assertion': 'affirmed', 'evidence_ids': ['ev1']}], 'relations': []}
            return {'done': True, 'message': {'content': json.dumps({**value, 'evidence': []})}}

    runner = StageRunner(Backend(), load_config(CONFIG), tmp_path)
    result = runner.call('events', SOURCE['id'], prompts.EVENTS, {}, EventExtraction,
        lambda value: event_document(doc, value, text), evidence_schema(EventExtraction, text))
    assert len(requests) == 2
    feedback = requests[1]['messages'][-1]['content']
    assert 'synthetic/bad_participation' in feedback
    assert 'HAS_PARTICIPANT' in feedback
    assert 'events' in feedback
    assert result.events[0].event_type == 'Activity'
    assert result.relations == []


def test_identity_registry_includes_only_compared_types(loaded):
    context, _, _ = identity_request(loaded.dataset, loaded.texts)
    assert {node['name'] for node in context['registry']['nodes']} == {'Person', 'PhysicalThing'}
    assert context['registry']['relationships'] == []
    assert context['registry']['custom_relationships'] == []


def test_audit_hash_covers_injected_rules_even_for_custom_task(tmp_path):
    config = load_config(CONFIG)
    config.models.entities.prompt_text = 'Vlastní instrukce.'

    class Backend:
        def chat(self, payload):
            return {'done': True, 'message': {'content': '{"entities": [], "evidence": []}'}}

    runner = StageRunner(Backend(), config, tmp_path)
    runner.call('entities', 'synthetic', prompts.ENTITIES, {}, EntityExtraction)
    digest = hashlib.sha256(compose_prompt(prompts.ENTITIES, config.models.entities).encode()).hexdigest()
    assert runner.calls[0]['prompt_sha256'] == digest
    assert runner.calls[0]['mandatory_prompt_version'] == prompts.PROMPT_VERSION
    task = runner.events.tasks['synthetic:entities']
    assert task['prompt_sha256'] == digest
    request = json.loads((tmp_path / 'stages/synthetic/entities/attempt-1.request.json').read_text())
    assert request['messages'][0]['content'].startswith(compose_prompt(prompts.ENTITIES, config.models.entities))
