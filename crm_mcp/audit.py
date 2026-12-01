"""Audit log: one JSON line per tool call (who called what, with which arguments, and the result)."""

from __future__ import annotations

import functools
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_lock = threading.Lock()


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, entry: dict[str, Any]) -> None:
        line = json.dumps(entry, default=str)
        with _lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def wrap(self, fn: Callable[..., Any], *, kind: str) -> Callable[..., Any]:
        """Wrap a tool so every call is logged. functools.wraps keeps the signature for the schema."""

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            entry: dict[str, Any] = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "tool": fn.__name__,
                "kind": kind,
                "args": kwargs,
            }
            try:
                result = fn(*args, **kwargs)
                entry["ok"] = True
                return result
            except Exception as exc:
                entry["ok"] = False
                entry["error"] = str(exc)
                raise
            finally:
                entry["ms"] = round((time.perf_counter() - started) * 1000, 1)
                self.write(entry)

        return wrapper
