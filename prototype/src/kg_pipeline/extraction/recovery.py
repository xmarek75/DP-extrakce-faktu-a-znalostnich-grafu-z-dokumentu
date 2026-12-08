"""Oddělení vadných záznamů po vyčerpání oprav; původní odpověď se nemění."""

from collections import Counter
from collections.abc import Callable
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from kg_pipeline.extraction.models import DocumentReview, EntityExtraction, EventExtraction

T = TypeVar('T', bound=BaseModel)
RECOVERY_VERSION = 'record-isolation-v1'


def errors(exc: ValueError) -> list[dict]:
    if isinstance(exc, ValidationError):
        return [{'path': list(item['loc']), 'message': item['msg']}
                for item in exc.errors(include_input=False, include_url=False)]
    return [{'path': [], 'message': str(exc)}]


def recover_records(stage: str, raw: object, model: type[T], check: Callable[[T], object] | None,
                    context: dict) -> tuple[T, dict] | None:
    """Přijme jen známou obálku a znovu validované záznamy, nikdy neopravuje fakta."""
    if check is None or model not in (EntityExtraction, EventExtraction, DocumentReview):
        return None
    if not isinstance(raw, dict) or set(raw) - model.model_fields.keys():
        return None
    if any(field.is_required() and name not in raw for name, field in model.model_fields.items()):
        return None
    if any(not isinstance(value, list) for value in raw.values()):
        return None
    report = {'policy': RECOVERY_VERSION, 'status': 'partial', 'stage': stage, 'quarantined': []}

    def reject(field: str, index: int | None, record: object, reason: list[dict]) -> None:
        report['quarantined'].append({'field': field, 'index': index,
            'local_id': record.get('local_id') if isinstance(record, dict) else None,
            'raw': record, 'errors': reason})

    if model is DocumentReview:
        result = recover_review(raw, context, reject)
    else:
        kept = {field: [] for field in model.model_fields}
        # Nevalidní vstupní dokument nebo globální omezení nelze obejít filtrací.
        check(model.model_validate(kept))
        blocked_evidence = set()
        order = ['evidence', 'entities', 'events', 'relations']
        for field in order:
            if field not in kept:
                continue
            records = raw.get(field, [])
            ids = Counter(record.get('local_id') for record in records
                          if isinstance(record, dict) and isinstance(record.get('local_id'), str))
            for index, record in enumerate(records):
                local_id = record.get('local_id') if isinstance(record, dict) else None
                try:
                    if isinstance(local_id, str) and ids[local_id] > 1:
                        raise ValueError(f'Duplicitní ID {local_id}; všechny jeho výskyty byly odděleny.')
                    if isinstance(record, dict) and isinstance(record.get('evidence_ids'), list):
                        if any(eid in blocked_evidence for eid in record['evidence_ids'] if isinstance(eid, str)):
                            raise ValueError('Záznam odkazuje na vyřazený nebo nejednoznačný důkaz.')
                    candidate = model.model_validate({**kept, field: [*kept[field], record]})
                    check(candidate)
                except ValueError as exc:
                    reject(field, index, record, errors(exc))
                    if field == 'evidence' and isinstance(local_id, str):
                        blocked_evidence.add(local_id)
                else:
                    kept[field].append(record)
        result = model.model_validate(kept)
    if not report['quarantined']:
        return None
    if model is EntityExtraction and not result.entities:
        # Bez jediné validní entity není co předat dál; prázdná extrakce nesmí maskovat selhání.
        return None
    check(result)
    report['retained'] = {field: len(getattr(result, field)) for field in model.model_fields}
    report['discarded_records'] = len(report['quarantined'])
    return result, report


def recover_review(raw: dict, context: dict, reject: Callable) -> DocumentReview:
    """Chybějící či vadné rozhodnutí nemůže potvrdit tvrzení; ostatní revize se zachovají."""
    result = {}
    for field in ('entities', 'events', 'relations'):
        expected = [item['local_id'] for item in context['extraction'].get(field, [])]
        records = raw.get(field, [])
        counts = Counter(record.get('local_id') for record in records
                         if isinstance(record, dict) and isinstance(record.get('local_id'), str))
        valid = {}
        for index, record in enumerate(records):
            local_id = record.get('local_id') if isinstance(record, dict) else None
            try:
                if not isinstance(local_id, str) or local_id not in expected:
                    raise ValueError('Rozhodnutí neodkazuje na žádný vstupní záznam této kategorie.')
                if counts[local_id] > 1:
                    raise ValueError('Duplicitní rozhodnutí; bez výběru jedné z konfliktních variant.')
                parsed = DocumentReview.model_validate({'entities': [], 'events': [], 'relations': [], field: [record]})
                decision = getattr(parsed, field)[0]
                if field == 'relations' and any(getattr(decision, key) is None for key in
                        ('relation_supported', 'time_supported', 'modality_preserved')):
                    raise ValueError('Revize vztahu potřebuje explicitní kontroly významu, času a modality.')
                valid[local_id] = decision.model_dump()
            except ValueError as exc:
                reject(field, index, record, errors(exc))
        result[field] = []
        for local_id in expected:
            if local_id in valid:
                result[field].append(valid[local_id])
                continue
            if not counts[local_id]:
                reject(field, None, {'local_id': local_id}, [{'path': [], 'message': 'Chybí rozhodnutí modelu.'}])
            # Toto je aplikační pojistka, nikoli doplnění historického tvrzení nebo modelového skóre.
            decision = {'local_id': local_id, 'decision': 'requires_review', 'confidence_percent': None,
                        'reason': 'Aplikační pojistka: chybí validní rozhodnutí modelu; podrobnosti jsou v auditu obnovy.'}
            if field != 'entities':
                decision.update(time_supported=False, modality_preserved=False)
                decision['roles_supported' if field == 'events' else 'relation_supported'] = False
            result[field].append(decision)
    return DocumentReview.model_validate(result)
