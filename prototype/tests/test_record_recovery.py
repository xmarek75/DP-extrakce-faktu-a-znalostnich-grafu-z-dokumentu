"""Izolace vadných záznamů, závislosti a úplný audit; žádná skutečná inference."""

import copy
import json

import pytest

from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.pipeline import run_pipeline
from kg_pipeline.extraction.runner import StageFailure, StageRunner
from kg_pipeline.ingestion import load_dataset
from kg_pipeline.schema import Document
from test_pipeline import FakeBackend, pipeline_config


TEXT = 'Fiktivní příklad: Anna je učitelka a bydlí v Brně.\nAnna se setkala s Pavlem.\nTruhla stojí v Brně.'
SOURCE = {'id': 'fiction', 'source_file': 'fiction.txt', 'synthetic': True}


def entity(key, kind, label, quote='q1'):
    return {'local_id': key, 'type': kind, 'label': label, 'evidence_ids': [quote]}


def document():
    return Document.model_validate({**SOURCE, 'entities': [entity('anna', 'Person', 'Anna'),
        entity('teacher', 'Occupation', 'učitelka'), entity('brno', 'Place', 'Brno'),
        entity('chest', 'PhysicalThing', 'truhla', 'q3')], 'events': [],
        'evidence': [{'local_id': f'q{i}', 'text': text} for i, text in enumerate(TEXT.splitlines(), 1)]})


def relation(key='rel_new_1', **changes):
    return {'local_id': key, 'relation_type': 'HAS_OCCUPATION', 'source_entity': 'anna',
            'target_entity': 'teacher', 'evidence_ids': ['q1'], 'assertion': 'affirmed', **changes}


def meeting(key='meeting', **changes):
    return {'local_id': key, 'type': 'Event', 'event_type': 'Meeting', 'label': 'Setkání',
            'participants': [{'entity_id': 'anna', 'role': 'participant'}],
            'time': None, 'assertion': 'affirmed', 'evidence_ids': ['q2'], **changes}


class StaticBackend:
    def __init__(self, value, reason='stop'):
        self.content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        self.reason = reason
        self.requests = []

    def chat(self, payload):
        self.requests.append(payload)
        return {'model': payload['model'], 'done': True, 'done_reason': self.reason,
                'message': {'content': self.content}, 'prompt_eval_count': 0, 'eval_count': 0}


def execute(tmp_path, pipeline_config, stage, raw, doc=None, reason='stop'):
    backend = StaticBackend(raw, reason)
    runner = StageRunner(backend, load_config(pipeline_config), tmp_path / 'audit')
    data = {'source': SOURCE, 'text': TEXT, 'document': (doc or document()).model_dump()}
    return execute_component(stage, data, runner), runner, backend


def test_events_keep_valid_records_and_quarantine_structural_reference_and_evidence_errors(tmp_path, pipeline_config):
    bad_acquisition = {'local_id': 'cancelled', 'type': 'Acquisition', 'assertion': 'negated',
        'acquirer': None, 'former_owner': None, 'transferred_object': 'chest', 'time': None, 'evidence_ids': ['q3']}
    raw = {'events': [meeting(), bad_acquisition,
        meeting('wrong_role', participants=[{'entity_id': 'anna', 'role': 'subject'}]),
        meeting('missing_person', participants=[{'entity_id': 'absent', 'role': 'participant'}])],
        'relations': [relation(), relation('rel_new_bad_source', source_entity='teacher'),
            relation('rel_new_bad_quote', evidence_ids=['invented'])],
        'evidence': [{'local_id': 'invented', 'text': 'Tento výrok v dokumentu není.'}]}
    output, runner, backend = execute(tmp_path, pipeline_config, 'events', raw)
    assert len(backend.requests) == 2  # Obvyklé opravné pokusy, žádná inference navíc.
    doc = Document.model_validate(output['document'])
    assert [event.local_id for event in doc.events] == ['meeting']
    assert [item.local_id for item in doc.relations] == ['rel_new_1']
    assert doc.entities == document().entities
    assert [quote.local_id for quote in doc.evidence] == ['q1', 'q2', 'q3']
    recovery = runner.recoveries[0]
    assert recovery['discarded_records'] == 6
    report = json.loads((runner.root / recovery['artifact']).read_text())
    assert {q['local_id'] for q in report['quarantined']} == {
        'cancelled', 'wrong_role', 'missing_person', 'rel_new_bad_source', 'rel_new_bad_quote', 'invented'}
    assert all(q['errors'] for q in report['quarantined'])
    assert json.loads(backend.content) == raw
    assert json.loads((runner.root / 'stages/fiction/events/attempt-2.response.json').read_text())['message']['content'] == backend.content
    assert json.loads((runner.root / 'stages/fiction/events/attempt-2.validation.json').read_text())['status'] == 'invalid'
    assert runner.calls[-1]['status'] == 'partial'
    assert runner.events.tasks['fiction:events']['status'] == 'partial'


def test_all_bad_new_events_do_not_remove_previously_valid_entities(tmp_path, pipeline_config):
    raw = {'events': [meeting(participants=[{'entity_id': 'absent', 'role': 'participant'}])], 'evidence': []}
    output, runner, _ = execute(tmp_path, pipeline_config, 'events', raw)
    doc = Document.model_validate(output['document'])
    assert doc.entities == document().entities and not doc.events
    assert runner.recoveries[0]['discarded_records'] == 1


def test_ambiguous_entity_ids_and_dependent_relations_are_all_quarantined(tmp_path, pipeline_config):
    raw = {'entities': [entity('ambiguous', 'Person', 'Anna'), entity('ambiguous', 'Person', 'Pavel'),
        entity('chest', 'PhysicalThing', 'truhla', 'q3'), entity('brno', 'Place', 'Brno', 'q3'),
        entity('bad', 'Person', 'Neověřeno', 'invented')],
        'evidence': [*[q.model_dump(include={'local_id', 'text'}) for q in document().evidence],
                     {'local_id': 'invented', 'text': 'Neexistující citace.'}],
        'relations': [relation(relation_type='HAS_FORMER_OR_CURRENT_LOCATION', source_entity='chest', target_entity='brno', evidence_ids=['q3']),
                     relation('rel_new_dep', relation_type='HAS_FORMER_OR_CURRENT_LOCATION', source_entity='ambiguous', target_entity='brno')]}
    output, runner, _ = execute(tmp_path, pipeline_config, 'entities', raw)
    doc = Document.model_validate(output['document'])
    assert {e.local_id for e in doc.entities} == {'chest', 'brno'}
    assert len(doc.relations) == 1
    assert runner.recoveries[0]['discarded_records'] == 5


def test_review_failure_keeps_supported_records_and_leaves_unreviewed_records_unaccepted(tmp_path, pipeline_config):
    doc = Document.model_validate({**document().model_dump(), 'events': [meeting(), meeting('unreviewed')],
        'relations': [relation(), relation('rel_new_unreviewed', relation_type='HAS_RESIDENCE', target_entity='brno')]})
    decisions = [{'local_id': e.local_id, 'decision': 'supported', 'reason': 'Doloženo.',
                  'confidence_percent': 95 if e.local_id != 'brno' else 101} for e in doc.entities]
    raw = {'entities': decisions, 'events': [{'local_id': 'meeting', 'decision': 'supported', 'reason': 'Doloženo.',
        'roles_supported': True, 'time_supported': True, 'modality_preserved': True}],
        'relations': [{'local_id': 'rel_new_1', 'decision': 'supported', 'reason': 'Doloženo.',
                      'relation_supported': True, 'time_supported': True, 'modality_preserved': True}]}
    output, runner, _ = execute(tmp_path, pipeline_config, 'review', raw, doc)
    reviewed = Document.model_validate(output['document'])
    assert [e.status for e in reviewed.events] == ['accepted', 'requires_review']
    assert [r.status for r in reviewed.relations] == ['accepted', 'requires_review']
    assert next(e for e in reviewed.entities if e.local_id == 'brno').status == 'requires_review'
    assert runner.recoveries[0]['discarded_records'] == 3
    fallback = next(d for d in output['result']['events'] if d['local_id'] == 'unreviewed')
    assert fallback['decision'] == 'requires_review'
    assert 'confidence_percent' not in fallback
    assert fallback['roles_supported'] is False


def test_duplicate_quotes_quarantine_all_variants_and_only_their_dependents(tmp_path, pipeline_config):
    raw = {'entities': [entity('anna', 'Person', 'Anna', 'duplicate'),
                        entity('brno', 'Place', 'Brno', 'good')],
        'relations': [], 'evidence': [
            {'local_id': 'duplicate', 'text': TEXT.splitlines()[0]},
            {'local_id': 'duplicate', 'text': TEXT.splitlines()[1]},
            {'local_id': 'good', 'text': TEXT.splitlines()[2]}]}
    output, runner, _ = execute(tmp_path, pipeline_config, 'entities', raw)
    doc = Document.model_validate(output['document'])
    assert [e.local_id for e in doc.entities] == ['brno']
    assert [q.local_id for q in doc.evidence] == ['good']
    assert runner.recoveries[0]['discarded_records'] == 3


def test_duplicate_review_decisions_do_not_select_the_more_permissive_variant(tmp_path, pipeline_config):
    doc = document()
    decisions = [{'local_id': e.local_id, 'decision': 'supported', 'reason': 'Doloženo.'} for e in doc.entities]
    decisions.append({'local_id': 'anna', 'decision': 'rejected', 'reason': 'Rozporná revize.'})
    output, runner, _ = execute(tmp_path, pipeline_config, 'review',
                                {'entities': decisions, 'events': [], 'relations': []}, doc)
    reviewed = Document.model_validate(output['document'])
    assert next(e for e in reviewed.entities if e.local_id == 'anna').status == 'requires_review'
    assert all(e.status == 'accepted' for e in reviewed.entities if e.local_id != 'anna')
    assert runner.recoveries[0]['discarded_records'] == 2


@pytest.mark.parametrize('content,reason', [('{', 'stop'),
    ({'events': [meeting()], 'evidence': []}, 'length'),
    ({'events': [meeting()], 'evidence': [], 'candidates': []}, 'stop')])
def test_bad_envelope_truncation_and_forbidden_text_candidates_are_not_recovered(tmp_path, pipeline_config, content, reason):
    with pytest.raises(StageFailure):
        execute(tmp_path, pipeline_config, 'events', content, reason=reason)
    assert not list((tmp_path / 'audit').rglob('*.recovery.json'))


def test_pipeline_keeps_document_after_one_invalid_event_and_audits_partial_status(dataset_path, raw_dataset, pipeline_config, tmp_path):
    def mutate(role, data, call):
        context = json.loads(backend.requests[-1]['messages'][1]['content'])
        if role == 'events' and context['document_id'] == 'doc_001':
            bad = copy.deepcopy(data['events'][0])
            bad['local_id'] = 'bad_transfer'
            bad['acquirer'] = bad['former_owner'] = None
            data['events'].append(bad)
        return data
    backend = FakeBackend(raw_dataset, mutate)
    summary = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, tmp_path / 'run', backend)
    assert summary['documents'] == 3 and summary['failed_documents'] == {}
    assert summary['accepted_events'] == 3
    assert summary['discarded_records'] == 1
    assert summary['warnings']
    loaded = load_dataset(tmp_path / 'run/dataset.json')
    assert len(loaded.dataset.documents[0].events) == 1
    audit = json.loads((tmp_path / 'run/run.json').read_text())
    assert audit['status'] == 'partial'
    assert audit['summary']['record_recoveries'][0]['scope'] == 'doc_001'
