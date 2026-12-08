"""Kooperativní zastavení jednoho běhu, včetně jeho otevřených HTTP spojení."""

import threading
from collections.abc import Callable
from contextlib import contextmanager


class PipelineCancelled(Exception):
    pass


class CancellationToken:
    def __init__(self):
        self._event = threading.Event()
        self._lock = threading.RLock()
        self._callbacks: dict[object, Callable[[], None]] = {}

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self.cancelled:
            raise PipelineCancelled("Běh byl zastaven uživatelem.")

    def wait(self, seconds: float) -> None:
        """Přerušitelné čekání; cancel() probudí i dlouhý Retry-After okamžitě."""
        self._event.wait(seconds)
        self.check()

    def cancel(self) -> None:
        with self._lock:
            if self.cancelled:
                return
            self._event.set()
            callbacks = list(self._callbacks.values())
        for callback in callbacks:
            callback()

    @contextmanager
    def on_cancel(self, callback: Callable[[], None]):
        key = object()
        with self._lock:
            self._callbacks[key] = callback
            already_cancelled = self.cancelled
        try:
            if already_cancelled:
                callback()
            yield
        finally:
            with self._lock:
                self._callbacks.pop(key, None)
