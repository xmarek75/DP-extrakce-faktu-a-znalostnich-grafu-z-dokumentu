"""Účtování zahrnuje opravné pokusy, ale nepočítá stejný audit dvakrát."""

import json

import pytest

from kg_pipeline.web.usage import summarize_usage


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


def call(scope='d1', stage='entities', attempt=1, **values):
    return {'scope': scope, 'stage': stage, 'attempt': attempt, 'provider': 'openrouter',
            'request_started': True, 'prompt_eval_count': 10, 'eval_count': 20, 'api_cost_usd': 0.01, **values}


def test_totals_include_failed_retries_components_local_calls_and_cancelled_runs(tmp_path):
    write(tmp_path / 'pipeline/run.json', {'status': 'complete', 'calls': [
        call(status='invalid'), call(attempt=2, status='valid'),
        call(stage='review', provider='ollama', api_cost_usd=None)]})
    write(tmp_path / 'component/run.json', {'status': 'cancelled', 'calls': [
        call(), call(attempt=2, request_started=False)]})
    result = summarize_usage(tmp_path)
    assert result['runs_count'] == 2
    assert result['request_count'] == 4
    assert result['api_request_count'] == 3
    assert result['prompt_tokens'] == 40
    assert result['completion_tokens'] == 80
    assert result['total_tokens'] == 120
    assert result['api_cost_usd'] == pytest.approx(0.03)
    assert result['tokens_complete'] is result['api_cost_complete'] is True


def test_missing_cost_and_tokens_do_not_look_like_measured_zero(tmp_path):
    unmeasured = call(attempt=2)
    for key in ('prompt_eval_count', 'eval_count', 'api_cost_usd'):
        unmeasured.pop(key)
    write(tmp_path / 'failed/run.json', {'calls': [call(), unmeasured]})
    result = summarize_usage(tmp_path)
    assert result['api_cost_usd'] is None
    assert result['known_api_cost_usd'] == 0.01
    assert result['total_tokens'] == 30
    assert result['tokens_complete'] is False
    assert result['missing_cost_calls'] == result['missing_token_calls'] == 1


def test_live_attempts_override_audit_once_and_add_finished_retries(tmp_path):
    root = tmp_path / 'active'
    write(root / 'run.json', {'calls': [call()]})
    write(root / 'stages/d1/entities/attempt-1.validation.json', call())
    write(root / 'stages/d1/entities/attempt-2.validation.json', call(attempt=2))
    result = summarize_usage(tmp_path, 'active')
    assert result['request_count'] == 2
    assert result['total_tokens'] == 60
    assert result['known_api_cost_usd'] == 0.02


def test_live_component_is_visible_before_final_audit(tmp_path):
    write(tmp_path / 'active/stages/d1/entities/attempt-1.validation.json', call())
    assert summarize_usage(tmp_path, 'active')['request_count'] == 1


def test_empty_history_and_unreadable_audit_are_explicit(tmp_path):
    assert summarize_usage(tmp_path)['total_tokens'] == 0
    path = tmp_path / 'broken/run.json'
    path.parent.mkdir()
    path.write_text('{')
    assert summarize_usage(tmp_path)['unreadable_records'] == 1
