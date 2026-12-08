"""Volání jedné role: schéma, omezené opravy, úplný audit a měření."""

import json
import hashlib
import os
import random
import time
from datetime import datetime, timedelta, timezone
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from kg_pipeline.extraction.config import PipelineConfig
from kg_pipeline.extraction.cancellation import CancellationToken, PipelineCancelled
from kg_pipeline.extraction.ollama import ModelBackend, OllamaError, generation_schema
from kg_pipeline.extraction.openrouter import OpenRouterError
from kg_pipeline.extraction import prompts
from kg_pipeline.extraction.telemetry import ResourceLimits, TaskEvents, now
from kg_pipeline.extraction.recovery import recover_records

T = TypeVar("T", bound=BaseModel)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        # Hardlink zveřejní pouze kompletní soubor a atomicky odmítne existující cíl.
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class StageFailure(ValueError):
    pass


class StageRunner:
    def __init__(self, backend: ModelBackend, config: PipelineConfig, root: Path, events=None, cancellation=None):
        self.backend = backend
        self.config = config
        self.root = root
        self.calls: list[dict] = []
        self.recoveries: list[dict] = []
        self.events = events or TaskEvents(root)
        self.limits = ResourceLimits(config)
        self.cancellation = cancellation or CancellationToken()
        bind = getattr(backend, 'bind_cancellation', None)
        if bind:
            bind(self.cancellation)

    def call(self, stage: str, scope: str, prompt: str, context: dict,
             response_model: type[T], check: Callable[[T], object] | None = None,
             response_schema: dict | None = None) -> T:
        settings = getattr(self.config.models, stage)
        self.cancellation.check()
        prompt_meta = {
            'prompt_version': settings.prompt_version,
            'mandatory_prompt_version': prompts.PROMPT_VERSION,
            'prompt_sha256': hashlib.sha256(compose_prompt(prompt, settings).encode('utf-8')).hexdigest(),
        }
        self.events.emit(scope, stage, "queued", queued_at=now(), model=settings.model,
                         provider=settings.provider,
                         **prompt_meta, input=context)
        try:
            with self.events.task(scope, stage, context, model=settings.model,
                                  provider=settings.provider, **prompt_meta,
                                  queue_seconds=0.0) as task:
                result = self._call(stage, scope, prompt, context, response_model, check, response_schema)
                task["output"] = result.model_dump()
                recovery = next((r for r in self.recoveries if r['scope'] == scope and r['stage'] == stage), None)
                if recovery:
                    task.update(status='partial', recovery=recovery,
                                reason=f"Vyřazeno {recovery['discarded_records']} vadných položek; validní výstup pokračuje dál.")
                return result
        except PipelineCancelled:
            self.events.cancel_pending()
            raise

    def _retry_delay(self, error: OpenRouterError, attempt: int) -> float:
        if error.retry_after is not None:
            return error.retry_after
        base = min(self.config.retry_max_delay_seconds, self.config.retry_base_delay_seconds * 2 ** (attempt - 1))
        return min(self.config.retry_max_delay_seconds, base + random.uniform(0, base / 4))

    def _request(self, settings, payload: dict, stage: str, scope: str, attempt: int, record: dict) -> dict:
        queued = time.monotonic()
        self.events.emit(scope, stage, 'queued', attempt=attempt, waiting_for='capacity')
        with self.limits.acquire(settings, self.cancellation):
            self.cancellation.check()
            record['queue_seconds'] = round(time.monotonic() - queued, 3)
            previous = self.events.tasks.get(scope + ':' + stage, {}).get('queue_seconds', 0)
            self.events.emit(scope, stage, 'running', attempt=attempt, waiting_for=None,
                             retry_at=None, retry_delay_seconds=None,
                             queue_seconds=round(previous + record['queue_seconds'], 3))
            started = time.monotonic()
            record['request_started'] = True
            try:
                chat_for = getattr(self.backend, 'chat_for', None)
                return chat_for(settings, payload) if chat_for else self.backend.chat(payload)
            except OpenRouterError as exc:
                record['http_status'] = exc.status_code
                if exc.retryable:
                    delay = self._retry_delay(exc, attempt)
                    record['retry_delay_seconds'] = delay
                    if exc.status_code in {402, 429, 503}:
                        # Pauza je viditelná ostatním workerům dříve, než uvolníme kapacitu.
                        self.limits.defer_provider(settings.provider, delay)
                        record['provider_cooldown'] = True
                raise
            finally:
                record['request_seconds'] = round(time.monotonic() - started, 3)

    def _call(self, stage: str, scope: str, prompt: str, context: dict,
             response_model: type[T], check: Callable[[T], object] | None = None,
             response_schema: dict | None = None) -> T:
        settings = getattr(self.config.models, stage)
        prompt = compose_prompt(prompt, settings)
        schema = generation_schema(response_schema if response_schema is not None else response_model.model_json_schema())
        messages = [
            {"role": "system", "content": prompt + "\nJSON Schema:\n" + json.dumps(schema, ensure_ascii=False)},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ]
        for attempt in range(1, self.config.max_attempts + 1):
            self.cancellation.check()
            prefix = self.root / "stages" / scope / stage / f"attempt-{attempt}"
            payload = {"model": settings.model, "stream": False, "format": schema,
                       "messages": messages.copy(), "keep_alive": "5m",
                       "options": settings.inference_options()}
            if settings.think is not None:
                payload["think"] = settings.think
            prepare = getattr(self.backend, 'prepare_request', None)
            if prepare:
                payload = prepare(settings, payload)
            write_json(prefix.with_suffix(".request.json"), payload)
            started = time.monotonic()
            record = {"stage": stage, "scope": scope, "provider": settings.provider,
                      "requested_model": settings.model, "model": settings.model, "attempt": attempt,
                      "prompt_version": settings.prompt_version,
                      "mandatory_prompt_version": prompts.PROMPT_VERSION,
                      "prompt_sha256": hashlib.sha256(prompt.encode('utf-8')).hexdigest(),
                      "request_started": False}
            self.calls.append(record)
            content = None
            recoverable = None
            try:
                response = self._request(settings, payload, stage, scope, attempt, record)
                write_json(prefix.with_suffix(".response.json"), response)
                self.cancellation.check()
                record.update({key: response[key] for key in (
                    "model", "prompt_eval_count", "eval_count", "total_duration", "load_duration", "api_cost_usd", "upstream_provider"
                ) if key in response})
                content = response.get("message", {}).get("content", "")
                if response.get("done_reason") == "length":
                    raise ValueError("Výstup dosáhl limitu výstupních tokenů. Zkrať dokument nebo zvyš num_predict.")
                if response.get("error") or response.get("done") is not True:
                    raise ValueError(f"Poskytovatel {settings.provider} generování nedokončil.")
                recoverable = json.loads(content)
                value = response_model.model_validate_json(content)
                if check:
                    check(value)
                record.update(status="valid", wall_seconds=round(time.monotonic() - started, 3))
                write_json(prefix.with_suffix(".validation.json"), record)
                return value
            except PipelineCancelled:
                record.update(status="cancelled", wall_seconds=round(time.monotonic() - started, 3))
                write_json(prefix.with_suffix(".validation.json"), record)
                raise
            except (ValueError, OllamaError) as exc:
                if isinstance(exc, ValidationError):
                    details = [{"path": list(e["loc"]), "message": e["msg"]}
                               for e in exc.errors(include_input=False, include_url=False)]
                else:
                    details = str(exc)
                record.update(status="invalid", errors=details,
                              wall_seconds=round(time.monotonic() - started, 3))
                if isinstance(exc, OllamaError) and exc.response is not None:
                    record["transport_response"] = exc.response
                write_json(prefix.with_suffix(".validation.json"), record)
                if isinstance(exc, OllamaError):
                    if not getattr(exc, 'retryable', True):
                        break
                    if isinstance(exc, OpenRouterError) and attempt < self.config.max_attempts:
                        delay = record.get('retry_delay_seconds', 0)
                        try:
                            retry_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat()
                        except OverflowError:
                            retry_at = None
                        self.events.emit(scope, stage, 'queued', waiting_for='retry',
                                         retry_delay_seconds=delay, retry_at=retry_at)
                        if not record.get('provider_cooldown'):
                            self.cancellation.wait(delay)
                    # Síťový výpadek model nemůže opravit změnou extrahovaných dat.
                    continue
                if isinstance(content, str) and content:
                    messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user", "content": "Předchozí pokus neprošel kontrolou. "
                                 "Vrať kompletní opravený JSON podle původního zadání. "
                                 "Zachovej ostatní doložené děje a vazby; oprava jednoho záznamu "
                                 "nesmí odstranit jiný podpořený fakt. Znovu ověř pokrytí hlavních dějů. Chyby: "
                                 + json.dumps(details, ensure_ascii=False)})
        if recoverable is not None:
            self.cancellation.check()
            try:
                recovered = recover_records(stage, recoverable, response_model, check, context)
            except ValueError:
                recovered = None
            if recovered:
                value, report = recovered
                self.cancellation.check()
                artifact = prefix.with_suffix('.recovery.json')
                write_json(artifact, {**report, 'scope': scope, 'attempt': attempt,
                                     'output': value.model_dump()})
                summary = {'scope': scope, 'stage': stage, 'attempt': attempt, 'policy': report['policy'],
                           'artifact': str(artifact.relative_to(self.root)), 'retained': report['retained'],
                           'discarded_records': report['discarded_records']}
                self.recoveries.append(summary)
                record.update(status='partial', recovery=summary)
                return value
        if isinstance(details, list):
            last_error = "; ".join(".".join(map(str, error["path"])) + ": " + error["message"]
                                   for error in details[:3])
        else:
            last_error = details
        raise StageFailure(f"Krok {stage} pro {scope} neprošel po {attempt} pokusech. "
                           f"Poslední kontrola: {last_error[:600]}. Viz audit v {self.root}.")


def mandatory_rules(default: str) -> str:
    extra = (prompts.IDENTITY_REFERENCE_RULES if default == prompts.IDENTITY else
             prompts.STRUCTURED_FACT_RULES if default == prompts.EVENTS else "")
    return prompts.COMMON + extra


def compose_prompt(default: str, settings) -> str:
    task = settings.prompt_text if settings.prompt_text is not None else default
    if task.startswith(prompts.COMMON):
        task = task[len(prompts.COMMON):]
    return (mandatory_rules(default) + "\nInstrukce komponenty:\n" + task
            + "\nDodatečné uživatelské instrukce (podléhají schématu a povinným pravidlům):\n"
            + settings.additional_instructions
            + "\nPovinné výstupní schéma a kontroly aplikace mají přednost před uživatelskými instrukcemi.")
