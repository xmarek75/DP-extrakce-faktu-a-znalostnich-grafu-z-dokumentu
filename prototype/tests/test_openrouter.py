"""Cloudový poskytovatel se ověřuje pouze lokálními odpověďmi a syntetickými daty."""

import copy
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic import ValidationError

from kg_pipeline.extraction.cancellation import CancellationToken, PipelineCancelled
from kg_pipeline.extraction.config import ModelConfig, load_config
from kg_pipeline.extraction.models import EntityExtraction
from kg_pipeline.extraction.openrouter import OpenRouterClient, OpenRouterError, model_record, strict_schema
from kg_pipeline.extraction.pipeline import check_inventory, evidence_schema, run_pipeline
from kg_pipeline.ingestion import load_dataset
from kg_pipeline.schema import Dataset
from kg_pipeline.extraction.runner import StageFailure
from test_pipeline import FakeBackend, pipeline_config


def catalog_model(name='test/entities', **overrides):
    return {'id': name, 'name': 'Testovací model', 'architecture': {
        'input_modalities': ['text'], 'output_modalities': ['text']},
        'context_length': 32000, 'pricing': {'prompt': '0.000001', 'completion': '0.000003'},
        'supported_parameters': ['structured_outputs', 'response_format', 'temperature', 'seed', 'max_tokens'],
        **overrides}


def test_credit_balance_and_key_limit_are_separate_and_response_is_allowlisted(monkeypatch, pipeline_config):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'private-credit-key')
    responses = {
        '/api/v1/key': {'data': {'usage': 3, 'limit': 10, 'limit_remaining': 7,
                               'effective_budget': {'remaining_usd': 5},
                               'label': 'private-credit-key', 'creator_user_id': 'private-user'}},
        '/api/v1/credits': {'data': {'total_credits': 20, 'total_usage': 8}},
    }
    client = OpenRouterClient(load_config(pipeline_config))
    monkeypatch.setattr(client, '_request', lambda path: responses[path])
    result = client.credits()
    assert result == {'key_usage_usd': 3, 'key_limit_usd': 10, 'key_remaining_usd': 7,
                      'account_balance_usd': 12, 'effective_budget_remaining_usd': 5}
    assert 'private' not in json.dumps(result)


@pytest.mark.parametrize('remaining', [None, 0, 7])
def test_credit_endpoint_denial_keeps_key_usage_without_inventing_account_balance(monkeypatch, pipeline_config, remaining):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'private-credit-key')
    client = OpenRouterClient(load_config(pipeline_config))
    def request(path):
        if path.endswith('/credits'):
            raise OpenRouterError('Forbidden', status_code=403)
        return {'data': {'usage': 3, 'limit': None if remaining is None else 10, 'limit_remaining': remaining}}
    monkeypatch.setattr(client, '_request', request)
    result = client.credits()
    assert result['account_balance_usd'] is None
    assert result['key_remaining_usd'] == remaining
    assert result['key_usage_usd'] == 3


def test_credit_failure_and_malformed_amounts_do_not_return_zero(monkeypatch, pipeline_config):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'private-credit-key')
    client = OpenRouterClient(load_config(pipeline_config))
    monkeypatch.setattr(client, '_request', lambda path: {'data': {'usage': True, 'total_credits': float('nan'), 'total_usage': 0}})
    with pytest.raises(OpenRouterError, match='Nepodařilo se načíst'):
        client.credits()


def test_provider_config_preserves_local_defaults_and_requires_explicit_cloud():
    assert ModelConfig(model='local-test').provider == 'ollama'
    assert ModelConfig(provider='openrouter', model='vendor/cloud-model').provider == 'openrouter'
    with pytest.raises(ValidationError): ModelConfig(provider='ollama', model='vendor/cloud-model')
    with pytest.raises(ValidationError): ModelConfig(provider='openrouter', model='no-provider-slug')


def test_strict_schema_keeps_enum_bounds_and_nullable_fields():
    original = evidence_schema(EntityExtraction, 'Původní přesný text.')
    adapted = strict_schema(original)
    assert adapted['$defs']['Quote']['properties']['text']['enum'] == ['Původní přesný text.']
    assert adapted['required'] == list(adapted['properties'])
    assert adapted['$defs']['ExtractedEntity']['required'] == list(adapted['$defs']['ExtractedEntity']['properties'])
    assert {'type': 'null'} in adapted['$defs']['ExtractedEntity']['properties']['proposed_type']['anyOf']
    assert original != adapted  # Úprava nezasahuje původní Ollama schéma.


def test_native_request_and_catalog_metadata(monkeypatch, pipeline_config):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'private-test-key')
    client = OpenRouterClient(load_config(pipeline_config))
    client._models = [model_record(catalog_model())]
    settings = ModelConfig(provider='openrouter', model='test/entities', think=True)
    payload = client.prepare_request(settings, {'messages': [], 'format': EntityExtraction.model_json_schema()})
    assert payload['provider'] == {'require_parameters': True}
    assert payload['response_format']['json_schema']['strict'] is True
    assert payload['max_tokens'] == settings.num_predict
    assert payload['seed'] == settings.seed
    assert not {'num_ctx', 'num_predict', 'think', 'keep_alive', 'options', 'Authorization'} & payload.keys()
    assert 'private-test-key' not in json.dumps(payload)
    client._models[0]['supported_parameters'].remove('seed')
    assert 'seed' not in client.prepare_request(settings, {'messages': [], 'format': {}})
    assert client._models[0]['pricing']['prompt'] == '0.000001'


@pytest.mark.parametrize('change', [
    {'supported_parameters': ['response_format']},
    {'architecture': {'input_modalities': ['text'], 'output_modalities': ['image']}},
    {'endpoints': ['/api/v1/embeddings']},
])
def test_non_schema_or_non_chat_models_are_not_compatible(change):
    assert model_record(catalog_model(**change))['compatible'] is False


@pytest.mark.parametrize('code,retryable', [(400, False), (401, False), (402, False), (403, False),
                                          (404, False), (408, True), (429, True), (503, True)])
def test_error_codes_have_safe_actionable_messages(code, retryable):
    with pytest.raises(OpenRouterError) as error: OpenRouterClient._http_error(code)
    assert error.value.retryable == retryable
    assert str(code) in str(error.value)
    assert error.value.response is None


def install_fake_providers(monkeypatch, reference, *, missing_cost=False):
    """Přeloží nativní odpovědi testovacího API do skutečného klienta OpenRouteru."""
    cloud_calls, local_calls = [], []
    fake = FakeBackend(reference)

    def request(self, path, payload=None):
        if path.endswith('/models'):
            return {'data': [catalog_model('test/' + role) for role in ('entities', 'events', 'review', 'identity')]}
        assert path == '/api/v1/chat/completions'
        cloud_calls.append(copy.deepcopy(payload))
        role = payload['model'].split('/')[-1]
        response = fake.chat({'model': role + '-model:local', 'messages': payload['messages']})
        return {'model': payload['model'] + '-resolved', 'provider': 'test-upstream',
            'choices': [{'message': response['message'], 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 17, 'completion_tokens': 31, **({} if missing_cost else {'cost': 0.001})}}

    class Local:
        def __init__(self, config): pass
        def bind_cancellation(self, cancellation): pass
        def inventory(self): return fake.inventory()
        def chat(self, payload):
            local_calls.append(copy.deepcopy(payload))
            return fake.chat(payload)

    monkeypatch.setenv('OPENROUTER_API_KEY', 'never-log-this-key')
    monkeypatch.setattr(OpenRouterClient, '_request', request)
    monkeypatch.setattr('kg_pipeline.extraction.providers.OllamaClient', Local)
    return cloud_calls, local_calls


@pytest.mark.parametrize('cloud_roles', [
    ('entities', 'events', 'review', 'identity'), ('review',), (),
])
def test_pipeline_routes_each_role_and_audits_actual_model_and_cost(
        monkeypatch, raw_dataset, dataset_path, pipeline_config, tmp_path, cloud_roles):
    cloud, local = install_fake_providers(monkeypatch, raw_dataset)
    config = load_config(pipeline_config)
    for role in cloud_roles:
        settings = getattr(config.models, role)
        settings.provider, settings.model = 'openrouter', 'test/' + role
    if len(cloud_roles) == 4:
        monkeypatch.setattr('kg_pipeline.extraction.providers.OllamaClient', lambda config:
                            (_ for _ in ()).throw(AssertionError('Ollama se nesmí kontaktovat.')))
    output = tmp_path / 'run'
    result = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, config_override=config)
    assert result['accepted_events'] == 3
    audit = json.loads((output / 'run.json').read_text())
    assert audit['api_cost_usd'] == pytest.approx(len(cloud) * 0.001)
    assert len(cloud) + len(local) == 10
    assert {call['model'].split('/')[-1] for call in cloud} == set(cloud_roles)
    for call in audit['calls']:
        if call['provider'] == 'openrouter':
            assert call['model'] == call['requested_model'] + '-resolved'
            assert call['upstream_provider'] == 'test-upstream'
    loaded = load_dataset(output / 'dataset.json')
    assert loaded.dataset.provenance.providers == {role: s.provider for role, s in config.models}
    assert loaded.dataset.provenance.extraction_method == ('llm_pipeline' if cloud_roles else 'ollama_pipeline')
    assert all('never-log-this-key' not in file.read_text() for file in output.rglob('*.json'))


def test_unknown_cloud_cost_is_not_reported_as_zero(monkeypatch, raw_dataset, dataset_path, pipeline_config, tmp_path):
    install_fake_providers(monkeypatch, raw_dataset, missing_cost=True)
    config = load_config(pipeline_config)
    config.models.review.provider, config.models.review.model = 'openrouter', 'test/review'
    output = tmp_path / 'run'
    run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, config_override=config)
    audit = json.loads((output / 'run.json').read_text())
    assert audit['api_cost_usd'] is None
    assert audit['api_cost_complete'] is False


def test_missing_key_fails_before_network(monkeypatch, pipeline_config):
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    client = OpenRouterClient(load_config(pipeline_config))
    monkeypatch.setattr(client, '_request', lambda *args: pytest.fail('Nesmí volat síť.'))
    with pytest.raises(OpenRouterError, match='OPENROUTER_API_KEY'):
        client.inventory()


def test_invalid_cloud_extraction_still_fails_evidence_validation(monkeypatch, raw_dataset, dataset_path, pipeline_config, tmp_path):
    install_fake_providers(monkeypatch, raw_dataset)
    original = OpenRouterClient._request
    def request(self, path, payload=None):
        response = original(self, path, payload)
        if payload is not None:
            response['choices'][0]['message']['content'] = json.dumps({'entities': [],
                'evidence': [{'local_id': 'ev1', 'text': 'Vymyšlený důkaz.'}], 'relations': []})
        return response
    monkeypatch.setattr(OpenRouterClient, '_request', request)
    config = load_config(pipeline_config)
    config.models.entities.provider, config.models.entities.model = 'openrouter', 'test/entities'
    output = tmp_path / 'run'
    with pytest.raises(StageFailure):
        run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, config_override=config)
    assert not (output / 'dataset.json').exists()
    assert len(json.loads((output / 'run.json').read_text())['calls']) == 2


def test_success_response_is_normalized_and_redacts_key(monkeypatch, pipeline_config):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'private-test-key')
    client = OpenRouterClient(load_config(pipeline_config))
    monkeypatch.setattr(client, '_request', lambda *args: {
        'model': 'vendor/actual-model', 'provider': 'upstream',
        'choices': [{'message': {'content': '{"value":"private-test-key"}'}, 'finish_reason': 'length'}],
        'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'cost': 0.05}})
    result = client.chat({})
    assert result['done'] is False and result['done_reason'] == 'length'
    assert result['api_cost_usd'] == 0.05
    assert result['prompt_eval_count'] == 10 and result['eval_count'] == 20
    assert 'private-test-key' not in json.dumps(result)


def test_http_error_body_never_reaches_diagnostics(monkeypatch, pipeline_config):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'never-log-this-key')
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.headers['Authorization'] == 'Bearer never-log-this-key'
            self.rfile.read(int(self.headers['Content-Length']))
            self.send_response(401); self.end_headers()
            try: self.wfile.write(b'{"error":"never-log-this-key"}')
            except OSError: pass
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    monkeypatch.setattr('kg_pipeline.extraction.openrouter.HTTPSConnection',
                        lambda *args, **kwargs: HTTPConnection('127.0.0.1', server.server_port, **kwargs))
    try:
        with pytest.raises(OpenRouterError) as error:
            OpenRouterClient(load_config(pipeline_config))._request('/api/v1/chat/completions', {})
        assert 'never-log-this-key' not in str(error.value)
        assert error.value.response is None
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)


@pytest.mark.parametrize('status', [429, 503, 402])
def test_http_retry_after_is_propagated_without_error_body(monkeypatch, pipeline_config, status):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'private-test-key')
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            self.send_response(status); self.send_header('Retry-After', '0.5'); self.end_headers()
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    monkeypatch.setattr('kg_pipeline.extraction.openrouter.HTTPSConnection',
                        lambda *args, **kwargs: HTTPConnection('127.0.0.1', server.server_port, **kwargs))
    try:
        with pytest.raises(OpenRouterError) as error:
            OpenRouterClient(load_config(pipeline_config))._request('/api/v1/chat/completions', {})
        assert error.value.retry_after == 0.5
        assert error.value.status_code == status and error.value.retryable
        assert error.value.response is None
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)


@pytest.mark.parametrize('send_headers', [False, True])
def test_cloud_request_cancellation_closes_socket(monkeypatch, pipeline_config, send_headers):
    monkeypatch.setenv('OPENROUTER_API_KEY', 'test-key')
    started, disconnected = threading.Event(), threading.Event()
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            if send_headers:
                self.send_response(200); self.send_header('Content-Length', '1000'); self.end_headers()
                self.wfile.flush()
            started.set(); self.connection.settimeout(4)
            try:
                if self.connection.recv(1) == b'': disconnected.set()
            except OSError: pass
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler); server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    monkeypatch.setattr('kg_pipeline.extraction.openrouter.HTTPSConnection',
                        lambda *args, **kwargs: HTTPConnection('127.0.0.1', server.server_port, **kwargs))
    token = CancellationToken()
    client = OpenRouterClient(load_config(pipeline_config)); client.bind_cancellation(token)
    try:
        with ThreadPoolExecutor() as pool:
            future = pool.submit(client._request, '/api/v1/chat/completions', {})
            assert started.wait(2)
            token.cancel()
            with pytest.raises(PipelineCancelled): future.result(timeout=2)
            assert disconnected.wait(2)
    finally:
        token.cancel(); server.shutdown(); server.server_close(); thread.join(timeout=2)
