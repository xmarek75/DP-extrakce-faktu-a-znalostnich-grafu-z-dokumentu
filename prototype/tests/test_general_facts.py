"""Obecné vztahy/události end-to-end, s ručně anotovanou syntetickou sadou."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.models import DocumentReview, EventExtraction
from kg_pipeline.extraction.pipeline import apply_review, event_document, run_pipeline
from kg_pipeline.extraction.openrouter import strict_schema
from kg_pipeline.graph import build_plan
from kg_pipeline.ingestion import load_dataset, validate_dataset
from kg_pipeline.ontology import FACT_RELATION_TYPES
from kg_pipeline.schema import Dataset, Document
from kg_pipeline.web.projection import project_graph
from test_pipeline import FakeBackend, pipeline_config

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples/general_facts'


@pytest.fixture
def general():
    return load_dataset(EXAMPLES / 'reference.json')


def supported(doc):
    result = {}
    for field in ('entities', 'events', 'relations'):
        result[field] = [{'local_id': item.local_id, 'decision': 'supported', 'reason': 'Ručně anotovaný syntetický příklad.',
                          'confidence_percent': 100, **({'roles_supported': True, 'time_supported': True,
                          'modality_preserved': True} if field == 'events' else {'relation_supported': True, 'time_supported': True, 'modality_preserved': True} if field == 'relations' else {})} for item in getattr(doc, field)]
    return DocumentReview.model_validate(result)


def test_general_events_relations_and_unknown_types_flow_through_all_stages(general, pipeline_config, tmp_path):
    reference = general.dataset.model_dump()
    for doc in reference['documents']:
        doc['evidence'] = [{'local_id': q['local_id'], 'text': q['text']} for q in doc['evidence']]

    class Backend(FakeBackend):
        def chat(self, payload):
            response = super().chat(payload)
            role = payload['model'].split('-model:')[0]
            context = json.loads(payload['messages'][1]['content'])
            if role in {'events', 'review'}:
                value = json.loads(response['message']['content'])
                doc_id = context.get('document_id') or context['extraction']['id']
                relations = self.docs[doc_id].get('relations', [])
                if role == 'events':
                    value['relations'] = [{k: v for k, v in r.items() if k != 'status'} for r in relations]
                else:
                    value['relations'] = [{'local_id': r['local_id'], 'decision': 'supported', 'reason': 'Doloženo.',
                                           'confidence_percent': 100, 'relation_supported': True, 'time_supported': True, 'modality_preserved': True} for r in relations]
                    for field in ('entities', 'events'):
                        for record in value[field]:
                            record['confidence_percent'] = 100
                response['message']['content'] = json.dumps(value, ensure_ascii=False)
            return response

    result = run_pipeline(EXAMPLES / 'input.json', pipeline_config, tmp_path / 'run', Backend(reference))
    assert result['accepted_events'] == 5
    assert result['accepted_relations'] == 6
    loaded = load_dataset(tmp_path / 'run/dataset.json')
    unknown = loaded.dataset.documents[2]
    assert unknown.events[0].status == 'requires_review'
    assert unknown.relations[2].status == 'requires_review'
    applied = json.loads((tmp_path / 'run/reviews.json').read_text())['relations']['applied']
    assert 'event_type_requires_approval' in applied['events'][0]['gates']
    assert 'relation_type_requires_approval' in applied['relations'][2]['gates']
    assert build_plan(loaded).as_dict() == build_plan(loaded).as_dict()


def test_graph_preserves_roles_two_dated_assertions_and_source_evidence(general):
    plan = build_plan(general)
    assert len([n for n in plan.nodes if n.label == 'Event']) == 5
    assert len([n for n in plan.nodes if n.label == 'RelationAssertion']) == 2
    assert not any(e.type == 'CARES_FOR' for e in plan.edges)
    assert not any(n.properties.get('event_type') == 'SupportCommitment' for n in plan.nodes)
    graph = project_graph(plan.as_dict())
    joining = next(n for n in graph['nodes'] if n['properties'].get('event_type') == 'Joining')
    edges = [e for e in graph['edges'] if e['source'] == joining['id'] and e['type'] == 'HAS_PARTICIPANT']
    assert {tuple(e['properties']['roles']) for e in edges} == {('member',), ('group',)}
    assert all(e['event_id'] == joining['id'] and e['evidence'][0]['text'].startswith('Roku 1862') for e in edges)
    claims = [n for n in graph['nodes'] if n['type'] == 'RelationAssertion']
    years = []
    by_id = {n['id']: n for n in graph['nodes']}
    for claim in claims:
        time = next(e for e in graph['edges'] if e['source'] == claim['id'] and e['type'] == 'HAS_VALID_TIME')
        years.append(by_id[time['target']]['properties']['year'])
        assert claim['evidence'] and claim['properties']['relation_type'] == 'SPOUSE_OF'
    assert sorted(years) == [1868, 1870]


@pytest.mark.parametrize('mutation', ['missing_entity', 'wrong_role_type', 'unknown_role', 'missing_role', 'duplicate_role', 'missing_evidence', 'invalid_time'])
def test_invalid_generic_event_is_rejected(general, mutation):
    doc = general.dataset.documents[0].model_dump()
    event = doc['events'][0]
    if mutation == 'missing_entity':
        event['participants'][0]['entity_id'] = 'invented'
    elif mutation == 'wrong_role_type':
        event['participants'][0]['entity_id'] = 'place1'
    elif mutation == 'unknown_role':
        event['participants'][0]['role'] = 'buyer'
    elif mutation == 'missing_role':
        event['participants'] = event['participants'][1:]
    elif mutation == 'duplicate_role':
        event['participants'].append(copy.deepcopy(event['participants'][0]))
    elif mutation == 'missing_evidence':
        event['evidence_ids'] = ['invented']
    else:
        event['time']['original_text'] = 'Roku 1999'
    with pytest.raises(ValidationError):
        Document.model_validate(doc)


@pytest.mark.parametrize('field', ['events', 'relations'])
def test_unknown_type_cannot_be_published_even_by_human_with_full_confidence(general, field):
    doc = general.dataset.documents[2]
    reviewed, _ = apply_review(doc, supported(doc), 'confidence_threshold', human_review=True)
    record = reviewed.events[0] if field == 'events' else reviewed.relations[2]
    assert record.confidence_percent == 100 and record.status == 'requires_review'
    raw = general.dataset.model_dump()
    raw['documents'][2][field][0 if field == 'events' else 2]['status'] = 'accepted'
    with pytest.raises(ValidationError):
        Dataset.model_validate(raw)


@pytest.mark.parametrize('assertion', ['negated', 'uncertain', 'attributed'])
def test_modalities_remain_pending_for_relations_and_generic_events(general, assertion):
    raw = general.dataset.documents[0].model_dump()
    for record in [*raw['events'], *raw['relations']]:
        record.update(assertion=assertion, status='requires_review')
    doc = Document.model_validate(raw)
    result, _ = apply_review(doc, supported(doc), 'model_review')
    assert all(r.status == 'requires_review' and r.assertion == assertion for r in [*result.events, *result.relations])


def test_unknown_types_need_definition_and_reserved_technical_edges_are_forbidden(general):
    raw = general.dataset.model_dump()
    del raw['documents'][2]['relations'][2]['proposed_definition']
    with pytest.raises(ValidationError, match='neschválený'):
        Dataset.model_validate(raw)
    raw = general.dataset.model_dump()
    raw['documents'][2]['relations'][2]['relation_type'] = 'SUPPORTED_BY'
    with pytest.raises(ValidationError, match='Technické'):
        Dataset.model_validate(raw)
    raw = general.dataset.model_dump()
    del raw['documents'][2]['events'][0]['proposed_definition']
    with pytest.raises(ValidationError, match='proposed_definition'):
        Dataset.model_validate(raw)


def test_generic_roles_survive_multiple_roles_for_same_entity(general):
    raw = general.dataset.documents[1].model_dump()
    event = raw['events'][0]
    event.update(event_type='Activity', participants=[{'entity_id': 'p1', 'role': 'agent'}, {'entity_id': 'p1', 'role': 'participant'}])
    doc = Document.model_validate(raw)
    value = general.dataset.model_copy(update={'documents': [doc]})
    plan = build_plan(validate_dataset(value, general.texts))
    assert any(e.type == 'HAS_PARTICIPANT' and e.properties['roles'] == ['agent', 'participant'] for e in plan.edges)


def test_old_schema_cannot_silently_contain_general_facts(general):
    raw = general.dataset.model_dump()
    raw.update(schema_version='1.7.0', registry_version='1.2.0')
    with pytest.raises(ValidationError, match='1.8.0'):
        Dataset.model_validate(raw)


def test_native_structured_schema_keeps_both_event_forms_and_proposals():
    schema = strict_schema(EventExtraction.model_json_schema())
    assert len(schema['properties']['events']['items']['anyOf']) == 2
    generic = schema['$defs']['ExtractedGenericEvent']
    assert {'participants', 'event_type', 'proposed_definition', 'time'} <= set(generic['required'])
    assert schema['$defs']['ExtractedRelation']['properties']['proposed_definition']


def test_approximate_time_is_not_lost_on_direct_relation(general):
    raw = general.dataset.documents[2].model_dump()
    raw['relations'][0]['time']['original_text'] = 'Kolem roku 1868'
    raw['evidence'][0]['text'] = 'Kolem roku 1868 byl Petr manželem Anny.'
    doc = Document.model_validate(raw)
    result, audit = apply_review(doc, supported(doc), 'model_review')
    assert result.relations[0].status == 'requires_review'
    assert 'approximate_date_lost' in audit['relations'][0]['gates']


def test_legacy_custom_type_keeps_its_definition_when_name_is_now_a_builtin(loaded):
    from kg_pipeline.schema import ApprovedRelation
    raw = loaded.dataset.model_dump()
    raw['schema_version'] = '1.2.0'
    definition = ApprovedRelation(name='FRIEND_OF', uri='urn:dp:legacyFriend', definition='Starší explicitně schválené přátelství.',
        source_types=['Person'], target_types=['Person'], registry_version='legacy', approved_on='2026-11-18',
        reviewer='synthetic-test', standard_check='Starší aplikační profil.', custom_reason='Test kompatibility.',
        compatibility='Schéma 1.2.0.', crm_version='7.1.3')
    raw['custom_registry'] = [definition.model_dump()]
    raw['documents'][0]['relations'] = [{'local_id': 'rel1', 'relation_type': 'FRIEND_OF', 'source_entity': 'p1',
        'target_entity': 'p2', 'assertion': 'affirmed', 'status': 'accepted', 'evidence_ids': ['ev1']}]
    dataset = Dataset.model_validate(raw)
    plan = build_plan(validate_dataset(dataset, loaded.texts))
    assert next(e for e in plan.edges if e.type == 'FRIEND_OF').properties['type_uri'] == 'urn:dp:legacyFriend'
