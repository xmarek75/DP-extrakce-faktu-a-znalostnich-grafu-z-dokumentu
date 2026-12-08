"""API, restart a revize s lokálním backendem; žádné placené API ani Neo4j."""

import copy
import json
import shutil
import threading
import time
import tomllib
from pathlib import Path

import pytest

pytest.importorskip('fastapi')
from fastapi.testclient import TestClient

from kg_pipeline.extraction.config import PipelineConfig, load_config
from kg_pipeline.extraction.models import EntityExtraction
from kg_pipeline.extraction.pipeline import run_pipeline
from kg_pipeline.extraction.runner import StageRunner
from kg_pipeline.extraction.telemetry import atomic_json
from kg_pipeline.graph import build_plan
from kg_pipeline.ingestion import load_dataset, validate_dataset
from kg_pipeline.schema import Dataset, ApprovedRelation
from kg_pipeline.entity_types import ENTITY_TYPES
from kg_pipeline.schema import SCHEMA_VERSION
from kg_pipeline.web.app import create_app, to_toml
from kg_pipeline.web.projection import project_graph
from kg_pipeline.web.service import WebService
from test_pipeline import FakeBackend, pipeline_config

PROJECT = Path(__file__).resolve().parents[1]


class WebFakeBackend(FakeBackend):
    def __init__(self, reference, mutate=None):
        super().__init__(reference, mutate)
        self.alias = {}
        self.texts = {p.stem: p.read_text() for p in (PROJECT / 'examples/documents').glob('*.txt')}

    def chat(self, payload):
        value = copy.deepcopy(payload)
        context = json.loads(value['messages'][1]['content'])
        if 'documents' not in context:
            original = next(key for key, text in self.texts.items() if text == context['text'])
            actual = context.get('document_id') or context['extraction']['id']
            self.alias[original] = actual
            if 'document_id' in context:
                context['document_id'] = original
            else:
                context['extraction']['id'] = original
            value['messages'][1]['content'] = json.dumps(context)
        response = super().chat(value)
        if 'documents' in context:
            data = json.loads(response['message']['content'])
            aliases = {original: doc['document_id'] for doc in context['documents']
                       for original, text in self.texts.items() if text == doc['text']}
            for link in data['proposals']:
                for ref in [link['left'], link['right'], *link['evidence']]:
                    ref['document_id'] = aliases.get(ref['document_id'], ref['document_id'])
            response['message']['content'] = json.dumps(data)
        return response


@pytest.fixture
def web(raw_dataset, pipeline_config, tmp_path):
    backend = WebFakeBackend(raw_dataset)
    config = load_config(pipeline_config).model_dump()
    config['continue_on_document_error'] = True
    config['max_concurrent_documents'] = 3
    # Mock má ruční anotace pouze pro původní sadu. Nové demo texty ji nerozšiřují.
    project = tmp_path / 'reference-project'
    (project / 'examples/documents').mkdir(parents=True)
    shutil.copyfile(PROJECT / 'pipeline.toml', project / 'pipeline.toml')
    shutil.copyfile(PROJECT / 'examples/reference.json', project / 'examples/reference.json')
    for doc in raw_dataset['documents']:
        shutil.copyfile(PROJECT / 'examples' / doc['source_file'], project / 'examples' / doc['source_file'])
    app = create_app(project, tmp_path / 'data', tmp_path / 'runs', lambda _: backend, serve_frontend=False)
    with TestClient(app) as client:
        yield client, app.state.service, backend, config


def wait_job(service, key):
    for future in service.futures:
        future.result(timeout=20)
    return service.run_detail(key)


def launch(web):
    client, service, backend, config = web
    docs = client.post('/api/documents/examples').json()
    response = client.post('/api/runs', json={'document_ids': [d['id'] for d in docs], 'config': config})
    assert response.status_code == 202, response.text
    key = response.json()['id']
    detail = wait_job(service, key)
    assert detail['status'] == 'complete', detail
    return key, docs


def test_usage_endpoint_counts_existing_run_once_without_exposing_calls(web):
    client, service, _, _ = web
    root = service.runs / 'usage-example'
    root.mkdir()
    (root / 'run.json').write_text(json.dumps({'calls': [{
        'stage': 'entities', 'scope': 'd1', 'attempt': 1, 'provider': 'openrouter',
        'prompt_eval_count': 10, 'eval_count': 20, 'api_cost_usd': 0.002}]}))
    result = client.get('/api/usage')
    assert result.status_code == 200
    assert result.json()['total_tokens'] == 30
    assert result.json()['api_cost_usd'] == 0.002
    assert 'calls' not in result.json()


def test_credit_endpoint_cache_refresh_key_rotation_and_missing_key(web, monkeypatch):
    from kg_pipeline.extraction.openrouter import OpenRouterClient
    client, _, _, _ = web
    requests = []
    def credits(self):
        requests.append(True)
        return {'account_balance_usd': 10}
    monkeypatch.setattr(OpenRouterClient, 'credits', credits)
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    assert client.get('/api/providers/openrouter/credits').json()['status'] == 'not_configured'
    assert not requests
    monkeypatch.setenv('OPENROUTER_API_KEY', 'first-private-key')
    for _ in range(2):
        response = client.get('/api/providers/openrouter/credits')
        assert response.json()['account_balance_usd'] == 10
        assert 'private' not in response.text
    assert len(requests) == 1
    client.get('/api/providers/openrouter/credits?refresh=true')
    assert len(requests) == 2
    monkeypatch.setenv('OPENROUTER_API_KEY', 'second-private-key')
    client.get('/api/providers/openrouter/credits')
    assert len(requests) == 3


def test_upload_limits_path_and_delete_confirmation(web):
    client, service, _, _ = web
    response = client.post('/api/documents/upload', files=[('files', ('../../example.txt', 'Český text'.encode(), 'text/plain'))])
    assert response.status_code == 201
    doc = response.json()[0]
    assert doc['name'] == 'example.txt' and doc['id'] != doc['name']
    assert service.store.path('documents', doc['id']).is_file()
    assert client.post('/api/documents/upload', files={'files': ('bad.exe', b'abc')}).status_code == 422
    assert client.post('/api/documents/upload', files={'files': ('bad.txt', b'\xff\xfe')}).status_code == 422
    assert client.post('/api/documents/upload', files={'files': ('big.txt', b'a' * (2 * 1024 * 1024 + 1))}).status_code == 413
    assert client.post('/api/documents', json={'name': 'x.txt', 'text': 'x' * (4 * 1024 * 1024)}).status_code == 413
    assert client.delete('/api/documents/' + doc['id']).status_code == 422
    assert client.delete('/api/documents/' + doc['id'] + '?confirmed=true').status_code == 200
    assert client.get('/api/documents/' + doc['id']).status_code == 404


def test_local_origin_and_host_guards(web):
    client, _, _, _ = web
    assert client.post('/api/documents', json={'name': 'x.txt', 'text': 'x'}, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert client.get('/api/documents', headers={'Host': 'evil.example'}).status_code == 400


def test_config_prompt_versions_toml_and_preview(web):
    client, service, backend, config = web
    config['models']['entities']['additional_instructions'] = 'Zachovej tituly a označení.'
    saved = client.post('/api/configs', json={'name': 'Historické texty', 'config': config}).json()
    exported = client.get('/api/configs/' + saved['id'] + '/toml')
    assert PipelineConfig.model_validate(tomllib.loads(exported.text)) == PipelineConfig.model_validate(saved['config'])
    original_version = saved['config']['models']['entities']['prompt_version']
    config['models']['entities']['additional_instructions'] = 'Nové instrukce.'
    changed = client.post('/api/configs', json={'name': 'Změna', 'config': config}).json()
    assert changed['config']['models']['entities']['prompt_version'] != original_version
    assert service.store.get('configs', saved['id'])['config']['models']['entities']['prompt_version'] == original_version
    doc = client.post('/api/documents/examples').json()[0]
    preview = client.post('/api/components/preview', json={'stage': 'entities', 'document_ids': [doc['id']], 'config_id': saved['id']})
    assert preview.status_code == 200, preview.text
    assert 'nedůvěryhodná data' in preview.json()['system']
    assert preview.json()['schema']['$defs']['ExtractedEntity']['properties']['type']['enum'] == list(ENTITY_TYPES)
    assert not backend.requests


def test_new_entity_categories_are_exposed_and_preview_respects_selection(web):
    client, _, _, config = web
    registry = client.get('/api/components').json()['registry']
    assert registry['entity_types'] == list(ENTITY_TYPES)
    assert client.get('/api/config/default').json()['models']['entities']['entity_types'] == list(ENTITY_TYPES)
    config['models']['entities']['entity_types'] = ['Organization', 'Building', 'Place']
    doc = client.post('/api/documents/examples').json()[0]
    response = client.post('/api/components/preview', json={
        'stage': 'entities', 'document_ids': [doc['id']], 'config': config})
    assert response.status_code == 200
    preview = response.json()
    assert preview['schema']['$defs']['ExtractedEntity']['properties']['type']['enum'] == ['Organization', 'Building', 'Place']
    names = {node['name'] for node in preview['user_data']['registry']['nodes']}
    assert names == {'Organization', 'Building', 'Place'}


def test_saved_prompt_revision_changes_when_mandatory_rules_change(web, monkeypatch):
    from kg_pipeline.extraction import prompts
    _, service, _, config = web
    config['models']['identity']['prompt_text'] = 'Vlastní uložené instrukce.'
    saved = service.save_config('Původní revize', config)
    original = saved['config']['models']['identity']['prompt_version']
    monkeypatch.setattr(prompts, 'IDENTITY_REFERENCE_RULES', prompts.IDENTITY_REFERENCE_RULES + '\nNové pravidlo referencí.')
    updated = service.snapshot_config(saved['config'])
    assert updated.models.identity.prompt_version != original
    assert service.store.get('configs', saved['id'])['config']['models']['identity']['prompt_version'] == original


def test_identity_prompt_preview_has_reference_rules_and_no_audit_side_effects(web, loaded):
    from kg_pipeline.extraction import prompts
    client, service, backend, config = web
    before = set(service.runs.rglob('*'))
    response = client.post('/api/components/preview', json={
        'stage': 'identity', 'config': config,
        'data': {'dataset': loaded.dataset.model_dump(), 'texts': loaded.texts}})
    assert response.status_code == 200, response.text
    preview = response.json()
    assert prompts.IDENTITY_REFERENCE_RULES in preview['mandatory_system']
    assert preview['mandatory_system'] in preview['system']
    assert {node['name'] for node in preview['user_data']['registry']['nodes']} == {'Person', 'PhysicalThing'}
    assert set(service.runs.rglob('*')) == before
    assert not backend.requests


def test_other_is_selectable_in_api_but_cannot_be_accepted_as_an_approved_type(web):
    client, service, _, config = web
    config['models']['entities']['entity_types'].append('Other')
    saved = client.post('/api/configs', json={'name': 'Otevřené typy', 'config': config})
    assert saved.status_code == 201
    assert 'Other' in client.get('/api/components').json()['registry']['extraction_entity_types']
    document = client.post('/api/documents', json={
        'name': 'fiktivni-cas.txt', 'text': 'Zápis byl sepsán kolem poledne.', 'synthetic': True}).json()
    preview = client.post('/api/components/preview', json={
        'stage': 'entities', 'document_ids': [document['id']], 'config_id': saved.json()['id']}).json()
    assert 'Other' in preview['schema']['$defs']['ExtractedEntity']['properties']['type']['enum']
    assert preview['user_data']['registry']['other_entities_enabled'] is True

    root = service.runs / 'other-review'
    root.mkdir()
    text = 'Zápis byl sepsán kolem poledne.'
    (root / 'doc.txt').write_text(text)
    data = {'schema_version': SCHEMA_VERSION, 'registry_version': '1.3.0', 'dataset_id': 'other',
        'dataset_version': '1', 'documents': [{'id': 'doc', 'source_file': 'doc.txt', 'synthetic': True,
            'entities': [{'local_id': 'other1', 'type': 'Other', 'label': 'kolem poledne',
                'proposed_type': 'TimeExpression', 'type_definition': 'Časový výraz.',
                'evidence_ids': ['ev1']}],
            'evidence': [{'local_id': 'ev1', 'text': text}], 'events': []}]}
    atomic_json(root / 'dataset.json', Dataset.model_validate(data).model_dump())
    response = client.post('/api/runs/other-review/record-review', json={
        'document_id': 'doc', 'kind': 'entities', 'local_id': 'other1',
        'accepted': True, 'reviewer': 'test', 'reason': 'Doložená časová zmínka.'})
    assert response.status_code == 422
    assert 'schválit' in response.json()['detail']
    assert not (root / 'revisions').exists()


def test_openrouter_catalog_config_export_and_preview_do_not_expose_key(web, monkeypatch, raw_dataset):
    from test_openrouter import install_fake_providers
    client, service, _, config = web
    install_fake_providers(monkeypatch, raw_dataset)
    catalog = client.get('/api/providers/openrouter/models')
    assert catalog.status_code == 200
    assert catalog.json()['models'][0]['compatible'] is True
    assert catalog.json()['key_configured'] is True
    config['models']['entities'].update(provider='openrouter', model='test/entities')
    config['models']['review'].update(provider='openrouter', model='test/review')
    config['provider_limits'] = {'openrouter': 2, 'ollama': 1}
    saved = client.post('/api/configs', json={'name': 'Smíšený běh', 'config': config})
    assert saved.status_code == 201
    exported = client.get('/api/configs/' + saved.json()['id'] + '/toml')
    restored = PipelineConfig.model_validate(tomllib.loads(exported.text))
    assert restored.models.entities.provider == restored.models.review.provider == 'openrouter'
    assert restored.models.entities.model == 'test/entities' and restored.models.review.model == 'test/review'
    assert restored.models.events.provider == 'ollama'
    docs = client.post('/api/documents/examples').json()
    preview = client.post('/api/components/preview', json={
        'stage': 'entities', 'document_ids': [docs[0]['id']], 'config_id': saved.json()['id']})
    assert preview.status_code == 200
    assert preview.json()['provider'] == 'openrouter'
    assert preview.json()['schema']['required'] == list(preview.json()['schema']['properties'])
    assert 'never-log-this-key' not in catalog.text + saved.text + exported.text + preview.text


def test_isolated_cloud_component_does_not_require_unused_ollama_models(web, monkeypatch, raw_dataset):
    from test_openrouter import install_fake_providers
    from kg_pipeline.extraction.providers import ProviderRouter
    client, service, _, config = web
    cloud, _ = install_fake_providers(monkeypatch, raw_dataset)
    service.backend_factory = ProviderRouter
    monkeypatch.setattr('kg_pipeline.extraction.providers.OllamaClient', lambda config:
                        (_ for _ in ()).throw(AssertionError('Nepoužitá Ollama se nesmí kontaktovat.')))
    config['models']['entities'].update(provider='openrouter', model='test/entities')
    doc = raw_dataset['documents'][0]
    text = (PROJECT / 'examples' / doc['source_file']).read_text()
    response = client.post('/api/components/run', json={'stage': 'entities', 'config': config,
        'data': {'source': {k: doc[k] for k in ('id', 'source_file', 'synthetic')}, 'text': text}})
    assert response.status_code == 202
    detail = wait_job(service, response.json()['id'])
    assert detail['status'] == 'complete', detail
    assert len(cloud) == 1
    assert detail['audit']['api_cost_usd'] == 0.001
    assert detail['audit']['calls'][0]['requested_model'] == 'test/entities'


def test_catalog_failure_is_safe_and_does_not_replace_saved_config(web, monkeypatch):
    from kg_pipeline.extraction.openrouter import OpenRouterError
    client, service, _, config = web
    config['models']['entities'].update(provider='openrouter', model='vendor/saved-model')
    saved = client.post('/api/configs', json={'name': 'Uložený model', 'config': config}).json()
    monkeypatch.setattr('kg_pipeline.web.service.OpenRouterClient.models',
                        lambda self: (_ for _ in ()).throw(OpenRouterError('OpenRouter HTTP 503: Katalog není dostupný.')))
    response = client.get('/api/providers/openrouter/models?refresh=true')
    assert response.status_code == 503
    assert service.store.get('configs', saved['id'])['config']['models']['entities']['model'] == 'vendor/saved-model'


def test_neo4j_graph_keeps_specific_types_when_parent_labels_come_first(web, monkeypatch):
    from kg_pipeline.entity_types import entity_ancestors

    _, service, _, _ = web
    loaded = load_dataset(PROJECT / 'examples/entity_types/reference.json')
    plan = build_plan(loaded).as_dict()
    root = service.runs / 'types-from-db'
    root.mkdir()
    atomic_json(root / 'dataset.json', loaded.dataset.model_dump())
    atomic_json(root / 'graph-plan.json', plan)

    class Result:
        def __init__(self, value): self.value = value
        def data(self): return self.value

    class Database:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def session(self, **kwargs): return self
        def run(self, query, **params):
            if 'labels(n)' in query:
                return Result([{'props': {'id': node['id'], **node['properties']},
                                'labels': ['KGNode', *reversed(entity_ancestors(node['label'])), node['label']]}
                               for node in plan['nodes']])
            return Result(plan['edges'])

    monkeypatch.setattr(service, 'driver', lambda: (Database(), 'neo4j'))
    graph = service.graph('types-from-db', source='neo4j')
    assert {node['type'] for node in graph['nodes']} >= set(ENTITY_TYPES)
    assert next(n for n in graph['nodes'] if n['label'] == 'Kniha zápisů U Lípy')['type'] == 'Manuscript'


def test_end_to_end_sse_history_and_artifacts(web):
    client, service, backend, config = web
    key, docs = launch(web)
    detail = client.get('/api/runs/' + key).json()
    assert detail['summary']['accepted_events'] == 3
    tasks = detail['tasks']
    assert len([t for t in tasks if t['scope'] == 'collection' and t['stage'] == 'identity']) == 1
    assert all(t.get('elapsed_seconds', 0) >= 0 for t in tasks)
    assert all('task_id' in t for t in tasks)
    events = client.get('/api/runs/' + key + '/events')
    assert events.status_code == 200 and 'event: snapshot' in events.text
    assert json.loads(events.text.split('data: ', 1)[1])['status'] == 'complete'
    artifacts = client.get('/api/runs/' + key + '/artifacts').json()
    assert 'dataset.json' in artifacts and any('request.json' in p for p in artifacts)
    assert client.get('/api/runs/' + key + '/artifact/%2e%2e/%2e%2e/.env').status_code == 404
    assert client.delete('/api/documents/' + docs[0]['id'] + '?confirmed=true').status_code == 200
    assert client.get(f'/api/runs/{key}/source/{docs[0]["id"]}').status_code == 200
    assert (service.runs / key / 'config.json').exists()


def test_component_uses_previous_output_without_reextraction(web):
    client, service, backend, config = web
    key, docs = launch(web)
    doc = docs[0]
    prior = client.get(f'/api/runs/{key}/artifact/documents/{doc["id"]}.entities.json').json()
    before = len(backend.requests)
    response = client.post('/api/components/run', json={'stage': 'events', 'data': prior, 'config': config})
    job = wait_job(service, response.json()['id'])
    assert job['status'] == 'complete'
    assert len(backend.requests) == before + 1
    output = client.get(f'/api/runs/{job["id"]}/artifact/output.json').json()
    assert len(output['document']['events']) == 1
    # Deterministický krok nepřidá žádné další LLM volání.
    validate = client.post('/api/components/run', json={'stage': 'validation', 'data': output, 'config': config})
    assert wait_job(service, validate.json()['id'])['status'] == 'complete'
    assert len(backend.requests) == before + 1


def test_identity_revision_is_immutable_and_projection_merges_only_approved(web):
    client, service, _, _ = web
    key, docs = launch(web)
    before = (service.runs / key / 'dataset.json').read_bytes()
    dataset = client.get(f'/api/runs/{key}/dataset').json()
    link = dataset['identity_links'][0]
    graph_before = client.get('/api/graph', params={'run_id': key}).json()
    accepted = client.post(f'/api/runs/{key}/identity-review', json={'link_id': link['local_id'], 'accepted': True, 'reviewer': 'Testující'})
    assert accepted.status_code == 200, accepted.text
    revision = accepted.json()['id']
    assert (service.runs / key / 'dataset.json').read_bytes() == before
    graph_after = client.get('/api/graph', params={'run_id': key, 'revision': revision}).json()
    assert len(graph_after['nodes']) == len(graph_before['nodes']) - 1
    merged = next(n for n in graph_after['nodes'] if len(n['mentions']) == 2)
    assert len(merged['document_ids']) == 2 and len(merged['evidence']) >= 2
    assert client.get('/api/graph', params={'run_id': key}).json() == graph_before
    assert client.get('/api/graph', params={'run_id': key, 'limit': 2}).json()['truncated'] is True


def test_restart_keeps_history_and_marks_unfinished_work(tmp_path, pipeline_config):
    root = tmp_path / 'runs'
    service = WebService(PROJECT, tmp_path / 'data', root)
    job = {'id': 'pending-run', 'status': 'running', 'created_at': 'test', 'kind': 'pipeline'}
    service.store.put('jobs', job['id'], job)
    atomic_json(root / job['id'] / 'run.json', {'status': 'running'})
    atomic_json(root / job['id'] / 'tasks' / 'doc' / 'entities.json', {'status': 'running'})
    service.close()
    restarted = WebService(PROJECT, tmp_path / 'data', root)
    assert restarted.run_detail(job['id'])['status'] == 'interrupted'
    assert restarted.run_detail(job['id'])['tasks'][0]['status'] == 'interrupted'
    restarted.close()


def test_duplicate_submission_and_active_run_isolation(web, monkeypatch):
    client, service, backend, config = web
    docs = client.post('/api/documents/examples').json()
    started, release = threading.Event(), threading.Event()
    original = backend.chat

    def blocked(payload):
        started.set()
        assert release.wait(5)
        return original(payload)
    monkeypatch.setattr(backend, 'chat', blocked)
    body = {'document_ids': [d['id'] for d in docs], 'config': config, 'request_key': 'same-key'}
    try:
        first = client.post('/api/runs', json=body)
        assert started.wait(3)
        duplicate = client.post('/api/runs', json=body)
        assert first.json()['id'] == duplicate.json()['id']
        assert client.post('/api/runs', json={**body, 'request_key': 'another'}).status_code == 409
        assert client.delete('/api/documents/' + docs[0]['id'] + '?confirmed=true').status_code == 409
    finally:
        release.set()
        wait_job(service, first.json()['id'])


def test_reference_projection_preserves_provenance(loaded):
    graph = project_graph(build_plan(loaded).as_dict())
    people = [n for n in graph['nodes'] if n['type'] == 'Person']
    assert len(people) == 5
    assert len([n for n in people if 'Matěj' in n['label']]) == 2
    for edge in graph['edges']:
        if edge['type'].startswith('TRANSFERRED_TITLE_'):
            source = next(n for n in graph['nodes'] if n['id'] == edge['source'])
            assert source['type'] == 'Acquisition'
            assert edge['evidence'] == source['evidence']


def test_scheduler_overlaps_documents_respects_global_limit_and_collection_barrier(dataset_path, raw_dataset, pipeline_config, tmp_path):
    backend = FakeBackend(raw_dataset)
    config = load_config(pipeline_config).model_copy(update={'max_concurrent_documents': 3, 'max_concurrent_llm_requests': 2})
    config.provider_limits = {'ollama': 2}
    lock = threading.Lock()
    active, maximum = 0, 0
    barrier = threading.Barrier(2)
    original = backend.chat
    starts = []

    def controlled(payload):
        nonlocal active, maximum
        context = json.loads(payload['messages'][1]['content'])
        with lock:
            active += 1
            maximum = max(maximum, active)
            starts.append((payload['model'], context.get('document_id')))
            should_wait = len(starts) <= 2
        if should_wait:
            barrier.wait(timeout=5)
        try:
            return original(payload)
        finally:
            with lock:
                active -= 1
    backend.chat = controlled
    events = []
    output = tmp_path / 'parallel'
    run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, backend, config_override=config, on_event=events.append)
    assert maximum == 2
    assert starts[0][1] != starts[1][1]
    identity_start = next(i for i, e in enumerate(events) if e['stage'] == 'identity' and e['status'] == 'running')
    assert len([e for e in events[:identity_start] if e['stage'] == 'validation' and e['status'] == 'complete']) == 3
    assert all((output / 'documents' / (doc['id'] + '.review.json')).exists() for doc in raw_dataset['documents'])


def test_failed_document_does_not_poison_collection(dataset_path, raw_dataset, pipeline_config, tmp_path):
    backend = FakeBackend(raw_dataset)
    original = backend.chat

    def fail_one(payload):
        context = json.loads(payload['messages'][1]['content'])
        if context.get('document_id') == 'doc_003':
            raise ValueError('Izolovaná chyba dokumentu.')
        response = original(payload)
        if payload['model'].startswith('identity'):
            response['message']['content'] = '{"proposals": []}'
        return response
    backend.chat = fail_one
    config = load_config(pipeline_config).model_copy(update={'max_concurrent_documents': 3, 'continue_on_document_error': True})
    output = tmp_path / 'partial'
    summary = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, backend, config_override=config)
    assert summary['documents'] == 2 and 'doc_003' in summary['failed_documents']
    assert json.loads((output / 'run.json').read_text())['status'] == 'partial'
    assert len(load_dataset(output / 'dataset.json').dataset.documents) == 2


def test_per_model_limit_bounds_actual_requests(pipeline_config, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    config = load_config(pipeline_config)
    config.max_concurrent_llm_requests = 4
    config.provider_limits = {'ollama': 4}
    config.model_limits = {config.models.entities.model: 1}
    active, maximum = 0, 0
    lock = threading.Lock()

    class Backend:
        def chat(self, payload):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return {'done': True, 'message': {'content': '{"entities": [], "evidence": []}'}}
    runner = StageRunner(Backend(), config, tmp_path)
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(lambda i: runner.call('entities', 'doc' + str(i), 'test', {}, EntityExtraction), range(3)))
    assert maximum == 1
    assert any(t.get('queue_seconds', 0) > 0.01 for t in runner.events.tasks.values())


def custom_definition():
    return ApprovedRelation(name='APPEARS_WITH', uri='urn:dp:APPEARS_WITH',
        definition='Pomocná společná zmínka dvou osob v jedné doložené pasáži; nevyjadřuje sociální vztah.',
        source_types=['Person'], target_types=['Person'], symmetric=True,
        registry_version='custom-test-v1', approved_on='2026-11-19', reviewer='Testující',
        standard_check='Ověřeno jako vlastní analytická vazba; nepovažuje se za sociální vztah ani duplicitní P22.',
        custom_reason='Test typované rozšiřitelnosti.', compatibility='Nová volitelná vrstva 1.2.0.', crm_version='7.1.3')


def test_custom_relation_requires_approved_schema_endpoints_and_evidence(loaded):
    data = loaded.dataset.model_dump()
    data['schema_version'] = '1.2.0'
    definition = custom_definition()
    data['custom_registry'] = [definition.model_dump()]
    data['documents'][0]['relations'] = [{'local_id': 'rel1', 'relation_type': 'APPEARS_WITH',
        'source_entity': 'p1', 'target_entity': 'p2', 'evidence_ids': ['ev1'], 'assertion': 'affirmed', 'status': 'accepted'}]
    dataset = Dataset.model_validate(data)
    graph = project_graph(build_plan(validate_dataset(dataset, loaded.texts)).as_dict())
    edge = next(e for e in graph['edges'] if e['type'] == 'APPEARS_WITH')
    assert len(edge['evidence']) == 1 and edge['evidence'][0]['document_id'] == 'doc_001'
    assert edge['definition'] == definition.definition and edge['origin'] == 'custom'
    invalid = copy.deepcopy(data)
    invalid['custom_registry'] = []
    with pytest.raises(ValueError, match='neschválený'):
        Dataset.model_validate(invalid)
    invalid = copy.deepcopy(data)
    invalid['documents'][0]['relations'][0]['target_entity'] = 'obj1'
    with pytest.raises(ValueError, match='doménu'):
        Dataset.model_validate(invalid)
    invalid = copy.deepcopy(data)
    invalid['documents'][0]['relations'][0]['evidence_ids'] = ['invented']
    with pytest.raises(ValueError, match='důkaz'):
        Dataset.model_validate(invalid)
    invalid = copy.deepcopy(data)
    invalid['documents'][0]['relations'][0]['assertion'] = 'uncertain'
    with pytest.raises(ValueError, match='kladné'):
        Dataset.model_validate(invalid)


def test_custom_relation_shared_extraction_review_and_import_plan(dataset_path, raw_dataset, pipeline_config, tmp_path):
    def mutate(role, value, attempt):
        if role == 'events':
            value['relations'] = [{'local_id': 'r1', 'relation_type': 'APPEARS_WITH',
                'source_entity': 'p1', 'target_entity': 'p2', 'evidence_ids': ['ev1'], 'assertion': 'affirmed'}]
        if role == 'review':
            value['relations'] = [{'local_id': 'r1', 'decision': 'supported', 'reason': 'Doložená společná zmínka.', 'relation_supported': True, 'time_supported': True, 'modality_preserved': True}]
        return value
    config = load_config(pipeline_config)
    config.custom_registry = [custom_definition()]
    output = tmp_path / 'custom-run'
    summary = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output,
                           FakeBackend(raw_dataset, mutate), config_override=config)
    loaded = load_dataset(output / 'dataset.json')
    assert loaded.dataset.schema_version == SCHEMA_VERSION
    assert all(d.relations[0].status == 'accepted' for d in loaded.dataset.documents)
    plan = build_plan(loaded)
    assert len([e for e in plan.edges if e.type == 'APPEARS_WITH']) == 3
    assert plan.custom_relationships[0]['name'] == 'APPEARS_WITH'
    exported = to_toml(config.model_dump())
    assert PipelineConfig.model_validate(tomllib.loads(exported)) == config


def test_ontology_review_records_human_decision_and_updates_future_config(web):
    client, service, backend, config = web
    # Archivní návrhy typů zůstávají čitelné; nová extrakce textové kandidáty nevytváří.
    key = 'legacy-candidate-run'
    root = service.runs / key
    root.mkdir()
    shutil.copyfile(service.project / 'examples/reference.json', root / 'dataset.json')
    dataset = client.get(f'/api/runs/{key}/dataset').json()
    doc = next(d for d in dataset['documents'] if d.get('candidates'))
    candidate = next(c for c in doc['candidates'] if c['kind'] == 'type_proposal')
    body = {'run_id': key, 'document_id': doc['id'], 'candidate_id': candidate['local_id'],
            'accepted': True, 'reviewer': 'Kontrolující', 'name': 'APPEARS_WITH',
            'definition': custom_definition().definition, 'source_types': ['Person'], 'target_types': ['Person'],
            'standard_check': custom_definition().standard_check}
    response = client.post('/api/ontology/review', json=body)
    assert response.status_code == 201, response.text
    future = service.config_for({'config': config})
    assert future.custom_registry[0].name == 'APPEARS_WITH'
    assert not client.get(f'/api/runs/{key}/dataset').json().get('custom_registry')
    assert client.post('/api/ontology/review', json=body).status_code == 422


def test_retry_reuses_immutable_sources_after_library_deletion(web):
    client, service, backend, config = web
    key, docs = launch(web)
    client.delete('/api/documents/' + docs[0]['id'] + '?confirmed=true')
    response = client.post(f'/api/runs/{key}/retry', json={})
    assert response.status_code == 202, response.text
    assert wait_job(service, response.json()['id'])['status'] == 'complete'
    before = len(backend.requests)
    step = client.post(f'/api/runs/{key}/retry-stage', json={'scope': docs[0]['id'], 'stage': 'events'})
    assert step.status_code == 202, step.text
    assert wait_job(service, step.json()['id'])['status'] == 'complete'
    assert len(backend.requests) == before + 1


def test_component_recovers_valid_events_and_exposes_quarantine_without_followup_calls(web):
    client, service, backend, config = web
    original = copy.deepcopy(backend.docs['doc_001'])
    source = {key: original[key] for key in ('id', 'source_file', 'synthetic')}
    document = {**original, 'events': [], 'relations': []}

    def broken_event(role, data, call):
        if role == 'events':
            bad = copy.deepcopy(data['events'][0])
            bad.update(local_id='bad_transfer', acquirer=None, former_owner=None)
            data['events'].append(bad)
        return data

    backend.mutate = broken_event
    response = client.post('/api/components/run', json={'stage': 'events', 'config': config,
        'data': {'source': source, 'text': backend.texts['doc_001'], 'document': document}})
    assert response.status_code == 202, response.text
    job = wait_job(service, response.json()['id'])
    assert job['status'] == 'partial'
    assert job['summary']['discarded_records'] == 1
    assert len(backend.requests) == 2
    output = client.get(f"/api/runs/{job['id']}/artifact/output.json").json()
    assert len(output['document']['events']) == 1
    report_path = output['record_recoveries'][0]['artifact']
    report = client.get(f"/api/runs/{job['id']}/artifact/{report_path}").json()
    assert report['quarantined'][0]['local_id'] == 'bad_transfer'
    assert report['quarantined'][0]['raw']['acquirer'] is None
    assert job['audit']['summary']['discarded_records'] == 1
    task = next(t for t in job['tasks'] if t['stage'] == 'events')
    assert task['status'] == 'partial' and task['recovery']['artifact'] == report_path


def test_manual_review_keeps_evidence_and_cascades_dependencies(web):
    client, service, backend, config = web
    key, docs = launch(web)
    dataset = client.get(f'/api/runs/{key}/dataset').json()
    doc = dataset['documents'][0]
    before = client.get('/api/graph', params={'run_id': key}).json()
    response = client.post(f'/api/runs/{key}/record-review', json={'document_id': doc['id'], 'kind': 'entities',
        'local_id': doc['entities'][0]['local_id'], 'accepted': False, 'reviewer': 'Člověk', 'reason': 'Vyžaduje nové posouzení zdroje.'})
    assert response.status_code == 200, response.text
    revision = response.json()['id']
    revised = client.get(f'/api/runs/{key}/dataset', params={'revision': revision}).json()
    assert revised['documents'][0]['entities'][0]['status'] == 'rejected'
    assert revised['documents'][0]['events'][0]['status'] == 'requires_review'
    assert client.get('/api/graph', params={'run_id': key}).json() == before
    # Přijetí události nesmí obejít odmítnutého účastníka.
    blocked = client.post(f'/api/runs/{key}/record-review', json={'document_id': doc['id'], 'kind': 'events',
        'local_id': doc['events'][0]['local_id'], 'accepted': True, 'reviewer': 'Člověk', 'reason': 'Pokus o přijetí s nevalidním účastníkem.'})
    assert blocked.status_code == 422


def test_confidence_threshold_and_human_revision_preserve_original_score(web):
    client, service, backend, config = web
    config.update(acceptance='confidence_threshold', confidence_threshold_percent=90)
    def score(role, data, call):
        if role == 'review':
            for field in ('entities', 'events'):
                for item in data[field]:
                    item['confidence_percent'] = 95 if field == 'entities' else 80
        return data
    backend.mutate = score
    key, _ = launch(web)
    original = client.get(f'/api/runs/{key}/dataset').json()
    doc = original['documents'][0]
    event = doc['events'][0]
    assert event['status'] == 'requires_review' and event['confidence_percent'] == 80
    response = client.post(f'/api/runs/{key}/record-review', json={'document_id': doc['id'], 'kind': 'events',
        'local_id': event['local_id'], 'accepted': True, 'reviewer': 'Test ruční revize', 'reason': 'Role i čas odpovídají citovanému textu.'})
    assert response.status_code == 200, response.text
    revisions = client.get(f'/api/runs/{key}/revisions').json()
    revised = client.get(f'/api/runs/{key}/dataset', params={'revision': revisions[-1]['id']}).json()
    assert revised['documents'][0]['events'][0]['status'] == 'accepted'
    assert revised['documents'][0]['events'][0]['confidence_percent'] == 80
    assert client.get(f'/api/runs/{key}/dataset').json() == original


def test_audit_file_is_only_visible_when_complete_and_never_overwrites(tmp_path, monkeypatch):
    from kg_pipeline.extraction import runner as module
    target = tmp_path / 'config.json'
    entered, release = threading.Event(), threading.Event()
    original = module.json.dump

    def paused_dump(value, stream, **kwargs):
        stream.write(' ')
        stream.flush()
        entered.set()
        assert release.wait(3)
        original(value, stream, **kwargs)
    monkeypatch.setattr(module.json, 'dump', paused_dump)
    thread = threading.Thread(target=module.write_json, args=(target, {'complete': True}))
    thread.start()
    try:
        assert entered.wait(3)
        assert not target.exists()
    finally:
        release.set()
        thread.join(3)
    assert json.loads(target.read_text()) == {'complete': True}
    with pytest.raises(FileExistsError):
        module.write_json(target, {'complete': False})
    assert json.loads(target.read_text()) == {'complete': True}
    assert not list(tmp_path.glob('*.tmp'))


def test_graph_explains_missing_events_without_importing_them(web):
    client, service, _, _ = web
    key, docs = launch(web)
    source = service.runs / key / 'dataset.json'
    data = json.loads(source.read_text())
    data['documents'][1]['events'][0]['status'] = 'requires_review'
    atomic_json(source, data)
    loaded = load_dataset(source)
    atomic_json(service.runs / key / 'graph-plan.json', build_plan(loaded).as_dict())
    response = client.get('/api/graph', params={'run_id': key}).json()
    summary = response['review_summary']
    assert summary['events_total'] == 3
    assert summary['events_accepted'] == 2 and summary['events_requiring_review'] == 1
    assert summary['pending_identity_links'] == 2
    assert len([node for node in response['nodes'] if node['type'] == 'Acquisition']) == 2
    filtered = client.get('/api/graph', params={'run_id': key, 'document_ids': data['documents'][1]['id']}).json()
    assert filtered['review_summary']['events_total'] == 1
    assert filtered['review_summary']['events_accepted'] == 0
