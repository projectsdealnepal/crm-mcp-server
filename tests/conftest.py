import pytest

from crm_mcp.config import Settings
from crm_mcp.seed import seed


@pytest.fixture
def settings(tmp_path):
    s = Settings(db_path=tmp_path / "crm.db", audit_log_path=tmp_path / "audit.jsonl",
                 read_only=False, api_key="test-key", host="127.0.0.1", port=8765)
    seed(s)
    return s


@pytest.fixture
def anyio_backend():
    return "asyncio"
