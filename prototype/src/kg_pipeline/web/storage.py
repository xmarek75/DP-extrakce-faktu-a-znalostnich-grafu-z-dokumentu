"""Malé lokální JSON úložiště. Obsah uploadu nikdy neurčuje cestu souboru."""

import json
import re
import threading
from pathlib import Path
from uuid import uuid4

from kg_pipeline.extraction.telemetry import atomic_json, now


class Store:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def path(self, group: str, key: str) -> Path:
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,180}', key):
            raise ValueError('Neplatný identifikátor.')
        return self.root / group / (key + '.json')

    def get(self, group: str, key: str) -> dict:
        return json.loads(self.path(group, key).read_text(encoding='utf-8'))

    def put(self, group: str, key: str, value: dict) -> dict:
        with self.lock:
            atomic_json(self.path(group, key), value)
        return value

    def list(self, group: str) -> list[dict]:
        with self.lock:
            return sorted([json.loads(p.read_text(encoding='utf-8')) for p in (self.root / group).glob('*.json')],
                          key=lambda x: x.get('created_at', ''), reverse=True)

    def document(self, name: str, text: str, synthetic: bool = False) -> dict:
        if not text.strip() or '\x00' in text:
            raise ValueError('Dokument musí obsahovat neprázdný text bez nulových znaků.')
        if len(text.encode('utf-8')) > 2 * 1024 * 1024:
            raise ValueError('Dokument překračuje limit 2 MiB.')
        key = 'doc-' + uuid4().hex[:16]
        name = name.replace('\\', '/').split('/')[-1][:180]
        if Path(name).suffix.lower() not in {'.txt', '.md'}:
            raise ValueError('Podporované formáty jsou TXT a Markdown v UTF-8.')
        return self.put('documents', key, {'id': key, 'name': name, 'text': text,
            'synthetic': synthetic, 'size': len(text.encode('utf-8')), 'created_at': now(), 'status': 'ready'})
