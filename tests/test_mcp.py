"""Run an actual MCP Streamable HTTP round trip on a random loopback port."""

import asyncio
import socket

import httpx
import pytest
import uvicorn
from mcp.server.fastmcp import FastMCP

from pilo import actions
from pilo.devices import CompanionServer


@pytest.mark.asyncio
async def test_real_local_mcp_transport_requires_allowlist_and_approval(app, db, monkeypatch):
    mcp = FastMCP("Pilo fixture", stateless_http=True, json_response=True)
    activity = []

    @mcp.tool()
    def count_words(text: str) -> int:
        """Count a sample."""
        activity.append(text)
        return len(text.split())

    @mcp.tool()
    def another_tool() -> str:
        return "hidden"

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
    server = CompanionServer(
        uvicorn.Config(
            mcp.streamable_http_app(),
            host="127.0.0.1",
            port=0,
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=2,
        )
    )
    worker = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.02)
        assert server.started
        monkeypatch.setattr(actions, "MCP_TOOLS", frozenset({"count_words"}))
        monkeypatch.setattr(actions, "MCP_URL", address)
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8765",
            transport=httpx.ASGITransport(app=app),
            headers={"X-Pilo": "1"},
        ) as client:
            listed = await client.get("/api/mcp/tools")
            assert listed.status_code == 200, listed.text[:250]
            assert [i["name"] for i in listed.json()] == ["count_words"]
            blocked = await client.post(
                "/api/actions", json={"kind": "mcp", "payload": {"name": "another_tool", "arguments": {}}}
            )
            assert blocked.status_code == 403
            row = (
                await client.post(
                    "/api/actions",
                    json={
                        "kind": "mcp",
                        "payload": {"name": "count_words", "arguments": {"text": "tea and cinnamon"}},
                    },
                )
            ).json()
            assert not activity
            result = (
                await client.post("/api/actions/" + row["id"] + "/approve", json={"digest": row["digest"]})
            ).json()
            assert result["state"] == "done" and result["result"]["text"] == "3"
            assert activity == ["tea and cinnamon"]
    finally:
        server.should_exit = True
        await worker
