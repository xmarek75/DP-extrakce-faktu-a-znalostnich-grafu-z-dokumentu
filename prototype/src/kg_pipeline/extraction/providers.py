"""Výběr poskytovatele podle snapshotu konkrétního kroku; žádný automatický fallback."""

import threading

from kg_pipeline.extraction.cancellation import CancellationToken
from kg_pipeline.extraction.ollama import OllamaClient
from kg_pipeline.extraction.openrouter import OpenRouterClient


class ProviderRouter:
    def __init__(self, config):
        self.config = config
        self.cancellation = CancellationToken()
        self.clients = {}
        self.lock = threading.Lock()

    def bind_cancellation(self, cancellation):
        self.cancellation = cancellation
        for client in self.clients.values():
            client.bind_cancellation(cancellation)

    def client(self, provider):
        with self.lock:
            if provider not in self.clients:
                factory = {'ollama': OllamaClient, 'openrouter': OpenRouterClient}[provider]
                client = factory(self.config)
                client.bind_cancellation(self.cancellation)
                self.clients[provider] = client
            return self.clients[provider]

    def inventory(self):
        inventories = {provider: self.client(provider).inventory()
                       for provider in sorted({s.provider for _, s in self.config.models})}
        return {'server': {key: value['server'] for key, value in inventories.items()},
                'models': [{**model, 'provider': provider} for provider, value in inventories.items()
                           for model in value['models']]}

    def prepare_request(self, settings, payload):
        return self.client(settings.provider).prepare_request(settings, payload) if settings.provider == 'openrouter' else payload

    def chat_for(self, settings, payload):
        return self.client(settings.provider).chat(payload)
