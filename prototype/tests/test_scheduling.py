"""Souběh poskytovatelů a sdílené pauzy: mocky, žádné placené požadavky."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from kg_pipeline.extraction.cancellation import CancellationToken, PipelineCancelled
from kg_pipeline.extraction.config import PipelineConfig, load_config
from kg_pipeline.extraction.models import EntityExtraction
from kg_pipeline.extraction.openrouter import OpenRouterClient, OpenRouterError, parse_retry_after
from kg_pipeline.extraction.pipeline import run_pipeline
from kg_pipeline.extraction.runner import StageRunner
from kg_pipeline.extraction.telemetry import ResourceLimits
from test_openrouter import install_fake_providers
from test_pipeline import pipeline_config


def default_config(pipeline_config):
    value = load_config(pipeline_config).model_dump()
    for key in ('max_concurrent_documents', 'max_concurrent_llm_requests', 'provider_limits'):
        value.pop(key)
    return PipelineConfig.model_validate(value)


def test_new_defaults_and_explicit_serial_config(pipeline_config):
    config = default_config(pipeline_config)
    assert config.max_concurrent_documents == config.max_concurrent_llm_requests == 8
    assert config.provider_limits == {'ollama': 1, 'openrouter': 8}
    assert load_config(pipeline_config).max_concurrent_llm_requests == 1
    assert load_config(pipeline_config).max_concurrent_documents == 1


def test_cloud_documents_overlap_without_breaking_dependencies_or_collection_barrier(
        pipeline_config, dataset_path, raw_dataset, tmp_path, monkeypatch):
    install_fake_providers(monkeypatch, raw_dataset)
    original = OpenRouterClient._request
    config = default_config(pipeline_config)
    for role, settings in config.models:
        settings.provider, settings.model = 'openrouter', 'test/' + role
    barrier = threading.Barrier(3)
    lock = threading.Lock()
    finished = set()
    active = maximum = 0

    def event(value):
        if value['status'] == 'complete':
            with lock: finished.add((value['scope'], value['stage']))

    def request(self, path, payload=None):
        nonlocal active, maximum
        if payload is None: return original(self, path, payload)
        role = payload['model'].split('/')[-1]
        context = json.loads(payload['messages'][1]['content'])
        doc_id = context.get('document_id') or context.get('extraction', {}).get('id')
        with lock:
            if role in {'events', 'review'}:
                assert (doc_id, {'events': 'entities', 'review': 'events'}[role]) in finished
            if role == 'identity':
                assert all((d['id'], 'validation') in finished for d in raw_dataset['documents'])
            active += 1
            maximum = max(maximum, active)
        try:
            if role == 'entities': barrier.wait(timeout=3)
            return original(self, path, payload)
        finally:
            with lock: active -= 1

    monkeypatch.setattr(OpenRouterClient, '_request', request)
    summary = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, tmp_path / 'run',
                           config_override=config, on_event=event)
    assert maximum >= 3
    assert summary['documents'] == 3 and summary['accepted_events'] == 3


def test_waiting_local_request_does_not_reserve_cloud_capacity(pipeline_config):
    config = default_config(pipeline_config)
    config.max_concurrent_llm_requests = 2
    limits = ResourceLimits(config)
    local = config.models.entities
    cloud = local.model_copy(update={'provider': 'openrouter', 'model': 'test/model'})
    local_waiting, cloud_started = threading.Event(), threading.Event()
    token = CancellationToken()

    def wait_local():
        local_waiting.set()
        with limits.acquire(local, token): pass

    def run_cloud():
        with limits.acquire(cloud, token): cloud_started.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        with limits.acquire(local, token):
            first = pool.submit(wait_local)
            assert local_waiting.wait(1)
            second = pool.submit(run_cloud)
            assert cloud_started.wait(1)
            second.result(timeout=1)
        first.result(timeout=1)


def test_retry_after_parses_seconds_and_http_date():
    assert parse_retry_after('12.5') == 12.5
    assert parse_retry_after('0') == 0
    assert parse_retry_after('garbage') is None
    assert parse_retry_after('inf') is None
    assert parse_retry_after(None) is None
    future = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=60), usegmt=True)
    assert 58 <= parse_retry_after(future) <= 60
    with pytest.raises(OpenRouterError) as error: OpenRouterClient._http_error(402, 5)
    assert error.value.retryable and error.value.retry_after == 5


def test_provider_cooldown_applies_to_other_cloud_requests(pipeline_config):
    config = default_config(pipeline_config)
    limits = ResourceLimits(config)
    cloud = config.models.entities.model_copy(update={'provider': 'openrouter', 'model': 'test/another-model'})
    started = time.monotonic()
    limits.defer_provider('openrouter', 0.15)
    def request():
        with limits.acquire(cloud): return time.monotonic()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(request)
        with limits.acquire(config.models.entities): pass
        assert future.result(timeout=1) - started >= 0.14


def test_exponential_backoff_respects_server_delay_above_configured_cap(pipeline_config, tmp_path, monkeypatch):
    config = load_config(pipeline_config)
    config.retry_base_delay_seconds, config.retry_max_delay_seconds = 1.0, 3.0
    runner = StageRunner(object(), config, tmp_path)
    monkeypatch.setattr('kg_pipeline.extraction.runner.random.uniform', lambda *args: 0)
    error = OpenRouterError('Dočasná chyba.', retryable=True)
    assert [runner._retry_delay(error, attempt) for attempt in (1, 2, 3)] == [1, 2, 3]
    error.retry_after = 60
    assert runner._retry_delay(error, 1) == 60


def test_cloud_cooldown_releases_global_slot_for_local_model(pipeline_config, tmp_path):
    config = load_config(pipeline_config)
    config.models.entities.provider, config.models.entities.model = 'openrouter', 'test/model'
    token = CancellationToken()
    failed = threading.Event()
    calls = []
    lock = threading.Lock()

    class Backend:
        def chat_for(self, settings, payload):
            with lock:
                calls.append((settings.provider, time.monotonic()))
                cloud_calls = sum(provider == 'openrouter' for provider, _ in calls)
            if settings.provider == 'openrouter' and cloud_calls == 1:
                failed.set()
                raise OpenRouterError('OpenRouter HTTP 429.', retryable=True, status_code=429, retry_after=0.25)
            return {'done': True, 'message': {'content': '{"entities": [], "evidence": []}'}}

    runner = StageRunner(Backend(), config, tmp_path, cancellation=token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(runner.call, 'entities', 'cloud', 'test', {}, EntityExtraction)
        try:
            assert failed.wait(1)
            second = pool.submit(runner.call, 'events', 'local', 'test', {}, EntityExtraction)
            second.result(timeout=1)
            first.result(timeout=2)
        finally: token.cancel()
    assert [provider for provider, _ in calls] == ['openrouter', 'ollama', 'openrouter']
    assert calls[2][1] - calls[0][1] >= 0.24
    first_record = runner.calls[0]
    assert first_record['provider_cooldown'] is True
    assert first_record['retry_delay_seconds'] == 0.25
    assert first_record['http_status'] == 429


@pytest.mark.parametrize('status', [429, None])
def test_cancel_during_long_retry_after_is_prompt(pipeline_config, tmp_path, status):
    config = load_config(pipeline_config)
    config.models.entities.provider, config.models.entities.model = 'openrouter', 'test/model'
    config.retry_base_delay_seconds = config.retry_max_delay_seconds = 60.0
    token = CancellationToken()
    waiting = threading.Event()
    count = 0

    class Backend:
        def chat(self, payload):
            nonlocal count
            count += 1
            raise OpenRouterError('Dočasná chyba OpenRouteru.', retryable=True,
                                  status_code=status, retry_after=60 if status == 429 else None)

    runner = StageRunner(Backend(), config, tmp_path, cancellation=token)
    runner.events.callback = lambda event: waiting.set() if event.get('waiting_for') == 'retry' else None
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(runner.call, 'entities', 'cloud', 'test', {}, EntityExtraction)
        try:
            assert waiting.wait(1)
            started = time.monotonic()
            token.cancel()
            with pytest.raises(PipelineCancelled): result.result(timeout=1)
            assert time.monotonic() - started < 1
        finally: token.cancel()
    assert count == 1
