"""Součet zaznamenaných volání; opakované pokusy se účtují, snapshoty grafu nikoli."""

import json
import math
from pathlib import Path

from kg_pipeline.extraction.telemetry import now, usage_summary


def summarize_usage(runs: Path, active_id: str | None = None) -> dict:
    calls = []
    run_count = unreadable = 0
    paths = list(runs.glob('*/run.json'))
    if active_id and (runs / active_id).is_dir() and runs / active_id / 'run.json' not in paths:
        paths.append(runs / active_id / 'run.json')
    for path in paths:
        try:
            audit = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        except (OSError, ValueError):
            unreadable += 1
            continue
        run_count += 1
        records = {(call.get('scope'), call.get('stage'), call.get('attempt', 1)): call
                   for call in audit.get('calls', []) if isinstance(call, dict)}
        # Audit celého běhu se aktualizuje méně často než jednotlivé pokusy.
        # Stejný pokus se z auditu a živého záznamu započte právě jednou.
        if path.parent.name == active_id:
            for attempt in (path.parent / 'stages').glob('*/*/attempt-*.validation.json'):
                try:
                    call = json.loads(attempt.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    unreadable += 1
                    continue
                records[(call.get('scope'), call.get('stage'), call.get('attempt', 1))] = call
        for call in records.values():
            if not call.get('request_started', True):
                continue
            call = dict(call)
            call.setdefault('provider', audit.get('providers', {}).get(call.get('stage'), 'ollama'))
            for field in ('prompt_eval_count', 'eval_count', 'api_cost_usd'):
                value = call.get(field)
                expected = (int, float) if field == 'api_cost_usd' else (int,)
                if not isinstance(value, expected) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
                    call.pop(field, None)
            calls.append(call)
    summary = usage_summary(calls)
    missing_tokens = sum('prompt_eval_count' not in call or 'eval_count' not in call for call in calls)
    return {**summary, 'total_tokens': summary['prompt_tokens'] + summary['completion_tokens'],
            'request_count': len(calls), 'runs_count': run_count,
            'api_request_count': sum(call['provider'] == 'openrouter' for call in calls),
            'missing_token_calls': missing_tokens, 'tokens_complete': missing_tokens == 0,
            'missing_cost_calls': sum(call['provider'] == 'openrouter' and 'api_cost_usd' not in call for call in calls),
            'unreadable_records': unreadable, 'updated_at': now()}
