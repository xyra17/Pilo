import base64

import httpx
import pytest
from conftest import ask
from fastapi import HTTPException

from pilo import research


@pytest.mark.parametrize(
    "repo,path",
    [
        ("localhost/test", "../secret.json"),
        ("a/b?c=q", ""),
        ("file:///home", ""),
        ("http://github.com/x/y", ""),
        ("a/b", "test.exe"),
        ("a/b", "/etc/foo.py"),
        ("a/b", "a\\b.md"),
    ],
)
def test_only_public_repository_names(repo, path):
    with pytest.raises(HTTPException):
        research.prepare("github", {"repo": repo, "path": path})


@pytest.mark.asyncio
async def test_repository_overview_and_fixed_revision():
    commit = "a" * 40
    requests = []

    def server(req):
        assert "Authorization" not in req.headers
        assert req.url.host == "api.github.com"
        requests.append(req)
        op = req.url.path.removeprefix("/repos/alice/tea")
        responses = {
            "": {
                "full_name": "alice/tea",
                "has_issues": True,
                "default_branch": "main",
                "language": "Python",
                "license": {"spdx_id": "MIT"},
            },
            "/commits/main": {"sha": commit},
            "/readme": {"encoding": "base64", "content": base64.b64encode(b"# TEA").decode()},
            "/issues": [
                {"number": 11, "title": "Fix failed tests"},
                {"number": 22, "title": "PR", "pull_request": {"url": "https://example.test"}},
            ],
            "/git/trees/" + commit: {"tree": [{"path": "tests/test_leaf.py", "type": "blob", "size": 23}]},
            "/contents/tests/test_leaf.py": {
                "encoding": "base64",
                "content": base64.b64encode(b"assert 'tea'").decode(),
            },
        }
        return httpx.Response(200, json=responses[op])

    transport = httpx.MockTransport(server)
    req = research.prepare("github", {"repo": "https://github.com/alice/tea.git"})
    overview = await research.github(req, transport)
    assert "README" in overview["text"] and "TEA" in overview["text"] and "MIT" in overview["text"]
    assert len(overview["issues"]) == 1 and overview["files"] == ["tests/test_leaf.py"]
    file = await research.github({**req, "ref": overview["ref"], "path": overview["files"][0]}, transport)
    assert file["text"] == "assert 'tea'" and requests[-1].url.params["ref"] == commit


@pytest.mark.asyncio
async def test_bounded_search_service(monkeypatch):
    monkeypatch.setattr(research, "SEARCH_TOKEN", "sample-token")

    def search(req):
        assert req.headers["X-Subscription-Token"] == "sample-token"
        assert req.url.params["q"] == "瓷茶杯"
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {"title": "茶", "description": "瓷茶杯", "url": "https://example.org"},
                        {"url": "http://example.com"},
                    ]
                }
            },
        )

    hits = await research.search(
        research.prepare("search", {"query": "瓷茶杯"}), httpx.MockTransport(search)
    )
    assert len(hits["hits"]) == 1 and "example.org" in hits["text"]
    assert "sample-token" not in str(hits)


def test_research_from_chat_is_a_handoff_only(client, db, llm):
    r = ask(client, "帮我评估一下 https://github.com/alice/tea 这个项目")
    assert r["meta"]["action"]["section"] == "GitHub" and r["meta"]["action"]["text"] == "alice/tea"
    assert ask(client, "上网查一下春茶")["meta"]["action"]["section"] == "搜索"
    assert ask(client, "看看微信收件箱")["meta"]["action"]["section"] == "微信"
    assert not llm and not db.rows("SELECT * FROM actions")
