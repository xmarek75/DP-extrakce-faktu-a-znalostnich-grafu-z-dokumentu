"""Události úloh, audit a sdílené řízení kapacity lokální i cloudové inference."""

import json
import math
import threading
import time
from contextlib import contextmanager
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from kg_pipeline.extraction.cancellation import PipelineCancelled


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def usage_summary(calls: list[dict]) -> dict:
    cloud = [call for call in calls if call.get('provider') == 'openrouter' and call.get('request_started', True)]
    complete = all('api_cost_usd' in call for call in cloud)
    known_cost = math.fsum(call.get('api_cost_usd', 0) for call in cloud)
    return {'prompt_tokens': sum(call.get('prompt_eval_count', 0) for call in calls),
            'completion_tokens': sum(call.get('eval_count', 0) for call in calls),
            'api_cost_usd': known_cost if complete else None, 'known_api_cost_usd': known_cost,
            'api_cost_complete': complete}


def atomic_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class TaskEvents:
    def __init__(self, root: Path, callback=None):
        self.root = root
        self.callback = callback
        self.lock = threading.RLock()
        self.tasks: dict[str, dict] = {}

    def emit(self, scope: str, stage: str, status: str, **values) -> dict:
        with self.lock:
            key = scope + ':' + stage
            task = self.tasks.setdefault(key, {'task_id': uuid4().hex, 'scope': scope, 'stage': stage,
                                                'level': 'collection' if scope == 'collection' else 'document'})
            task.update(status=status, updated_at=now(), **values)
            atomic_json(self.root / 'tasks' / scope / (stage + '.json'), task)
            event = json.loads(json.dumps(task))
            with (self.root / 'events.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + '\n')
            if self.callback:
                self.callback(event)
            return event

    @contextmanager
    def task(self, scope: str, stage: str, input_data=None, **metadata):
        started = time.monotonic()
        self.emit(scope, stage, 'running', started_at=now(), input=input_data, **metadata)
        result = {}
        try:
            yield result
        except PipelineCancelled as exc:
            self.emit(scope, stage, 'cancelled', completed_at=now(), reason=str(exc),
                      elapsed_seconds=round(time.monotonic() - started, 3))
            raise
        except Exception as exc:
            from neo4j.exceptions import DriverError, Neo4jError
            error = 'Neo4j není dostupná. Ověř službu a konfiguraci .env.' if isinstance(exc, (DriverError, Neo4jError)) else str(exc)
            self.emit(scope, stage, 'failed', completed_at=now(), error=error,
                      elapsed_seconds=round(time.monotonic() - started, 3))
            raise
        else:
            extra = {key: result[key] for key in ('recovery', 'reason') if key in result}
            self.emit(scope, stage, result.get('status', 'complete'), completed_at=now(), output=result.get('output'),
                      **extra,
                      elapsed_seconds=round(time.monotonic() - started, 3))

    def cancel_pending(self):
        with self.lock:
            for task in list(self.tasks.values()):
                if task['status'] in {'queued', 'running'}:
                    self.emit(task['scope'], task['stage'], 'cancelled', completed_at=now(),
                              reason='Běh byl zastaven uživatelem.')


class ResourceLimits:
    def __init__(self, config):
        self.global_limit = config.max_concurrent_llm_requests
        self.provider = dict(config.provider_limits)
        self.models = dict(config.model_limits)
        self.active = 0
        self.provider_active = Counter()
        self.model_active = Counter()
        self.cooldowns: dict[str, float] = {}
        self.condition = threading.Condition()

    def defer_provider(self, provider: str, seconds: float) -> None:
        with self.condition:
            self.cooldowns[provider] = max(self.cooldowns.get(provider, 0), time.monotonic() + seconds)
            self.condition.notify_all()

    def _model_key(self, settings) -> str:
        scoped = f'{settings.provider}:{settings.model}'
        return scoped if scoped in self.models else settings.model

    @contextmanager
    def acquire(self, settings, cancellation=None):
        # Všechny podmínky se rezervují atomicky. Čekání na lokální model ani
        # Retry-After nesmí obsadit globální kapacitu pro jiného poskytovatele.
        key = self._model_key(settings)
        with self.condition:
            while True:
                if cancellation:
                    cancellation.check()
                cooldown = self.cooldowns.get(settings.provider, 0) - time.monotonic()
                if (cooldown <= 0 and self.active < self.global_limit
                        and self.provider_active[settings.provider] < self.provider.get(settings.provider, self.global_limit)
                        and self.model_active[key] < self.models.get(key, self.global_limit)):
                    self.active += 1
                    self.provider_active[settings.provider] += 1
                    self.model_active[key] += 1
                    break
                self.condition.wait(timeout=0.1)
        try:
            yield
        finally:
            with self.condition:
                self.active -= 1
                self.provider_active[settings.provider] -= 1
                self.model_active[key] -= 1
                self.condition.notify_all()
