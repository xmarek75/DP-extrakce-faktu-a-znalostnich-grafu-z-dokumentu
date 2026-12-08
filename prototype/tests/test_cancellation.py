"""Zastavení požadavku, čekajících workerů a celého webového běhu bez ztráty auditu."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kg_pipeline.extraction.cancellation import CancellationToken, PipelineCancelled
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.ollama import OllamaClient, OllamaError
from kg_pipeline.extraction.pipeline import run_pipeline
from kg_pipeline.ingestion import load_dataset
from test_pipeline import FakeBackend, pipeline_config
from test_web import web, wait_job, launch


@pytest.mark.parametrize('send_headers', [False, True])
def test_cancel_closes_stalled_http_before_headers_or_body(pipeline_config, send_headers):
    started, disconnected = threading.Event(), threading.Event()
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            if send_headers:
                self.send_response(200)
                self.send_header('Content-Length', '1000')
                self.end_headers()
                self.wfile.flush()
            started.set()
            self.connection.settimeout(4)
            try:
                if self.connection.recv(1) == b'': disconnected.set()
            except OSError:
                pass
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    config = load_config(pipeline_config).model_copy(update={'base_url': f'http://127.0.0.1:{server.server_port}', 'timeout_seconds': 30})
    client = OllamaClient(config)
    token = CancellationToken()
    client.bind_cancellation(token)
    try:
        with ThreadPoolExecutor() as pool:
            future = pool.submit(client.chat, {'model': 'local', 'stream': False})
            assert started.wait(2)
            began = time.monotonic()
            token.cancel()
            with pytest.raises(PipelineCancelled): future.result(timeout=2)
            assert time.monotonic() - began < 2
            assert disconnected.wait(2)
    finally:
        token.cancel()
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_cancel_before_http_never_connects(pipeline_config, monkeypatch):
    token = CancellationToken()
    token.cancel()
    client = OllamaClient(load_config(pipeline_config))
    client.bind_cancellation(token)
    connected = []
    monkeypatch.setattr('http.client.HTTPConnection.connect', lambda self: connected.append(True))
    with pytest.raises(PipelineCancelled): client.chat({'model': 'local'})
    assert connected == []


def test_cancel_callbacks_are_scoped_and_idempotent():
    token = CancellationToken()
    calls = []
    with token.on_cancel(lambda: calls.append('removed')): pass
    with token.on_cancel(lambda: calls.append('active')):
        token.cancel()
        token.cancel()
    with token.on_cancel(lambda: calls.append('late')): pass
    assert calls == ['active', 'late']


class BlockingBackend(FakeBackend):
    def __init__(self, reference, stop_at='doc_002'):
        super().__init__(reference)
        self.stop_at = stop_at
        self.entered = threading.Event()
        self.released = threading.Event()
        self.calls_started = 0
    def bind_cancellation(self, token):
        self.token = token
    def chat(self, payload):
        self.calls_started += 1
        data = json.loads(payload['messages'][1]['content'])
        if payload['model'].startswith('entities-') and (self.stop_at is None or data.get('document_id') == self.stop_at):
            with self.token.on_cancel(self.released.set):
                self.entered.set()
                assert self.released.wait(5)
                self.token.check()
        return super().chat(payload)


def test_pipeline_cancel_preserves_completed_document_and_skips_remaining_work(dataset_path, raw_dataset, pipeline_config, tmp_path):
    token = CancellationToken()
    backend = BlockingBackend(raw_dataset)
    root = tmp_path / 'cancelled'
    with ThreadPoolExecutor() as pool:
        future = pool.submit(run_pipeline, dataset_path.parent / 'input.json', pipeline_config, root, backend, cancellation=token)
        try:
            assert backend.entered.wait(3)
            token.cancel()
            with pytest.raises(PipelineCancelled): future.result(timeout=3)
        finally:
            token.cancel()
    loaded = load_dataset(root / 'dataset.json')
    assert [doc.id for doc in loaded.dataset.documents] == ['doc_001']
    assert (root / 'graph-plan.json').exists() and (root / 'documents/doc_001.review.json').exists()
    audit = json.loads((root / 'run.json').read_text())
    assert audit['status'] == 'cancelled' and audit['summary']['documents'] == 1
    assert len(audit['calls']) == 4 and audit['calls'][-1]['status'] == 'cancelled'
    assert len(backend.requests) == 3  # žádná identita ani nový opravný pokus
    statuses = [json.loads(p.read_text())['status'] for p in root.glob('tasks/*/*.json')]
    assert not {'queued', 'running', 'failed'} & set(statuses)


def test_cancellation_unblocks_document_workers_waiting_for_llm_slot(dataset_path, raw_dataset, pipeline_config, tmp_path):
    token = CancellationToken()
    backend = BlockingBackend(raw_dataset, None)
    config = load_config(pipeline_config)
    config.max_concurrent_documents = 3
    root = tmp_path / 'workers'
    with ThreadPoolExecutor() as pool:
        future = pool.submit(run_pipeline, dataset_path.parent / 'input.json', pipeline_config, root, backend,
                             config_override=config, cancellation=token)
        try:
            assert backend.entered.wait(3)
            token.cancel()
            with pytest.raises(PipelineCancelled): future.result(timeout=3)
        finally:
            token.cancel()
    assert backend.calls_started == 1
    assert json.loads((root / 'run.json').read_text())['status'] == 'cancelled'
    assert all(json.loads(p.read_text())['status'] not in {'queued', 'running'} for p in root.glob('tasks/*/*.json'))


def test_cancel_api_is_idempotent_closes_sse_and_allows_next_run(web, monkeypatch):
    client, service, backend, config = web
    entered, released = threading.Event(), threading.Event()
    state = {'blocked': False}
    original = backend.chat
    monkeypatch.setattr(backend, 'bind_cancellation', lambda token: state.update(token=token), raising=False)
    def chat(payload):
        if not state['blocked']:
            state['blocked'] = True
            with state['token'].on_cancel(released.set):
                entered.set()
                assert released.wait(5)
                state['token'].check()
        return original(payload)
    monkeypatch.setattr(backend, 'chat', chat)
    docs = client.post('/api/documents/examples').json()
    response = client.post('/api/runs', json={'document_ids': [doc['id'] for doc in docs], 'config': config})
    key = response.json()['id']
    try:
        assert entered.wait(3)
        assert client.post(f'/api/runs/{key}/cancel').status_code == 202
        assert client.post(f'/api/runs/{key}/cancel').status_code == 202
        job = wait_job(service, key)
        assert job['status'] == 'cancelled' and job['cancel_requested_at']
        assert json.loads((service.runs / key / 'run.json').read_text())['cancel_requested_at'] == job['cancel_requested_at']
        assert service.active is None and key not in service.cancellations
        assert client.post(f'/api/runs/{key}/cancel').json()['status'] == 'cancelled'
        assert '"status": "cancelled"' in client.get(f'/api/runs/{key}/events').text
        next_key, _ = launch(web)
        assert next_key != key
    finally:
        released.set()


def test_queued_cancel_preserves_inputs_without_calling_model(web):
    client, service, backend, config = web
    release = threading.Event()
    blocker = service.executor.submit(lambda: release.wait(5))
    docs = client.post('/api/documents/examples').json()
    response = client.post('/api/runs', json={'document_ids': [doc['id'] for doc in docs], 'config': config})
    key = response.json()['id']
    try:
        assert client.post(f'/api/runs/{key}/cancel').json()['status'] == 'cancelling'
    finally:
        release.set()
        blocker.result(timeout=2)
    job = wait_job(service, key)
    assert job['status'] == 'cancelled' and job['cancel_requested_at']
    assert backend.requests == []
    root = service.runs / key
    assert (root / 'input.json').exists() and len(list((root / 'documents').glob('*.txt'))) == 3
    assert client.post('/api/runs/nonexistent/cancel').status_code == 404


def test_cancel_during_import_waits_for_atomic_operation_and_keeps_its_result(web, loaded, monkeypatch):
    client, service, _, config = web
    entered, release = threading.Event(), threading.Event()
    def import_loaded(value):
        entered.set()
        assert release.wait(5)
        return {'created_data_nodes': 1, 'created_edges': 0}
    monkeypatch.setattr(service, 'import_loaded', import_loaded)
    response = client.post('/api/components/run', json={'stage': 'import', 'config': config,
        'data': {'dataset': loaded.dataset.model_dump(), 'texts': loaded.texts}})
    key = response.json()['id']
    try:
        assert entered.wait(2)
        assert client.post(f'/api/runs/{key}/cancel').json()['status'] == 'cancelling'
        assert service.active == key
    finally:
        release.set()
    job = wait_job(service, key)
    assert job['status'] == 'cancelled'
    output = client.get(f'/api/runs/{key}/artifact/output.json').json()
    assert output['result']['created_data_nodes'] == 1
    assert json.loads((service.runs / key / 'run.json').read_text())['status'] == 'cancelled'
