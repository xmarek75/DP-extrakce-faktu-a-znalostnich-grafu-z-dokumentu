"""OpenRouter: pevný HTTPS endpoint, strukturovaný JSON a žádné klíče v auditu."""

import copy
import json
import math
import os
import socket
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException

from kg_pipeline.extraction.cancellation import CancellationToken
from kg_pipeline.extraction.config import PipelineConfig, ModelConfig
from kg_pipeline.extraction.ollama import OllamaError, generation_schema


class OpenRouterError(OllamaError):
    def __init__(self, message: str, *, retryable: bool = False,
                 status_code: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after = retry_after


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            seconds = (date - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


def key_configured() -> bool:
    return bool(os.environ.get('OPENROUTER_API_KEY', '').strip())


def strict_schema(schema: dict) -> dict:
    """Strict poskytovatelé vyžadují všechny vlastnosti; nullable pole zůstávají nullable."""
    def adapt(value):
        if isinstance(value, dict):
            result = {key: adapt(item) for key, item in value.items() if key != 'default'}
            if 'properties' in result:
                result['required'] = list(result['properties'])
                result['additionalProperties'] = False
            return result
        if isinstance(value, list):
            return [adapt(item) for item in value]
        return value
    return adapt(generation_schema(copy.deepcopy(schema)))


def model_record(value: dict) -> dict:
    architecture = value.get('architecture') or {}
    inputs = architecture.get('input_modalities') or []
    outputs = architecture.get('output_modalities') or []
    parameters = value.get('supported_parameters') or []
    endpoints = value.get('endpoints')
    text_model = 'text' in inputs and 'text' in outputs
    structured = 'structured_outputs' in parameters
    chat = endpoints is None or '/api/v1/chat/completions' in endpoints
    return {'name': value['id'], 'id': value['id'], 'display_name': value.get('name') or value['id'],
            'provider': 'openrouter', 'context_length': value.get('context_length'),
            'pricing': {k: v for k, v in (value.get('pricing') or {}).items() if k in {'prompt', 'completion', 'request'}},
            'supported_parameters': parameters, 'input_modalities': inputs, 'output_modalities': outputs,
            'structured_outputs': structured, 'compatible': text_model and structured and chat,
            'compatibility_note': ('Katalog uvádí podporu textu a JSON Schema; endpoint se ověří při volání.'
                                   if text_model and structured and chat else 'Katalog nepotvrzuje podporu textového chatového JSON Schema.')}


class OpenRouterClient:
    def __init__(self, config: PipelineConfig):
        self.config = config
        self.cancellation = CancellationToken()
        self._models = None

    def bind_cancellation(self, cancellation):
        self.cancellation = cancellation

    def _key(self, required: bool) -> str:
        key = os.environ.get('OPENROUTER_API_KEY', '').strip()
        if required and not key:
            raise OpenRouterError('Chybí OPENROUTER_API_KEY. Doplň jej do backendového .env nebo prostředí.')
        if any(ord(char) < 33 or ord(char) > 126 for char in key):
            raise OpenRouterError('OPENROUTER_API_KEY má neplatný formát.')
        return key

    def _sanitize(self, value):
        key = os.environ.get('OPENROUTER_API_KEY', '').strip()
        if isinstance(value, str):
            return value.replace(key, '[REDACTED]') if key else value
        if isinstance(value, dict):
            return {k: self._sanitize(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._sanitize(v) for v in value]
        return value

    def _request(self, path: str, payload: dict | None = None) -> dict:
        key = self._key(required=payload is not None)
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Authorization'] = 'Bearer ' + key
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
        connection = HTTPSConnection('openrouter.ai', timeout=min(3, self.config.timeout_seconds))
        connection.auto_open = 0
        cancellation_socket = None

        def abort():
            for handle in (cancellation_socket, connection.sock):
                if handle is not None:
                    try: handle.shutdown(socket.SHUT_RDWR)
                    except OSError: pass
            connection.close()

        try:
            with self.cancellation.on_cancel(abort):
                self.cancellation.check()
                connection.connect()
                self.cancellation.check()
                # SSLSocket.dup() není podporováno; samostatný raw handle slouží jen k shutdown.
                cancellation_socket = socket.socket(fileno=os.dup(connection.sock.fileno()))
                connection.sock.settimeout(self.config.timeout_seconds)
                connection.request('POST' if payload is not None else 'GET', path, body=body, headers=headers)
                response = connection.getresponse()
                self.cancellation.check()
                if response.status >= 300:
                    self._http_error(response.status, parse_retry_after(response.getheader('Retry-After')))
                raw = response.read(32 * 1024 * 1024 + 1)
                self.cancellation.check()
                if len(raw) > 32 * 1024 * 1024:
                    raise OpenRouterError('OpenRouter překročil limit velikosti odpovědi.')
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise OpenRouterError('OpenRouter vrátil neplatný formát odpovědi.')
                if data.get('error'):
                    code = data['error'].get('code') if isinstance(data['error'], dict) else None
                    self._http_error(code if isinstance(code, int) else 502,
                                     parse_retry_after(response.getheader('Retry-After')))
                return self._sanitize(data)
        except OpenRouterError:
            self.cancellation.check()
            raise
        except (OSError, HTTPException):
            self.cancellation.check()
            raise OpenRouterError('OpenRouter není dostupný nebo vypršel časový limit.', retryable=True) from None
        except (ValueError, UnicodeError):
            self.cancellation.check()
            raise OpenRouterError('OpenRouter nevrátil platný JSON nebo se požadavek nepodařilo sestavit.') from None
        finally:
            connection.close()
            if cancellation_socket is not None:
                cancellation_socket.close()

    @staticmethod
    def _http_error(status: int, retry_after: float | None = None):
        messages = {400: 'Požadavek byl odmítnut. Ověř podporu JSON Schema a parametrů modelu.',
                    401: 'API klíč chybí nebo je neplatný.', 402: 'Nedostatek kreditu.',
                    403: 'Přístup byl odmítnut.', 404: 'Model nebo endpoint nebyl nalezen.',
                    408: 'Vypršel časový limit.', 429: 'Byl překročen limit požadavků.'}
        if status == 402 and retry_after is not None:
            messages[402] = 'Dočasný limit souběžných výdajů; server požaduje odklad.'
        raise OpenRouterError(f'OpenRouter HTTP {status}: ' + messages.get(status, 'Služba nebo vybraný endpoint je nedostupný.'),
                              retryable=status in {408, 429, 500, 502, 503, 504} or (status == 402 and retry_after is not None),
                              status_code=status, retry_after=retry_after)

    def models(self) -> list[dict]:
        data = self._request('/api/v1/models').get('data')
        if not isinstance(data, list):
            raise OpenRouterError('OpenRouter nevrátil platný katalog modelů.')
        self._models = [model_record(item) for item in data if isinstance(item, dict) and isinstance(item.get('id'), str)]
        return self._models

    def inventory(self) -> dict:
        self._key(required=True)
        return {'server': {'provider': 'openrouter'}, 'models': self.models()}

    def credits(self) -> dict:
        """Pouze částky; identifikátory účtu ani popisek klíče neopouštějí backend."""
        self._key(required=True)

        def money(data, field):
            value = data.get(field) if isinstance(data, dict) else None
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                return value
            return None

        result = {'key_usage_usd': None, 'key_limit_usd': None, 'key_remaining_usd': None,
                  'account_balance_usd': None, 'effective_budget_remaining_usd': None}
        available = False
        try:
            data = self._request('/api/v1/key').get('data')
            if isinstance(data, dict) and money(data, 'usage') is not None:
                available = True
                for source, target in (('usage', 'key_usage_usd'), ('limit', 'key_limit_usd'),
                                       ('limit_remaining', 'key_remaining_usd')):
                    result[target] = money(data, source)
                result['effective_budget_remaining_usd'] = money(data.get('effective_budget'), 'remaining_usd')
        except OpenRouterError:
            pass
        try:
            data = self._request('/api/v1/credits').get('data')
            purchased, spent = money(data, 'total_credits'), money(data, 'total_usage')
            if purchased is not None and spent is not None:
                available = True
                result['account_balance_usd'] = purchased - spent
        except OpenRouterError:
            pass
        if not available:
            raise OpenRouterError('Nepodařilo se načíst kredit OpenRouteru. Ověř připojení a platnost API klíče.')
        return result

    def prepare_request(self, settings: ModelConfig, payload: dict) -> dict:
        self._key(required=True)
        model = next((m for m in (self._models if self._models is not None else self.models()) if m['id'] == settings.model), None)
        if model is None or not model['compatible']:
            raise OpenRouterError('Vybraný model nemá v aktuálním katalogu potvrzenou podporu textového JSON Schema.')
        parameters = model['supported_parameters']
        result = {'model': settings.model, 'messages': payload['messages'], 'stream': False,
                'max_tokens': settings.num_predict,
                'provider': {'require_parameters': True},
                'response_format': {'type': 'json_schema', 'json_schema': {
                    'name': 'kg_extraction', 'strict': True, 'schema': strict_schema(payload['format'])}}}
        for name in ('temperature', 'seed'):
            if name in parameters:
                result[name] = getattr(settings, name)
        return result

    def chat(self, payload: dict) -> dict:
        data = self._request('/api/v1/chat/completions', payload)
        choices = data.get('choices')
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise OpenRouterError('OpenRouter nevrátil žádný výstup modelu.')
        choice = choices[0]
        if choice.get('error'):
            error = choice['error']
            code = error.get('code') if isinstance(error, dict) else None
            self._http_error(code if isinstance(code, int) else 502)
        message = choice.get('message') or {}
        if not isinstance(message, dict):
            raise OpenRouterError('OpenRouter vrátil neplatnou zprávu modelu.')
        if message.get('refusal') or choice.get('finish_reason') in {'content_filter', 'error'}:
            raise OpenRouterError('Model odmítl požadavek nebo jej poskytovatel nedokončil.')
        content = message.get('content')
        if not isinstance(content, str) or not isinstance(data.get('model'), str):
            raise OpenRouterError('OpenRouter nevrátil textový výstup a identifikaci modelu.')
        result = {'model': data['model'], 'provider': 'openrouter', 'upstream_provider': data.get('provider'),
                  'done': choice.get('finish_reason') == 'stop', 'done_reason': choice.get('finish_reason'),
                  'message': {'content': content}}
        usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
        for source, target in (('prompt_tokens', 'prompt_eval_count'), ('completion_tokens', 'eval_count')):
            value = usage.get(source)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                result[target] = value
        cost = usage.get('cost')
        if isinstance(cost, (int, float)) and not isinstance(cost, bool) and math.isfinite(cost) and cost >= 0:
            result['api_cost_usd'] = cost
        return self._sanitize(result)
