"""Řízené lokální úlohy; jeden experiment současně, uvnitř omezený souběh."""

import hashlib
import json
import os
import threading
import platform
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from kg_pipeline import __version__
from kg_pipeline.extraction.components import (COLLECTION_STAGES, DOCUMENT_STAGES, PROMPTS, ROLES, execute_component)
from kg_pipeline.extraction.config import PipelineConfig, load_config
from kg_pipeline.extraction.cancellation import CancellationToken, PipelineCancelled
from kg_pipeline.extraction.ollama import OllamaClient
from kg_pipeline.extraction.providers import ProviderRouter
from kg_pipeline.extraction.openrouter import OpenRouterClient, OpenRouterError, key_configured
from kg_pipeline.extraction.pipeline import run_pipeline
from kg_pipeline.extraction.runner import StageRunner, compose_prompt, write_json
from kg_pipeline.extraction import prompts
from kg_pipeline.extraction.telemetry import TaskEvents, atomic_json, now, usage_summary
from kg_pipeline.graph import build_plan, import_plan
from kg_pipeline.ingestion import load_dataset, validate_dataset
from kg_pipeline.ontology import registry_dict, RELATION_TYPES
from kg_pipeline.schema import ApprovedRelation, Dataset, REGISTRY_VERSION, SCHEMA_VERSION
from kg_pipeline.web.storage import Store
from kg_pipeline.web.projection import project_graph
from kg_pipeline.web.usage import summarize_usage

TERMINAL = {'complete', 'partial', 'failed', 'interrupted', 'cancelled'}


class BusyError(ValueError):
    pass


class WebService:
    def __init__(self, project: Path, storage: Path, runs: Path, backend_factory=None):
        self.project = project.resolve()
        self.runs = runs.resolve()
        self.runs.mkdir(parents=True, exist_ok=True)
        self.store = Store(storage)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='kg-web')
        self.lock = threading.RLock()
        self.active: str | None = None
        self.backend_factory = backend_factory or ProviderRouter
        self._catalog_cache = None
        self._credits_cache = None
        self._credits_lock = threading.Lock()
        self.futures = []
        self.cancellations: dict[str, CancellationToken] = {}
        for job in self.store.list('jobs'):
            if job['status'] not in TERMINAL:
                job.update(status='interrupted', completed_at=now(), error='Backend byl restartován. Spusť nové zpracování nebo zopakuj krok z uloženého vstupu.')
                self.store.put('jobs', job['id'], job)
                root = self.runs / job['id']
                if (root / 'run.json').exists():
                    audit = json.loads((root / 'run.json').read_text())
                    audit.update(status='interrupted', error={'message': job['error']})
                    atomic_json(root / 'run.json', audit)
                for path in (root / 'tasks').glob('*/*.json'):
                    task = json.loads(path.read_text())
                    if task['status'] in {'running', 'queued'}:
                        task.update(status='interrupted', error=job['error'], completed_at=now())
                        atomic_json(path, task)

    def close(self):
        for cancellation in list(self.cancellations.values()):
            cancellation.cancel()
        self.executor.shutdown(wait=True)

    def provider_models(self, provider: str, refresh: bool = False) -> dict:
        config = load_config(self.project / 'pipeline.toml').model_copy(update={'timeout_seconds': 2 if provider == 'ollama' else 15})
        if provider == 'ollama':
            backend = OllamaClient(config) if self.backend_factory is ProviderRouter else self.backend_factory(config)
            return {'provider': 'ollama', **backend.inventory()}
        if provider != 'openrouter':
            raise ValueError('Neznámý poskytovatel modelů.')
        with self.lock:
            cached = self._catalog_cache
        if not refresh and cached and time.monotonic() - cached[0] < 300:
            return {**cached[1], 'key_configured': key_configured()}
        value = {'provider': 'openrouter', 'models': OpenRouterClient(config).models(),
                 'fetched_at': now(), 'key_configured': key_configured()}
        with self.lock:
            self._catalog_cache = (time.monotonic(), value)
        return value

    def default_config(self) -> dict:
        config = load_config(self.project / 'pipeline.toml').model_dump()
        config['continue_on_document_error'] = True
        from kg_pipeline.extraction.prompts import COMMON
        for role in ROLES:
            config['models'][role]['prompt_text'] = PROMPTS[role].removeprefix(COMMON)
        return config

    def usage(self) -> dict:
        return summarize_usage(self.runs, self.active)

    def provider_credits(self, refresh: bool = False) -> dict:
        if not key_configured():
            return {'status': 'not_configured', 'message': 'OpenRouter API klíč není nastaven.', 'fetched_at': None}
        fingerprint = hashlib.sha256(os.environ['OPENROUTER_API_KEY'].strip().encode()).hexdigest()
        with self._credits_lock:
            cached = self._credits_cache
            if not refresh and cached and cached[1] == fingerprint and time.monotonic() - cached[0] < 60:
                return cached[2]
            config = load_config(self.project / 'pipeline.toml').model_copy(update={'timeout_seconds': 3})
            try:
                value = {'status': 'available', **OpenRouterClient(config).credits(), 'fetched_at': now()}
            except OpenRouterError:
                value = {'status': 'unavailable', 'message': 'Kredit se nepodařilo načíst. Ověř připojení a API klíč.',
                         'fetched_at': now()}
            self._credits_cache = (time.monotonic(), fingerprint, value)
            return value

    def snapshot_config(self, value: dict) -> PipelineConfig:
        config = PipelineConfig.model_validate(value)
        for role in ROLES:
            settings = getattr(config.models, role)
            if settings.prompt_text is None:
                from kg_pipeline.extraction.prompts import COMMON
                settings.prompt_text = PROMPTS[role].removeprefix(COMMON)
            encoded = json.dumps({'system': compose_prompt(PROMPTS[role], settings),
                                  'mandatory_prompt_version': prompts.PROMPT_VERSION,
                                  'entity_types': settings.entity_types}, sort_keys=True, ensure_ascii=False)
            version = hashlib.sha256(encoded.encode()).hexdigest()[:16]
            settings.prompt_id = role + '-' + version
            settings.prompt_version = version
            settings.prompt_created_at = settings.prompt_created_at or now()
            if not settings.entity_types:
                raise ValueError('Vyber alespoň jeden typ entity.')
        return config

    def save_config(self, name: str, value: dict) -> dict:
        config = self.snapshot_config(value)
        key = 'cfg-' + uuid4().hex[:16]
        saved = {'id': key, 'name': name, 'created_at': now(), 'config': config.model_dump()}
        for role in ROLES:
            prompt = getattr(config.models, role).model_dump()
            prompt['component'] = role
            prompt['created_at'] = prompt['prompt_created_at']
            # Stejné ID značí stejný text; revize se nikdy nepřepisuje.
            path = self.store.path('prompts', prompt['prompt_id'])
            if not path.exists():
                self.store.put('prompts', prompt['prompt_id'], prompt)
        return self.store.put('configs', key, saved)

    def config_for(self, request: dict) -> PipelineConfig:
        value = (self.store.get('configs', request['config_id'])['config'] if request.get('config_id')
                 else request.get('config') or self.default_config())
        value = json.loads(json.dumps(value))
        existing = {entry['name'] for entry in value.get('custom_registry', [])}
        for entry in self.store.list('ontology'):
            if entry['status'] == 'approved' and entry['name'] not in existing:
                value.setdefault('custom_registry', []).append({key: val for key, val in entry.items() if key in ApprovedRelation.model_fields})
                existing.add(entry['name'])
        return self.snapshot_config(value)

    def runs_list(self) -> list[dict]:
        jobs = {job['id']: job for job in self.store.list('jobs')}
        for path in self.runs.glob('*/run.json'):
            audit = json.loads(path.read_text(encoding='utf-8'))
            key = path.parent.name
            if key not in jobs:
                jobs[key] = {'id': key, 'kind': 'legacy', 'status': audit.get('status'),
                             'created_at': audit.get('created_at'), 'summary': audit.get('summary', {}),
                             'wall_seconds': audit.get('wall_seconds'), 'error': audit.get('error')}
        return sorted(jobs.values(), key=lambda j: j.get('created_at') or '', reverse=True)[:500]

    def root(self, key: str) -> Path:
        self.store.path('jobs', key)  # Validace ID, nikdy cesta od klienta.
        root = self.runs / key
        if not root.is_dir():
            raise FileNotFoundError('Běh neexistuje.')
        return root

    def run_detail(self, key: str) -> dict:
        try:
            job = self.store.get('jobs', key)
        except FileNotFoundError:
            job = next((item for item in self.runs_list() if item['id'] == key), None)
            if job is None:
                raise FileNotFoundError('Běh neexistuje.')
        root = self.runs / key
        for filename, field in [('run.json', 'audit'), ('config.json', 'config'), ('input.json', 'input')]:
            path = root / filename
            if path.exists():
                job[field] = json.loads(path.read_text(encoding='utf-8'))
        job['tasks'] = [json.loads(path.read_text(encoding='utf-8')) for path in (root / 'tasks').glob('*/*.json')]
        if 'audit' in job:
            job['summary'] = job['audit'].get('summary', job.get('summary', {}))
        return job

    def submit(self, request: dict, kind: str = 'pipeline', document_overrides=None) -> dict:
        with self.lock:
            token = request.get('request_key')
            if token:
                prior = next((j for j in self.store.list('jobs') if j.get('request_key') == token), None)
                if prior:
                    return prior
            if self.active:
                raise BusyError('Již probíhá experiment. Otevři jeho monitor a počkej na dokončení.')
            config = self.config_for(request)
            documents = document_overrides if document_overrides is not None else [self.store.get('documents', key) for key in dict.fromkeys(request.get('document_ids', []))]
            if kind == 'pipeline' and not documents:
                raise ValueError('Vyber alespoň jeden dokument.')
            if len(documents) > 100:
                raise ValueError('Jeden běh může obsahovat nejvýše 100 dokumentů.')
            if kind == 'component' and request['stage'] not in {*DOCUMENT_STAGES, *COLLECTION_STAGES}:
                raise ValueError('Neznámá komponenta.')
            key = 'web-' + uuid4().hex[:20]
            job = {'id': key, 'kind': kind, 'status': 'queued', 'created_at': now(), 'request_key': token,
                   'document_ids': [d['id'] for d in documents], 'document_names': {d['id']: d['name'] for d in documents},
                   'config': config.model_dump(), 'request': request, 'schema_version': SCHEMA_VERSION,
                   'registry_version': REGISTRY_VERSION, 'stage': request.get('stage')}
            self.store.put('jobs', key, job)
            self.active = key
            self.cancellations[key] = CancellationToken()
            self.futures.append(self.executor.submit(self._work, job, documents, config))
            return job

    def cancel(self, key: str) -> dict:
        with self.lock:
            job = self.store.get('jobs', key)
            if job['status'] in TERMINAL:
                return job
            cancellation = self.cancellations.get(key)
            if key != self.active or cancellation is None:
                raise BusyError('Tento běh není řízen aktivním backendem.')
            job.update(status='cancelling', cancel_requested_at=job.get('cancel_requested_at') or now())
            self.store.put('jobs', key, job)
            cancellation.cancel()
            return job

    def retry(self, key: str) -> dict:
        old = self.store.get('jobs', key)
        if old['status'] not in TERMINAL:
            raise BusyError('Běh ještě není ukončen.')
        request = {**old['request'], 'request_key': uuid4().hex, 'config': old['config'], 'config_id': None}
        root = self.root(key)
        if old['kind'] == 'component':
            request.update(document_ids=[], data=json.loads((root / 'input.json').read_text()))
            return self.submit(request, 'component')
        manifest = json.loads((root / 'input.json').read_text())
        documents = []
        for source in manifest['documents']:
            snapshot = root / 'documents' / (source['id'] + '.txt')
            documents.append({'id': source['id'], 'name': old['document_names'].get(source['id'], source['id'] + '.txt'),
                              'synthetic': source['synthetic'], 'text': snapshot.read_bytes().decode('utf-8')})
        return self.submit(request, 'pipeline', documents)

    def retry_stage(self, key: str, scope: str, stage: str) -> dict:
        job = self.run_detail(key)
        if job['status'] not in TERMINAL:
            raise BusyError('Nejprve vyčkej na ukončení aktivního běhu.')
        root = self.root(key)
        self.store.path('jobs', scope)
        if job.get('kind') == 'component':
            return self.retry(key)
        if scope == 'collection':
            loaded = load_dataset(root / 'dataset.json')
            data = {'dataset': loaded.dataset.model_dump(), 'texts': loaded.texts}
        elif stage in {'entities', 'ingestion'}:
            source = next(doc for doc in job['input']['documents'] if doc['id'] == scope)
            data = {'source': {**source, 'source_file': 'documents/' + scope + '.txt'},
                    'text': (root / 'documents' / (scope + '.txt')).read_bytes().decode('utf-8')}
        else:
            previous = {'events': 'entities', 'review': 'events', 'validation': 'review'}
            if stage not in previous:
                raise ValueError('Neznámá dokumentová komponenta.')
            data = json.loads((root / 'documents' / (scope + '.' + previous[stage] + '.json')).read_text())
        return self.submit({'stage': stage, 'data': data, 'config': job['config'], 'request_key': uuid4().hex}, 'component')

    def _work(self, job: dict, documents: list[dict], config: PipelineConfig):
        started = time.monotonic()
        runner = None
        key = job['id']
        cancellation = self.cancellations[key]
        root = self.runs / key
        with self.lock:
            previous = self.store.get('jobs', key)
            if previous.get('cancel_requested_at'):
                job['cancel_requested_at'] = previous['cancel_requested_at']
            job.update(status='cancelling' if cancellation.cancelled else 'running', started_at=now())
            self.store.put('jobs', key, job)
        try:
            if job['kind'] == 'pipeline':
                inputs = self.store.root / 'inputs' / key
                inputs.mkdir(parents=True)
                manifest = {'dataset_id': 'web-collection', 'dataset_version': '1.0.0', 'documents': []}
                for doc in documents:
                    (inputs / (doc['id'] + '.txt')).write_bytes(doc['text'].encode('utf-8'))
                    manifest['documents'].append({'id': doc['id'], 'source_file': doc['id'] + '.txt', 'synthetic': doc['synthetic']})
                write_json(inputs / 'input.json', manifest)
                summary = run_pipeline(inputs / 'input.json', self.project / 'pipeline.toml', root,
                                       self.backend_factory(config), config_override=config, run_id_override=key,
                                       cancellation=cancellation)
                cancellation.check()
                if job['request'].get('import_graph'):
                    events = TaskEvents(root)
                    with events.task('collection', 'import', {'dataset': 'dataset.json'}) as task:
                        task['output'] = self.import_dataset(root / 'dataset.json')
                        write_json(root / 'import.json', task['output'])
                else:
                    TaskEvents(root).emit('collection', 'import', 'skipped', reason='Import nebyl zvolen.')
                job.update(status='partial' if summary.get('failed_documents') or summary.get('warnings') else 'complete', summary=summary)
            else:
                root.mkdir(mode=0o700)
                write_json(root / 'config.json', config.model_dump())
                write_json(root / 'registry.json', registry_dict())
                data = job['request'].get('data') or {}
                if documents:
                    doc = documents[0]
                    data = {**data, 'source': {'id': doc['id'], 'source_file': doc['id'] + '.txt', 'synthetic': doc['synthetic']},
                            'text': doc['text']}
                stage = job['stage']
                write_json(root / 'input.json', data)
                single = config.model_copy(deep=True)
                if stage in ROLES:
                    for role in ROLES:
                        setattr(single.models, role, getattr(config.models, stage))
                runner = StageRunner(self.backend_factory(single), config, root, cancellation=cancellation)
                cancellation.check()
                if stage in ROLES:
                    from kg_pipeline.extraction.pipeline import check_inventory
                    inventory = runner.backend.inventory()
                    # Ověří pouze právě testovanou roli, ostatní modely nemusí být stažené.
                    check_inventory(inventory, single)
                    write_json(root / ('ollama.json' if getattr(config.models, stage).provider == 'ollama' else 'providers.json'), inventory)
                    cancellation.check()
                    output = execute_component(stage, data, runner)
                else:
                    cancellation.check()
                    with runner.events.task('collection', stage, data) as task:
                        if stage == 'import':
                            loaded = validate_dataset(Dataset.model_validate(data['dataset']), data['texts'])
                            output = {'result': self.import_loaded(loaded)}
                        else:
                            output = execute_component(stage, data, runner)
                        task['output'] = output
                if runner.recoveries:
                    output['record_recoveries'] = runner.recoveries
                    job['summary'] = {'record_recoveries': runner.recoveries,
                        'discarded_records': sum(r['discarded_records'] for r in runner.recoveries)}
                write_json(root / 'output.json', output)
                cancellation.check()
                job.update(status='partial' if runner.recoveries else 'complete')
                write_json(root / 'run.json', {'run_id': key, 'status': job['status'], 'created_at': job['created_at'],
                    'pipeline_version': __version__, 'python': platform.python_version(), 'calls': runner.calls,
                    'schema_version': SCHEMA_VERSION, 'registry_version': REGISTRY_VERSION})
        except PipelineCancelled as exc:
            job.update(status='cancelled', cancellation_reason=str(exc))
            if runner:
                runner.events.cancel_pending()
            elif root.is_dir() and not (root / 'tasks/collection/import.json').exists():
                TaskEvents(root).emit('collection', 'import', 'cancelled', reason=str(exc), completed_at=now())
        except Exception as exc:
            # Driver může ve zprávě obsahovat detaily připojení.
            from neo4j.exceptions import DriverError, Neo4jError
            error = ('Neo4j není dostupná. Ověř službu a přihlašovací údaje v .env.'
                     if isinstance(exc, (DriverError, Neo4jError)) else str(exc))
            job.update(status='failed', error=error)
        finally:
            with self.lock:
                persisted = self.store.get('jobs', key)
                if persisted.get('cancel_requested_at'):
                    job['cancel_requested_at'] = persisted['cancel_requested_at']
                if cancellation.cancelled:
                    job.update(status='cancelled', cancellation_reason='Běh byl zastaven uživatelem.')
                if job['kind'] == 'component' and root.is_dir():
                    calls = runner.calls if runner else []
                    if runner and not runner.events.tasks:
                        runner.events.emit('collection', job['stage'], 'cancelled' if cancellation.cancelled else 'failed',
                                           reason=job.get('cancellation_reason'), error=job.get('error'))
                    atomic_json(root / 'run.json', {'run_id': key, 'status': job['status'], 'created_at': job['created_at'],
                        'pipeline_version': __version__, 'python': platform.python_version(), 'calls': calls,
                        'summary': job.get('summary', {}),
                        'wall_seconds': round(time.monotonic() - started, 3), 'schema_version': job['schema_version'],
                        'registry_version': REGISTRY_VERSION, **usage_summary(calls),
                        'providers': {role: s.provider for role, s in config.models}, 'error': job.get('error'),
                        'cancellation_reason': job.get('cancellation_reason'),
                        'cancel_requested_at': job.get('cancel_requested_at')})
                elif job['status'] == 'cancelled' and (root / 'run.json').exists():
                    audit = json.loads((root / 'run.json').read_text())
                    audit.update(status='cancelled', cancellation_reason=job['cancellation_reason'],
                                 cancel_requested_at=job.get('cancel_requested_at'))
                    if audit.get('summary'):
                        job['summary'] = audit['summary']
                    atomic_json(root / 'run.json', audit)
                job['completed_at'] = now()
                # Nový běh až po uvolnění všech workerů a dokončení auditu.
                self.store.put('jobs', key, job)
                self.cancellations.pop(key, None)
                self.active = None

    @staticmethod
    def driver():
        from kg_pipeline.cli import connection_settings
        from neo4j import GraphDatabase
        uri, user, password, database = connection_settings()
        return GraphDatabase.driver(uri, auth=(user, password), connection_timeout=3, max_transaction_retry_time=3), database

    def import_loaded(self, loaded):
        driver, database = self.driver()
        with driver:
            return import_plan(driver, database, build_plan(loaded))

    def import_dataset(self, path):
        return self.import_loaded(load_dataset(path))

    def graph(self, key: str, documents=None, limit=300, source='snapshot', revision=None):
        if key == 'reference':
            loaded = load_dataset(self.project / 'examples/reference.json')
            dataset = loaded.dataset
            plan = build_plan(loaded).as_dict()
        else:
            root = self.root(key)
            filename = root / 'graph-plan.json'
            if revision:
                self.store.path('reviews', revision)
                filename = root / 'revisions' / revision / 'graph-plan.json'
            plan = json.loads(filename.read_text())
            dataset = Dataset.model_validate_json((filename.parent / 'dataset.json').read_text())
        if source == 'neo4j':
            driver, database = self.driver()
            with driver, driver.session(database=database) as session:
                records = session.run('MATCH (n:KGNode {import_id: $import_id}) RETURN properties(n) AS props, labels(n) AS labels LIMIT $limit',
                                      import_id=plan['import_id'], limit=10001).data()
                if len(records) > 10000:
                    raise ValueError('Import obsahuje více než 10 000 uzlů. Pro omezenou projekci použij snapshot experimentu.')
                from kg_pipeline.entity_types import entity_ancestors
                from kg_pipeline.ontology import NODE_TYPES
                names_by_uri = {entry.uri: entry.name for entry in NODE_TYPES.values()}
                nodes = [{'id': r['props']['id'], 'label': names_by_uri.get(r['props'].get('type_uri')) or
                          max((x for x in r['labels'] if x != 'KGNode'), key=lambda x: len(entity_ancestors(x))),
                          'properties': r['props']} for r in records]
                ids = [n['id'] for n in nodes]
                relationships = session.run('MATCH (s:KGNode)-[r]->(t:KGNode) WHERE s.id IN $ids AND t.id IN $ids '
                                            'RETURN s.id AS source, t.id AS target, type(r) AS type, properties(r) AS properties', ids=ids).data()
                plan = {**plan, 'nodes': nodes, 'edges': relationships}
        result = project_graph(plan, documents, limit)
        selected_documents = [doc for doc in dataset.documents if not documents or doc.id in documents]
        selected_ids = {doc.id for doc in selected_documents}
        events = [event for doc in selected_documents for event in doc.events]
        result['review_summary'] = {
            'events_total': len(events),
            'events_accepted': sum(event.status == 'accepted' for event in events),
            'events_requiring_review': sum(event.status == 'requires_review' for event in events),
            'events_rejected': sum(event.status == 'rejected' for event in events),
            'pending_identity_links': sum(link.status == 'requires_review' and bool(
                {link.left.document_id, link.right.document_id} & selected_ids) for link in dataset.identity_links),
            'other_candidates': sum(candidate.status != 'rejected' for doc in selected_documents for candidate in doc.candidates),
        }
        try:
            names = self.store.get('jobs', key).get('document_names', {})
        except FileNotFoundError:
            names = {}
        for item in [*result['nodes'], *result['edges']]:
            if item.get('type') == 'Document':
                item['label'] = names.get(item['properties'].get('local_id'), item['label'])
            for quote in item.get('evidence', []):
                quote['document_name'] = names.get(quote['document_id'], quote['document_id'])
        return result

    def review_identity(self, key: str, link_id: str, accepted: bool, reviewer: str) -> dict:
        with self.lock:
            if self.active:
                raise BusyError('Revizi ulož až po dokončení aktivního experimentu.')
            root = self.root(key)
            revisions = sorted((root / 'revisions').glob('*/dataset.json'), key=lambda p: p.parent.name)
            loaded = load_dataset(root / 'dataset.json')
            dataset = Dataset.model_validate_json((revisions[-1] if revisions else root / 'dataset.json').read_text())
            data = dataset.model_dump()
            link = next((x for x in data['identity_links'] if x['local_id'] == link_id), None)
            if not link:
                raise FileNotFoundError('Návrh identity neexistuje.')
            link.update(status='accepted' if accepted else 'rejected', reviewed_by=reviewer)
            return self._save_revision(key, loaded, data, {'link_id': link_id, 'accepted': accepted, 'reviewed_by': reviewer})

    def _save_revision(self, key, loaded, data, decision):
        root = self.root(key)
        revision = now().replace(':', '').replace('+', '').replace('.', '') + '-' + uuid4().hex[:8]
        data['dataset_version'] = loaded.dataset.dataset_version + '-review-' + uuid4().hex[:8]
        dataset = Dataset.model_validate(data)
        verified = validate_dataset(dataset, loaded.texts)
        target = root / 'revisions' / revision
        for doc in dataset.documents:
            destination = target / doc.source_file
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(loaded.texts[doc.id].encode('utf-8'))
        write_json(target / 'dataset.json', dataset.model_dump())
        write_json(target / 'graph-plan.json', build_plan(verified).as_dict())
        result = {'id': revision, 'run_id': key, **decision, 'created_at': now(), 'imported': False}
        write_json(target / 'review.json', result)
        return result

    def review_record(self, key, document_id, kind, local_id, accepted, reviewer, reason):
        from kg_pipeline.extraction.models import DocumentReview
        from kg_pipeline.extraction.pipeline import apply_review
        with self.lock:
            if self.active:
                raise BusyError('Revizi ulož až po dokončení aktivního experimentu.')
            root = self.root(key)
            revisions = sorted((root / 'revisions').glob('*/dataset.json'), key=lambda p: p.parent.name)
            loaded = load_dataset(root / 'dataset.json')
            dataset = Dataset.model_validate_json((revisions[-1] if revisions else root / 'dataset.json').read_text())
            data = dataset.model_dump()
            doc = next((d for d in dataset.documents if d.id == document_id), None)
            if doc is None or not any(r.local_id == local_id for r in getattr(doc, kind)):
                raise FileNotFoundError('Záznam neexistuje.')
            record = next(r for r in getattr(doc, kind) if r.local_id == local_id)
            if accepted and kind == 'entities' and record.type == 'Other':
                raise ValueError('Other zůstává kandidátem. Nejprve je potřeba schválit a implementovat navržený typ v registru.')
            decisions = {}
            for field in ('entities', 'events', 'relations'):
                decisions[field] = []
                for record in getattr(doc, field):
                    selected = field == kind and record.local_id == local_id
                    decision = ('supported' if accepted else 'rejected') if selected else (
                        'supported' if record.status == 'accepted' else 'rejected' if record.status == 'rejected' else 'requires_review')
                    item = {'local_id': record.local_id, 'decision': decision, 'reason': reason[:200] if selected else 'Zachováno předchozí rozhodnutí.'}
                    if field == 'events':
                        item.update(roles_supported=True, time_supported=True, modality_preserved=True)
                    elif field == 'relations':
                        item.update(relation_supported=True, time_supported=True, modality_preserved=True)
                    decisions[field].append(item)
            reviewed, applied = apply_review(doc, DocumentReview.model_validate(decisions), 'model_review', human_review=True,
                                             custom_registry=dataset.custom_registry)
            record = next(r for r in getattr(reviewed, kind) if r.local_id == local_id)
            if accepted and record.status != 'accepted':
                raise ValueError('Záznam nelze přijmout: ověř účastníky, modalitu, dataci a přibližnost. Povinné kontroly platí i při lidské revizi.')
            data['documents'] = [reviewed.model_dump() if d['id'] == document_id else d for d in data['documents']]
            accepted_refs = {(d['id'], e['local_id']) for d in data['documents'] for e in d['entities'] if e['status'] == 'accepted'}
            for link in data['identity_links']:
                if link['status'] == 'accepted' and any((link[side]['document_id'], link[side]['entity_id']) not in accepted_refs for side in ('left', 'right')):
                    link['status'] = 'requires_review'
            return self._save_revision(key, loaded, data, {'document_id': document_id, 'kind': kind, 'local_id': local_id,
                'accepted': accepted, 'reviewed_by': reviewer, 'reason': reason, 'applied': applied})
