"""Starts the real HTTP server in a subprocess and talks to it like a remote client would."""

import json
import os
import socket
import subprocess
import sys
import time

import httpx2
import pytest
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client

pytestmark = pytest.mark.anyio


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server_url(tmp_path):
    port = _free_port()
    env = {**os.environ, "CRM_DB_PATH": str(tmp_path / "crm.db"), "CRM_AUDIT_LOG": str(tmp_path / "audit.jsonl"),
           "CRM_API_KEY": "secret-test-key", "CRM_PORT": str(port), "CRM_HOST": "127.0.0.1"}
    proc = subprocess.Popen([sys.executable, "-m", "crm_mcp", "--http"], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx2.get(f"{base}/health").status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("server did not start")
    yield base
    proc.terminate()
    proc.wait(timeout=10)


def test_health_is_public(server_url):
    assert httpx2.get(f"{server_url}/health").json() == {"status": "ok", "read_only": False}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_mcp_endpoint_requires_api_key(server_url, headers):
    r = httpx2.post(f"{server_url}/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401


async def test_remote_client_can_call_tools(server_url):
    async with httpx2.AsyncClient(headers={"Authorization": "Bearer secret-test-key"}) as http:
        async with Client(streamable_http_client(f"{server_url}/mcp", http_client=http)) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            result = await client.call_tool("list_inactive_customers", {"days": 60, "limit": 3})
    assert "add_note" in names
    assert not result.is_error
    payload = result.structured_content or json.loads(result.content[0].text)
    assert payload["count"] == 3
