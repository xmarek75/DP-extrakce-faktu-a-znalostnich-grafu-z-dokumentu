"""Malý klient oficiálního Ollama HTTP API se strukturovaným výstupem."""

import json
import socket
from http.client import HTTPConnection, HTTPException
from typing import Protocol
from urllib.parse import urlsplit

from kg_pipeline.extraction.config import PipelineConfig
from kg_pipeline.extraction.cancellation import CancellationToken


class OllamaError(RuntimeError):
    def __init__(self, message: str, response: str | None = None):
        super().__init__(message)
        self.response = response


class ModelBackend(Protocol):
    def inventory(self) -> dict: ...
    def chat(self, payload: dict) -> dict: ...


def generation_schema(schema: dict) -> dict:
    """Zachová limity délky i při nepodporovaném pomocném regexu Text."""
    def adapt(value):
        if isinstance(value, dict):
            # Ollama pro neukotvené \S hlásí fallback na libovolný řetězec,
            # který obchází i maxLength. Neprázdnost dál kontroluje Pydantic.
            result = {key: adapt(item) for key, item in value.items()
                      if not (key == "pattern" and item == r"\S")}
            # Nová generování žádají explicitní skóre nebo null. Načítání starých
            # auditů přes Pydantic dál dovoluje vynechané pole.
            if "confidence_percent" in result.get("properties", {}):
                result["required"] = list(dict.fromkeys([*result.get("required", []), "confidence_percent"]))
            return result
        if isinstance(value, list):
            return [adapt(item) for item in value]
        return value
    return adapt(schema)


class OllamaClient:
    def __init__(self, config: PipelineConfig):
        self.config = config
        self.cancellation = CancellationToken()

    def bind_cancellation(self, cancellation: CancellationToken) -> None:
        self.cancellation = cancellation

    def _request(self, path: str, payload: dict | None = None) -> dict:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        endpoint = urlsplit(self.config.base_url)
        # HTTPConnection nepoužívá proxy ani nenásleduje přesměrování.
        connection = HTTPConnection(endpoint.hostname, endpoint.port or 80,
                                    timeout=min(3, self.config.timeout_seconds))
        connection.auto_open = 0  # Po zrušení nesmí send() potají navázat nové spojení.
        cancellation_socket = None

        def abort():
            for handle in (cancellation_socket, connection.sock):
                if handle is not None:
                    try:
                        handle.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
            connection.close()

        try:
            with self.cancellation.on_cancel(abort):
                self.cancellation.check()
                connection.connect()
                self.cancellation.check()
                # Duplicitní handle dovolí shutdown i po předání socketu HTTPResponse.
                cancellation_socket = connection.sock.dup()
                connection.sock.settimeout(self.config.timeout_seconds)
                connection.request("POST" if payload is not None else "GET", path, body=body,
                                   headers={"Content-Type": "application/json"})
                response = connection.getresponse()
                raw = response.read().decode("utf-8")
                self.cancellation.check()
                if response.status >= 300:
                    raise OllamaError(f"Ollama HTTP {response.status}; podrobnosti jsou v auditu běhu.", raw)
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise OllamaError("Ollama vrátila neplatný formát odpovědi.")
                return data
        except (OSError, HTTPException):
            self.cancellation.check()
            raise OllamaError("Lokální Ollama není dostupná nebo vypršel časový limit. Ověř server a timeout_seconds.") from None
        except (json.JSONDecodeError, UnicodeError):
            self.cancellation.check()
            raise OllamaError("Ollama nevrátila platnou JSON odpověď.") from None
        finally:
            connection.close()
            if cancellation_socket is not None:
                cancellation_socket.close()

    def inventory(self) -> dict:
        return {"server": self._request("/api/version"), "models": self._request("/api/tags").get("models", [])}

    def chat(self, payload: dict) -> dict:
        return self._request("/api/chat", payload)
