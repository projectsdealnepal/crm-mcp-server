"""Settings read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    db_path: Path
    audit_log_path: Path
    read_only: bool
    api_key: str | None
    host: str
    port: int

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=Path(os.getenv("CRM_DB_PATH", "data/crm.db")),
            audit_log_path=Path(os.getenv("CRM_AUDIT_LOG", "data/audit.jsonl")),
            read_only=_bool(os.getenv("CRM_READ_ONLY"), default=False),
            api_key=os.getenv("CRM_API_KEY") or None,
            host=os.getenv("CRM_HOST", "127.0.0.1"),
            port=int(os.getenv("CRM_PORT", "8000")),
        )
