from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from pilo import models
from pilo.app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "pilo.db")


@pytest.fixture
def client(app):
    return TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-Pilo": "1"})


@pytest.fixture
def db(app):
    return app.state.store


@pytest.fixture
def llm(monkeypatch):
    calls = []

    async def generate(dialog, model, cfg, stats):
        calls.append((dialog, model))
        stats.input = 70
        stats.output = 10
        yield "测试"
        yield "回答。"

    monkeypatch.setattr(models, "completion", generate)
    return calls


def ask(client, message, **kw):
    response = client.post("/api/stream", json={"message": message, **kw})
    assert response.status_code == 200, response.text
    parts = [json.loads(line) for line in response.text.splitlines()]
    assert parts[0]["event"] == "start" and parts[-1]["event"] == "done", parts
    assert "".join(x["text"] for x in parts if x["event"] == "delta") == parts[-1]["turn"]["answer"]
    return parts[-1]["turn"]
