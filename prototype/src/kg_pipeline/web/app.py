"""FastAPI pro lokální dokumenty, experimenty, SSE, revize a znalostní graf."""

import asyncio
import fcntl
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from kg_pipeline.extraction.components import PROMPTS, ROLES, DOCUMENT_STAGES, COLLECTION_STAGES, execute_component
from kg_pipeline.extraction.ollama import generation_schema
from kg_pipeline.extraction.openrouter import OpenRouterError, key_configured, strict_schema
from kg_pipeline.extraction.runner import compose_prompt, mandatory_rules
from kg_pipeline.extraction.prompts import PROMPT_VERSION
from kg_pipeline.extraction.telemetry import now
from kg_pipeline.ontology import RELATION_TYPES, NODE_TYPES, registry_dict
from kg_pipeline.entity_types import ENTITY_TYPES
from kg_pipeline import __version__
from kg_pipeline.schema import SCHEMA_VERSION, REGISTRY_VERSION
from kg_pipeline.web.service import WebService, BusyError, TERMINAL


class DocumentInput(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    text: str = Field(min_length=1, max_length=2 * 1024 * 1024)
    synthetic: bool = False


class ConfigInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    config: dict


class RunInput(BaseModel):
    document_ids: list[str] = Field(default_factory=list, max_length=100)
    config_id: str | None = None
    config: dict | None = None
    import_graph: bool = False
    request_key: str | None = Field(default=None, max_length=120)


class ComponentInput(RunInput):
    stage: str
    data: dict = Field(default_factory=dict)


class IdentityReview(BaseModel):
    link_id: str
    accepted: bool
    reviewer: str = Field(min_length=1, max_length=120)


class RecordReview(BaseModel):
    document_id: str
    kind: Literal['entities', 'events', 'relations']
    local_id: str
    accepted: bool
    reviewer: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=5, max_length=200)


class RetryStage(BaseModel):
    scope: str
    stage: str


class TypeReview(BaseModel):
    run_id: str
    document_id: str
    candidate_id: str
    accepted: bool
    reviewer: str = Field(min_length=1, max_length=120)
    name: str = Field(pattern=r'^[A-Z][A-Z0-9_]{1,60}$')
    definition: str = Field(min_length=10, max_length=3000)
    source_types: list[str] = Field(min_length=1)
    target_types: list[str] = Field(min_length=1)
    synonyms: list[str] = Field(default_factory=list)
    symmetric: bool = False
    inverse: str | None = None
    standard_check: str = Field(min_length=20, max_length=3000)


def to_toml(data: dict) -> str:
    lines = []

    def table(value, path='', array=False):
        if path:
            lines.append(('[[ ' if array else '[') + path + (' ]]' if array else ']'))
        for key, item in value.items():
            if item is not None and not isinstance(item, dict) and not (isinstance(item, list) and item and isinstance(item[0], dict)):
                lines.append(json.dumps(key) + ' = ' + json.dumps(item, ensure_ascii=False))
        for key, item in value.items():
            if isinstance(item, dict) and item:
                lines.append('')
                table(item, (path + '.' if path else '') + json.dumps(key))
            elif isinstance(item, list) and item and isinstance(item[0], dict):
                for child in item:
                    table(child, (path + '.' if path else '') + json.dumps(key), array=True)
    table(data)
    return '\n'.join(lines) + '\n'


def create_app(project: Path | None = None, storage: Path | None = None, runs: Path | None = None,
               backend_factory=None, serve_frontend: bool = True) -> FastAPI:
    project = project or Path(os.environ.get('KG_PROJECT_DIR', Path(__file__).resolve().parents[3]))
    storage = storage or Path(os.environ.get('KG_WEB_DATA', project / 'web-data'))
    runs = runs or Path(os.environ.get('KG_RUNS_DIR', project / 'runs'))
    load_dotenv(project / '.env', override=False)

    @asynccontextmanager
    async def lifespan(app):
        storage.mkdir(parents=True, exist_ok=True)
        with (storage / 'server.lock').open('a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('Web již používá toto úložiště. Spusť jediný Uvicorn worker.') from None
            app.state.service = WebService(project, storage, runs, backend_factory)
            yield
            app.state.service.close()

    app = FastAPI(title='KG Explorer', version='0.1.0', lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', '[::1]', 'testserver'])

    @app.middleware('http')
    async def local_requests(request: Request, call_next):
        origin = request.headers.get('origin')
        if origin and (urlsplit(origin).hostname not in {'localhost', '127.0.0.1', '::1'} or
                       urlsplit(origin).scheme != 'http'):
            return JSONResponse({'detail': 'API přijímá pouze požadavky místní aplikace.'}, status_code=403)
        if request.method in {'POST', 'PUT', 'PATCH'}:
            parts, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 4 * 1024 * 1024:
                    return JSONResponse({'detail': 'Požadavek překračuje limit 4 MiB.'}, status_code=413)
                parts.append(chunk)
            request._body = b''.join(parts)
        return await call_next(request)

    @app.exception_handler(FileNotFoundError)
    async def missing(request, exc):
        return JSONResponse({'detail': 'Požadovaný dokument, běh nebo výstup zatím neexistuje.'}, status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        if isinstance(exc, ValidationError):
            message = '; '.join('.'.join(map(str, e['loc'])) + ': ' + e['msg'] for e in exc.errors(include_input=False)[:5])
        else:
            message = str(exc)
        return JSONResponse({'detail': message}, status_code=409 if isinstance(exc, BusyError) else 422)

    @app.exception_handler(Exception)
    async def internal(request, exc):
        return JSONResponse({'detail': 'Operaci se nepodařilo dokončit. Ověř místní služby a dostupnost úložiště.'}, status_code=503)

    def svc() -> WebService:
        return app.state.service

    @app.get('/api/usage')
    def usage():
        return svc().usage()

    @app.get('/api/providers/openrouter/credits')
    def provider_credits(refresh: bool = False):
        return svc().provider_credits(refresh)

    @app.get('/api/providers/{provider}/models')
    def provider_models(provider: str, refresh: bool = False):
        try:
            return svc().provider_models(provider, refresh)
        except OpenRouterError as exc:
            return JSONResponse({'detail': str(exc)}, status_code=503)

    @app.get('/api/health')
    def health():
        config = svc().config_for({}).model_copy(update={'timeout_seconds': 2})
        result = {'backend': {'status': 'available', 'version': __version__,
                              'schema_version': SCHEMA_VERSION, 'registry_version': REGISTRY_VERSION,
                              'prompt_version': PROMPT_VERSION},
                  'active_run': svc().active}
        try:
            inventory = svc().provider_models('ollama')
            result['ollama'] = {'status': 'available', **inventory}
        except Exception:
            result['ollama'] = {'status': 'unavailable', 'models': [], 'message': 'Nepodařilo se připojit k Ollama. Zkontroluj, zda je služba spuštěná.'}
        result['openrouter'] = {'status': 'configured' if key_configured() else 'not_configured',
                                'key_configured': key_configured()}
        try:
            driver, _ = svc().driver()
            with driver:
                driver.verify_connectivity()
            result['neo4j'] = {'status': 'available'}
        except Exception:
            result['neo4j'] = {'status': 'unavailable', 'message': 'Neo4j není dostupná. Ověř službu a konfiguraci .env.'}
        return result

    @app.get('/api/documents')
    def documents():
        values = svc().store.list('documents')
        jobs = svc().runs_list()
        for doc in values:
            relevant = next((j for j in jobs if doc['id'] in j.get('document_ids', [])), None)
            doc['status'] = relevant['status'] if relevant else 'ready'
            doc['entities'] = doc['events'] = doc['relations'] = 0
            if relevant and (svc().runs / relevant['id'] / 'dataset.json').exists():
                dataset = load_run_dataset(relevant['id'])
                extracted = next((d for d in dataset['documents'] if d['id'] == doc['id']), None)
                if extracted:
                    doc['entities'] = len(extracted['entities'])
                    doc['events'] = len(extracted['events'])
                    doc['relations'] = sum((len(event['participants']) if event.get('type') == 'Event' else sum(event.get(role) is not None for role in ('acquirer', 'former_owner', 'transferred_object'))) + bool(event.get('time')) for event in extracted['events'])
            doc.pop('text')
        return values

    @app.post('/api/documents', status_code=201)
    def add_document(data: DocumentInput):
        return svc().store.document(**data.model_dump())

    @app.post('/api/documents/upload', status_code=201)
    async def upload(files: Annotated[list[UploadFile], File()]):
        prepared = []
        for file in files:
            content = await file.read(2 * 1024 * 1024 + 1)
            await file.close()
            if len(content) > 2 * 1024 * 1024:
                raise HTTPException(413, 'Dokument překračuje limit 2 MiB.')
            try:
                text = content.decode('utf-8-sig')
            except UnicodeError:
                raise ValueError('Dokument musí být kódovaný v UTF-8.') from None
            name = file.filename or 'dokument.txt'
            if Path(name).suffix.lower() not in {'.txt', '.md'} or not text.strip() or '\x00' in text:
                raise ValueError('Nahraj neprázdný TXT nebo Markdown v UTF-8.')
            prepared.append((name, text))
        return [svc().store.document(name, text) for name, text in prepared]

    @app.post('/api/documents/examples')
    def examples():
        existing = svc().store.list('documents')
        result = []
        for path in sorted((project / 'examples/documents').glob('*.txt')):
            text = path.read_bytes().decode('utf-8')
            prior = next((d for d in existing if d['synthetic'] and d['text'] == text), None)
            result.append(prior or svc().store.document(path.name, text, True))
        return result

    @app.get('/api/documents/{key}')
    def document(key: str):
        return svc().store.get('documents', key)

    @app.delete('/api/documents/{key}')
    def delete_document(key: str, confirmed: bool = False):
        if not confirmed:
            raise ValueError('Odstranění dokumentu vyžaduje potvrzení.')
        with svc().lock:
            if svc().active and key in svc().store.get('jobs', svc().active)['document_ids']:
                raise BusyError('Dokument se právě zpracovává.')
            svc().store.get('documents', key)
            svc().store.path('documents', key).unlink()
        return {'deleted': True, 'message': 'Dokument byl odstraněn z knihovny. Experimentální snapshoty a grafy zůstaly zachovány.'}

    @app.get('/api/config/default')
    def default_config():
        return svc().default_config()

    @app.get('/api/models')
    def models():
        return svc().backend_factory(svc().config_for({})).inventory()

    @app.get('/api/configs')
    def configs():
        return svc().store.list('configs')

    @app.post('/api/configs', status_code=201)
    def save_config(data: ConfigInput):
        return svc().save_config(data.name, data.config)

    @app.get('/api/configs/{key}/toml')
    def export_config(key: str):
        return StreamingResponse(iter([to_toml(svc().store.get('configs', key)['config'])]), media_type='application/toml',
                                 headers={'Content-Disposition': 'attachment; filename="pipeline.toml"'})

    @app.get('/api/prompts')
    def prompts():
        return svc().store.list('prompts')

    @app.get('/api/components')
    def components():
        return {'document_stages': DOCUMENT_STAGES, 'collection_stages': COLLECTION_STAGES, 'model_roles': ROLES,
                'registry': registry_dict()}

    @app.post('/api/components/preview')
    def preview(data: ComponentInput):
        config = svc().config_for(data.model_dump())
        value = data.data.copy()
        if data.document_ids:
            doc = svc().store.get('documents', data.document_ids[0])
            value.update(text=doc['text'], source={'id': doc['id'], 'source_file': doc['id'] + '.txt', 'synthetic': doc['synthetic']})

        class Captured(Exception):
            pass

        class PreviewRunner:
            def __init__(self):
                self.config = config
                self.payload = None

            def call(self, stage, scope, prompt, context, response_model, check=None, response_schema=None):
                schema = generation_schema(response_schema or response_model.model_json_schema())
                settings = getattr(config.models, stage)
                if settings.provider == 'openrouter':
                    schema = strict_schema(schema)
                self.payload = {'provider': settings.provider, 'model': settings.model, 'system': compose_prompt(prompt, settings),
                                'mandatory_system': mandatory_rules(prompt),
                                'task_instructions': settings.prompt_text, 'additional_instructions': settings.additional_instructions,
                                'schema': schema, 'user_data': context, 'options': settings.inference_options()}
                raise Captured()
        runner = PreviewRunner()
        try:
            execute_component(data.stage, value, runner)
        except Captured:
            return runner.payload
        raise ValueError('Tato komponenta nepoužívá LLM prompt.')

    @app.get('/api/runs')
    def runs_list():
        return svc().runs_list()

    @app.post('/api/runs', status_code=202)
    def start_run(data: RunInput):
        return svc().submit(data.model_dump())

    @app.post('/api/components/run', status_code=202)
    def start_component(data: ComponentInput):
        return svc().submit(data.model_dump(), 'component')

    @app.get('/api/runs/{key}')
    def run_detail(key: str):
        return svc().run_detail(key)

    @app.post('/api/runs/{key}/retry', status_code=202)
    def retry(key: str):
        return svc().retry(key)

    @app.post('/api/runs/{key}/cancel', status_code=202)
    def cancel(key: str):
        return svc().cancel(key)

    @app.post('/api/runs/{key}/retry-stage', status_code=202)
    def retry_stage(key: str, data: RetryStage):
        return svc().retry_stage(key, data.scope, data.stage)

    @app.get('/api/runs/{key}/events')
    async def events(key: str, request: Request):
        svc().run_detail(key)

        async def stream():
            previous = None
            while not await request.is_disconnected():
                value = svc().run_detail(key)
                encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
                if encoded != previous:
                    yield 'event: snapshot\ndata: ' + encoded + '\n\n'
                    previous = encoded
                else:
                    yield ': keepalive\n\n'
                if value['status'] in TERMINAL:
                    break
                await asyncio.sleep(0.75)
        return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    @app.get('/api/runs/{key}/artifacts')
    def artifacts(key: str):
        root = svc().root(key)
        return [str(path.relative_to(root)) for path in sorted(root.rglob('*.json')) if not path.name.endswith('.tmp')][:2000]

    @app.get('/api/runs/{key}/artifact/{filename:path}')
    def artifact(key: str, filename: str):
        root = svc().root(key)
        path = (root / filename).resolve()
        if not path.is_relative_to(root) or path.suffix not in {'.json', '.txt', '.jsonl'} or not path.is_file():
            raise FileNotFoundError()
        return FileResponse(path, filename=path.name)

    def load_run_dataset(key, revision=None):
        root = svc().root(key)
        if revision:
            svc().store.path('reviews', revision)
            root = root / 'revisions' / revision
        return json.loads((root / 'dataset.json').read_text())

    @app.get('/api/runs/{key}/dataset')
    def dataset(key: str, revision: str | None = None):
        return load_run_dataset(key, revision)

    @app.get('/api/runs/{key}/revisions')
    def revisions(key: str):
        return [json.loads(path.read_text()) for path in sorted((svc().root(key) / 'revisions').glob('*/review.json'))]

    @app.post('/api/runs/{key}/identity-review')
    def review_identity(key: str, data: IdentityReview):
        return svc().review_identity(key, data.link_id, data.accepted, data.reviewer)

    @app.post('/api/runs/{key}/record-review')
    def review_record(key: str, data: RecordReview):
        return svc().review_record(key, **data.model_dump())

    @app.post('/api/runs/{key}/import', status_code=202)
    def import_snapshot(key: str, revision: str | None = None):
        from kg_pipeline.ingestion import load_dataset
        root = svc().root(key)
        if revision:
            svc().store.path('reviews', revision)
            root = root / 'revisions' / revision
        loaded = load_dataset(root / 'dataset.json')
        return svc().submit({'stage': 'import', 'data': {'dataset': loaded.dataset.model_dump(), 'texts': loaded.texts},
                             'request_key': uuid4().hex}, 'component')

    @app.get('/api/ontology')
    def ontology():
        return {'standard': registry_dict(), 'custom': svc().store.list('ontology')}

    @app.post('/api/ontology/review', status_code=201)
    def review_type(data: TypeReview):
        dataset = load_run_dataset(data.run_id)
        doc = next((d for d in dataset['documents'] if d['id'] == data.document_id), None)
        candidate = next((c for c in doc['candidates'] if c['local_id'] == data.candidate_id), None) if doc else None
        if not candidate:
            raise FileNotFoundError()
        if candidate['kind'] != 'type_proposal':
            raise ValueError('Tvrzení není návrhem nového typu.')
        types = set(ENTITY_TYPES)
        if not set(data.source_types + data.target_types) <= types:
            raise ValueError('Doména a obor hodnot musí používat schválené typy uzlů.')
        for definition in RELATION_TYPES.values():
            if data.name.casefold() in {definition.name.casefold(), *(x.casefold() for x in definition.synonyms)}:
                raise ValueError('Takový typ již existuje ve schváleném registru.')
        entries = svc().store.list('ontology')
        if any(data.name.casefold() in {entry['name'].casefold(), *(s.casefold() for s in entry['synonyms'])} for entry in entries if entry['status'] == 'approved'):
            raise ValueError('Takový vlastní typ již existuje; použij jeho definici.')
        value = {**data.model_dump(), 'id': 'type-' + uuid4().hex[:16], 'uri': 'urn:dp:' + data.name,
                 'status': 'approved' if data.accepted else 'rejected', 'origin': 'custom',
                 'crm_version': registry_dict()['crm_version'], 'crm_identifier': None, 'created_at': now(),
                 'approved_on': now() if data.accepted else None, 'direction': 'source_to_target',
                 'schema_version': 'custom-1', 'registry_version': 'custom-' + uuid4().hex[:12],
                 'compatibility': 'Definice typu; nevytváří tvrzení ani hrany bez typovaných koncových bodů.',
                 'source_evidence': [q for q in doc['evidence'] if q['local_id'] in candidate['evidence_ids']],
                 'custom_reason': candidate['description']}
        return svc().store.put('ontology', value['id'], value)

    @app.get('/api/graph')
    def graph(run_id: str = 'reference', document_ids: Annotated[list[str] | None, Query()] = None,
              limit: int = Query(default=300, ge=1, le=1000), source: Literal['snapshot', 'neo4j'] = 'snapshot', revision: str | None = None):
        return svc().graph(run_id, document_ids, limit, source, revision)

    @app.get('/api/runs/{key}/source/{document_id}')
    def source_document(key: str, document_id: str):
        if key == 'reference':
            from kg_pipeline.ingestion import load_dataset
            loaded = load_dataset(project / 'examples/reference.json')
        else:
            from kg_pipeline.ingestion import load_dataset
            loaded = load_dataset(svc().root(key) / 'dataset.json')
        doc = next((d for d in loaded.dataset.documents if d.id == document_id), None)
        if doc is None:
            raise FileNotFoundError()
        try:
            name = svc().store.get('jobs', key).get('document_names', {}).get(doc.id, doc.id)
        except FileNotFoundError:
            name = doc.id
        return {'id': doc.id, 'name': name, 'text': loaded.texts[doc.id], 'synthetic': doc.synthetic,
                'evidence': [{**quote.model_dump(), 'start': loaded.offsets[doc.id, quote.local_id][0],
                              'end': loaded.offsets[doc.id, quote.local_id][1]} for quote in doc.evidence]}

    dist = project / 'web/dist'
    if serve_frontend and (dist / 'index.html').is_file():
        app.mount('/assets', StaticFiles(directory=dist / 'assets', check_dir=False), name='assets')

        @app.get('/')
        def index():
            return FileResponse(dist / 'index.html')
    return app
