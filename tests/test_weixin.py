"""Protocol-level tests use a synthetic iLink server. Never contact a real account."""

import asyncio
import base64
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi import HTTPException

from pilo import weixin


def message(text="从微信带来一件小事", **kw):
    return {
        "from_user_id": "owner@im",
        "to_user_id": "mybot",
        "message_id": 831,
        "message_type": 1,
        "message_state": 2,
        "context_token": "not-public",
        "item_list": [{"type": 1, "text_item": {"text": text}}],
        **kw,
    }


def authorized(app):
    agent = app.state.weixin
    agent.owner = "owner@im"
    agent.bot = "mybot"
    agent.token = "just-a-synthetic-token"
    agent.state = "connected"
    agent.receive({"msgs": [message()]})
    return agent


@pytest.mark.asyncio
async def test_auth_and_owner_filters_no_real_account(app):
    calls = []

    async def server(req):
        calls.append(req)
        op = req.url.path.split("/")[-1]
        if op == "get_bot_qrcode":
            assert req.method == "POST" and "authorization" not in req.headers
            assert json.loads(req.content) == {"local_token_list": []}
            return httpx.Response(
                200, json={"qrcode": "secret-code", "qrcode_img_content": "test-qr", "ret": 0}
            )
        if op == "get_qrcode_status":
            assert req.method == "GET" and "authorization" not in req.headers
            assert req.url.params["qrcode"] == "secret-code"
            if "verify_code" not in req.url.params:
                return httpx.Response(200, json={"status": "need_verifycode"})
            assert req.url.params["verify_code"] == "451823"
            return httpx.Response(
                200,
                json={
                    "status": "confirmed",
                    "bot_token": "bot-secret",
                    "ilink_user_id": "owner@im",
                    "ilink_bot_id": "mybot",
                    "baseurl": "https://ilinkai.weixin.qq.com/",
                },
            )
        assert op == "getupdates" and req.headers["Authorization"] == "Bearer bot-secret"
        return httpx.Response(
            200,
            json={
                "ret": 0,
                "msgs": [
                    message(),
                    message(),
                    message(message_id=832, group_id="no"),
                    message(message_id=833, from_user_id="stranger"),
                    message(message_id=834, message_type=2),
                ],
                "get_updates_buf": "cursor1",
            },
        )

    inbox = weixin.Inbox(app.state.store, httpx.MockTransport(server))
    assert not calls and inbox.status()["state"] == "off"
    assert (await inbox.start())["state"] == "wait"
    assert inbox.qr().startswith(b"\x89PNG")
    assert (await inbox.poll())["state"] == "pin"
    assert (await inbox.poll("451823"))["state"] == "connected"
    await asyncio.sleep(0.03)
    assert len(inbox.status()["messages"]) == 1 and inbox.cursor == "cursor1"
    assert "not-public" not in str(inbox.status()) and "bot-secret" not in str(inbox.status())
    await inbox.close()
    assert not inbox.token and inbox.status()["messages"] == [] and inbox.reader is None
    assert not any(r.url.path.endswith("sendmessage") for r in calls)


def test_send_requires_bound_approval_and_is_exactly_once(app, client, db, llm):
    inbox = authorized(app)
    posted = []

    def server(req):
        assert req.url.path == "/ilink/bot/sendmessage"
        posted.append(json.loads(req.content))
        return httpx.Response(200, json={"ret": 0})

    inbox.transport = httpx.MockTransport(server)
    key = next(iter(inbox.items))
    draft = client.post("/api/weixin/items/" + key + "/draft")
    assert draft.json() == {"text": "测试回答。"} and llm
    body = {"kind": "weixin_reply", "payload": {"ref": key, "text": "收到。"}}
    card = client.post("/api/actions", json=body).json()
    second = client.post("/api/actions", json=body).json()
    assert not posted and "session" not in card["payload"]
    path = "/api/actions/" + card["id"] + "/approve"
    assert client.post(path, json={"digest": "0" * 64}).status_code == 409
    for _ in range(2):
        assert client.post(path, json={"digest": card["digest"]}).json()["state"] == "done"
    rejected = client.post("/api/actions/" + second["id"] + "/approve", json={"digest": second["digest"]})
    assert rejected.json()["state"] == "failed" and len(posted) == 1
    msg = posted[0]["msg"]
    assert msg["context_token"] == "not-public" and msg["to_user_id"] == "owner@im"
    assert msg["item_list"][0]["text_item"]["text"] == "收到。"
    with db.db() as connection:
        sql = "\n".join(connection.iterdump())
        assert (
            "just-a-synthetic-token" not in sql
            and "not-public" not in sql
            and "从微信带来一件小事" not in sql
        )
    assert client.post("/api/weixin/close").json()["state"] == "off"


def test_no_replay_after_logout_and_unknown_response(app, client, db):
    agent = authorized(app)
    send = AsyncMock(side_effect=HTTPException(504, "网络中断"))
    agent.request = send

    def submit():
        key = next(iter(agent.items))
        return client.post(
            "/api/actions", json={"kind": "weixin_reply", "payload": {"ref": key, "text": "预览内容"}}
        ).json()

    card = submit()
    client.post("/api/weixin/close")
    authorized(app)

    def approve(c):
        return client.post("/api/actions/" + c["id"] + "/approve", json={"digest": c["digest"]})

    assert approve(card).json()["state"] == "failed"
    send.assert_not_called()
    card = submit()
    assert approve(card).json()["state"] == "unknown" and approve(card).status_code == 409
    send.assert_awaited_once()
    client.patch("/api/settings", json={"allow_tools": False})
    assert not agent.token and not agent.items
    assert client.post("/api/weixin/start").status_code == 403


@pytest.mark.asyncio
async def test_received_file_uses_bound_media_parameters_only(app):
    agent = authorized(app)
    key = b"example-test-key"
    text = "这是给 Pilo 的一份资料。".encode()
    pad = padding.PKCS7(128).padder()
    raw = pad.update(text) + pad.finalize()
    op = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    blob = op.update(raw) + op.finalize()
    requests = []

    def server(req):
        requests.append(req)
        assert req.url.host == "novac2c.cdn.weixin.qq.com" and "authorization" not in req.headers
        return httpx.Response(200, content=blob)

    agent.transport = httpx.MockTransport(server)
    media = {"aes_key": base64.b64encode(key.hex().encode()).decode(), "encrypt_query_param": "opaque"}
    item = {"type": 4, "file_item": {"file_name": "../../资料.txt", "media": media}}
    agent.receive({"msgs": [message(message_id=20, item_list=[item])]})
    assert not requests
    ref = agent.status()["messages"][0]["id"]
    result = await agent.attachment(ref)
    assert result["name"] == "资料.txt" and result["text"].encode() == text
    media["full_url"] = "https://outside.example/test"
    with pytest.raises(HTTPException) as e:
        await agent.attachment(ref)
    assert e.value.status_code == 403 and len(requests) == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://ilinkai.weixin.qq.com",
        "https://ilinkai.weixin.qq.com.example.org",
        "https://user@ilinkai.weixin.qq.com",
        "https://ilinkai.weixin.qq.com:7000",
    ],
)
def test_no_nonservice_redirects(url):
    assert not weixin.trusted(url)
