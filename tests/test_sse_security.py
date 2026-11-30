"""SSE transport: bearer token and DNS-rebinding protection."""
import pytest
from starlette.testclient import TestClient

import olaf.chunks
import olaf.server
from olaf.config import Config
from olaf.server import _allowed_hosts, _make_sse_app

TOKEN = "s3cret"


class _NoQdrant:
    def __init__(self, *args, **kwargs):
        pass


@pytest.fixture
def client(monkeypatch):
    # No Qdrant needed: the rejected requests never reach a tool.
    monkeypatch.setattr(olaf.server, "QdrantClient", _NoQdrant)
    monkeypatch.setattr(olaf.chunks, "QdrantClient", _NoQdrant)
    config = Config()
    config.embedding.enabled = False
    # Not used as a context manager: the lifespan (which connects to Oxigraph) does not run.
    return TestClient(_make_sse_app(config, auth_token=TOKEN), base_url="http://localhost:8000")


def test_missing_token_is_rejected(client):
    assert client.get("/sse").status_code == 401
    assert client.post("/messages/?session_id=x", json={}).status_code == 401


def test_wrong_token_is_rejected(client):
    assert client.get("/sse", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_foreign_host_is_rejected(client):
    headers = {"Authorization": f"Bearer {TOKEN}", "Host": "evil.example.com"}
    assert client.get("/sse", headers=headers).status_code == 421


def test_foreign_origin_is_rejected(client):
    headers = {"Authorization": f"Bearer {TOKEN}", "Origin": "http://evil.example.com"}
    assert client.get("/sse", headers=headers).status_code == 403


def test_allowed_hosts(monkeypatch):
    monkeypatch.setenv("OLAF_ALLOWED_HOSTS", "olaf.example.com, 10.0.0.5:8000")
    hosts = _allowed_hosts()
    assert {"localhost:*", "127.0.0.1:*", "olaf.example.com", "olaf.example.com:*", "10.0.0.5:8000"} <= set(hosts)
    assert "10.0.0.5:8000:*" not in hosts
