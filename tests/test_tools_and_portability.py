import asyncio
import io
import secrets
import ssl
from dataclasses import replace
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path

import httpx
import pytest
from conftest import ask
from fastapi import HTTPException

from pilo import actions, backup, devices
from pilo.documents import Document, extract, render
from pilo.store import Settings, now, stamp, uid


@pytest.mark.parametrize("format", ["docx", "xlsx", "pptx", "pdf", "eml", "ics"])
def test_chinese_file_output_roundtrip(format):
    doc = Document(
        format=format,
        title="这周的书单",
        text="# 周末安排\n咖啡和读书\n记一件小事",
        start=now(),
        to="someone@example.test",
    )
    raw = render(doc)
    if format == "eml":
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        assert msg["subject"] == doc.title and msg["to"] == doc.to and msg["X-Unsent"] == "1"
        assert "咖啡和读书" in msg.get_content()
    else:
        text = extract("Pilo." + format, raw)["text"]
        assert "咖啡和读书" in text


def test_spreadsheet_treats_answers_as_text():
    from openpyxl import load_workbook

    doc = Document(format="xlsx", title="清单", text="科目\t数字\n内容\t=SUM(A1:A2)")
    book = load_workbook(io.BytesIO(render(doc)), data_only=False)
    assert book.active["B2"].data_type == "s"


def test_uploaded_text_and_type_validation(client):
    assert client.post("/api/extract", files={"file": ("file.bin", b"abc")}).status_code == 415
    assert client.post("/api/extract", files={"file": ("x.docx", b"broken")}).status_code == 422
    txt = client.post("/api/extract", files={"file": ("demo.txt", "测试材料".encode())})
    assert txt.status_code == 200 and txt.json()["text"] == "测试材料"


def test_action_preview_idempotent_expiry_rejection_and_file(client, db):
    rid = uid()
    args = {
        "request_id": rid,
        "kind": "email",
        "payload": {"title": "近况", "to": "test@example.test", "text": "一份草稿"},
    }
    row = client.post("/api/actions", json=args).json()
    assert row["state"] == "pending" and row["digest"]
    assert client.post("/api/actions", json=args).json()["id"] == rid
    assert (
        client.post(
            "/api/actions", json={**args, "payload": {**args["payload"], "text": "改写"}}
        ).status_code
        == 409
    )
    assert client.get("/api/actions/" + rid + "/file").status_code == 404
    assert client.post("/api/actions/" + rid + "/approve", json={"digest": "0" * 64}).status_code == 409
    for _ in range(2):
        receipt = client.post("/api/actions/" + rid + "/approve", json={"digest": row["digest"]})
        assert receipt.status_code == 200 and receipt.json()["state"] == "done"
    assert db.row("SELECT COUNT(*) n FROM events WHERE kind='采纳'")["n"] == 1
    content = client.get("/api/actions/" + rid + "/file")
    assert content.status_code == 200 and b"X-Unsent: 1" in content.content
    assert client.post("/api/actions/" + rid + "/undo").status_code == 409
    other = client.post("/api/actions", json={**args, "request_id": uid()}).json()
    assert client.post("/api/actions/" + other["id"] + "/reject").status_code == 200
    assert (
        client.post(
            "/api/actions/" + other["id"] + "/approve", json={"digest": other["digest"]}
        ).status_code
        == 409
    )
    third = client.post("/api/actions", json={**args, "request_id": uid()}).json()
    db.run("UPDATE actions SET expires=? WHERE id=?", stamp(now() - timedelta(seconds=1)), third["id"])
    expired = client.get("/api/actions").json()[0]
    assert expired["state"] == "expired"
    assert (
        client.post(
            "/api/actions/" + third["id"] + "/approve", json={"digest": expired["digest"]}
        ).status_code
        == 409
    )


def test_planpilot_actions_have_owner_version_and_verified_undo(app, client, db):
    class MockPilot:
        def __init__(self):
            self.tasks = {}
            self.cookie = "csrf-session"
            self.writes = 0

        def __call__(self, req):
            import json

            path = req.url.path
            if path.endswith("/login"):
                return httpx.Response(
                    200,
                    json={"user": {"id": "alice"}},
                    headers={"Set-Cookie": "pp_csrf=" + self.cookie + "; Path=/"},
                )
            if path.endswith("/me"):
                return httpx.Response(200, json={"id": "alice", "username": "alice"})
            if req.method == "GET":
                return httpx.Response(200, json=list(self.tasks.values()))
            assert req.headers["X-CSRF-Token"] == self.cookie
            self.writes += 1
            if path.endswith("/inbox"):
                self.tasks["demo"] = {**json.loads(req.content), "version": 1, "id": "demo", "done": False}
                return httpx.Response(201, json=self.tasks["demo"])
            if req.method == "DELETE":
                assert req.url.params["expected_version"] == "1"
                self.tasks.clear()
                return httpx.Response(204)
            raise AssertionError(path)

    pilot = MockPilot()
    app.state.plan.transport = httpx.MockTransport(pilot)
    client.patch("/api/settings", json={"allow_plan": True})
    assert (
        client.post("/api/plan/login", json={"identifier": "alice", "password": "dummy-secret"}).status_code
        == 200
    )
    row = client.post(
        "/api/actions", json={"kind": "plan_add", "payload": {"title": "写简报", "date": str(now().date())}}
    ).json()
    assert not pilot.writes and "owner" not in row["payload"]
    for _i in range(2):
        assert (
            client.post("/api/actions/" + row["id"] + "/approve", json={"digest": row["digest"]}).json()[
                "state"
            ]
            == "done"
        )
    assert pilot.writes == 1
    assert client.post("/api/actions/" + row["id"] + "/undo").status_code == 200
    assert not pilot.tasks and pilot.writes == 2
    assert client.post("/api/actions/" + row["id"] + "/undo").status_code == 409
    with db.db() as c:
        dumped = str(list(c.iterdump()))
    assert "dummy-secret" not in dumped and "csrf-session" not in dumped


@pytest.mark.parametrize(
    "url",
    [
        "http://www.example.org",
        "https://localhost:9090",
        "https://user:abc@example.org",
        "file:///etc/hosts",
        "https://printer.local",
    ],
)
def test_unsupported_web_sources_blocked(client, url):
    assert client.post("/api/actions", json={"kind": "web", "payload": {"url": url}}).status_code == 422


@pytest.mark.asyncio
async def test_private_ip_rejected_before_read(monkeypatch):
    with pytest.raises(HTTPException) as e:
        await actions.webpage("https://127.0.0.1/")
    assert e.value.status_code == 403


def test_disabled_tools_and_unknown_mcp(client):
    assert (
        client.post(
            "/api/actions", json={"kind": "mcp", "payload": {"name": "not-permitted", "arguments": {}}}
        ).status_code
        == 403
    )
    client.patch("/api/settings", json={"allow_tools": False})
    assert (
        client.post(
            "/api/actions", json={"kind": "wechat", "payload": {"title": "测试", "text": "只保存草稿"}}
        ).status_code
        == 403
    )


def test_encrypted_backup_roundtrip_preview_bad_password_and_corruption(client, db, llm):
    turn = ask(client, "这部分只留在加密文件里")
    client.post(
        "/api/memories", json={"scope": "通用", "content": "夏天喜欢喝乌龙茶", "origin": turn["id"]}
    )
    client.patch("/api/settings", json={"avatar": "scarf", "allow_plan": True})
    password = secrets.token_urlsafe(18)
    res = client.post("/api/backup", json={"password": password})
    assert res.status_code == 200
    data = res.content
    assert (
        data.startswith(backup.HEADER)
        and turn["question"].encode() not in data
        and password.encode() not in data
    )
    client.delete("/api/threads/" + turn["thread"])
    client.patch("/api/settings", json={"avatar": "classic"})

    def preview(value, content=data):
        return client.post(
            "/api/restore/check", data={"password": value}, files={"file": ("Pilo.pilo", content)}
        )

    assert preview("a wrong passphrase").status_code == 422
    assert preview(password, data[:-5]).status_code == 422
    assert not db.threads() and db.settings().avatar == "classic"
    parsed = preview(password)
    assert parsed.status_code == 200 and parsed.json()["threads"] == 1
    ticket = {"ticket": parsed.json()["ticket"]}
    restored = client.post("/api/restore", json=ticket)
    assert restored.status_code == 200 and db.settings().avatar == "scarf"
    assert not db.settings().allow_plan
    assert db.turns(turn["thread"])[0]["question"] == turn["question"]
    assert client.post("/api/restore", json=ticket).status_code == 409
    path = db.path.parent / "recovery" / restored.json()["recovery"]
    assert path.is_file() and path.stat().st_mode & 0o777 == 0o600
    assert not backup.unpack(path.read_bytes(), password)["tables"]["threads"]


@pytest.mark.asyncio
async def test_real_tls_pair_consent_scopes_and_revocation(app, db, llm):
    private = uid()
    allowed = uid()
    db.add_turn(private, uid(), "私有内容", "Mac 可见", {})
    db.add_turn(allowed, uid(), "自选对话", "已分享", {})
    db.configure(Settings(nickname="不能外传的昵称", about="私密资料"))
    dev = app.state.devices
    try:
        assert not dev.inventory()["active"]
        await dev.start("127.0.0.1")
        assert dev.image().startswith(b"\x89PNG")
        context = ssl.create_default_context(cafile=str(Path(dev.folder.name) / "cert.pem"))
        async with (
            httpx.AsyncClient(
                base_url=dev.origin, verify=context, trust_env=False, headers={"X-Pilo": "1"}
            ) as phone,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1", headers={"X-Pilo": "1"}
            ) as mac,
        ):
            body = {"name": "合成测试手机", "key": dev.link[0]}
            assert (await phone.get("/api/phone/threads")).status_code == 401
            claim = await phone.post("/api/phone/claim", json=body)
            assert claim.status_code == 200 and "HttpOnly" in claim.headers["set-cookie"]
            assert (await phone.post("/api/phone/claim", json=body)).status_code == 401
            assert (await phone.get("/api/phone/threads")).status_code == 401
            entry = dev.inventory()["sessions"][0]
            assert entry["code"] == claim.json()["code"]
            key = "/api/devices/" + entry["id"]
            assert (await mac.post(key + "/admit", json={"thread": allowed})).status_code == 200
            assert [r["id"] for r in (await phone.get("/api/phone/threads")).json()] == [allowed]
            assert (await phone.get("/api/phone/threads/" + private)).status_code == 404
            assert (await phone.get("/api/settings")).status_code == 404
            assert (
                await phone.post("/api/phone/stream", json={"message": "继续", "thread": private})
            ).status_code == 403
            response = await phone.post("/api/phone/stream", json={"message": "继续聊", "thread": allowed})
            assert response.status_code == 200 and '"done"' in response.text
            assert "不能外传的昵称" not in str(llm) and "私有内容" not in str(llm)
            assert (await phone.post("/api/phone/stream", json={"message": "新话题"})).status_code == 200
            assert len((await phone.get("/api/phone/threads")).json()) == 2
            assert (await mac.delete(key)).status_code == 200
            assert (await phone.get("/api/phone/threads")).status_code == 401
    finally:
        await dev.stop()
    assert not dev.inventory()["active"]


@pytest.mark.asyncio
async def test_phone_listener_closes_when_idle_and_reopens_with_a_new_identity(app, monkeypatch):
    dev = app.state.devices
    monkeypatch.setattr(devices, "CONNECTION_SECONDS", 0.45)
    try:
        await dev.start("127.0.0.1")
        folder = Path(dev.folder.name)
        old_worker, old_key = dev.worker, dev.link[0]
        old_fingerprint = dev.fingerprint
        port = int(dev.origin.rsplit(":", 1)[1])
        # No more requests. The server must wake up and close without a settings poll.
        await asyncio.wait_for(asyncio.shield(old_worker), timeout=4)
        assert not await asyncio.to_thread(folder.exists) and not dev.inventory()["active"]
        assert not dev.fingerprint and not dev.origin and not dev.sessions and not dev.link
        with pytest.raises(ConnectionRefusedError):
            await asyncio.open_connection("127.0.0.1", port)
        monkeypatch.setattr(devices, "CONNECTION_SECONDS", 604800)
        await dev.start("127.0.0.1")
        assert dev.fingerprint != old_fingerprint and dev.link[0] != old_key
        context = ssl.create_default_context(cafile=str(Path(dev.folder.name) / "cert.pem"))
        async with httpx.AsyncClient(
            base_url=dev.origin, verify=context, trust_env=False, headers={"X-Pilo": "1"}
        ) as phone:
            rejected = await phone.post("/api/phone/claim", json={"key": old_key, "name": "旧配对码"})
            assert rejected.status_code == 401 and not dev.sessions
    finally:
        await dev.stop()


@pytest.mark.asyncio
async def test_phone_rejects_expired_qr_and_pending_admission_even_after_sleep(app):
    dev = app.state.devices
    try:
        await dev.start("127.0.0.1")
        first = dev.server
        secret, deadline = dev.link
        dev.link = (secret, replace(deadline, wall=0))
        assert not dev.inventory()["qr"]
        with pytest.raises(HTTPException) as expired:
            dev.image()
        assert expired.value.status_code == 409
        await dev.start("127.0.0.1")
        assert dev.server is first and dev.link[0] != secret
        context = ssl.create_default_context(cafile=str(Path(dev.folder.name) / "cert.pem"))
        async with (
            httpx.AsyncClient(
                base_url=dev.origin, verify=context, trust_env=False, headers={"X-Pilo": "1"}
            ) as phone,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1", headers={"X-Pilo": "1"}
            ) as mac,
        ):
            body = {"name": "临时测试设备", "key": dev.link[0]}
            assert (await phone.post("/api/phone/claim", json=body)).status_code == 200
            pending = next(iter(dev.sessions.values()))
            key = "/api/devices/" + pending["id"] + "/admit"
            pending["expiry"] = replace(pending["expiry"], monotonic=0)
            assert (await mac.post(key, json={})).status_code == 409
            assert not dev.sessions
            await dev.start("127.0.0.1")
            body["key"] = dev.link[0]
            assert (await phone.post("/api/phone/claim", json=body)).status_code == 200
            key = "/api/devices/" + dev.inventory()["sessions"][0]["id"] + "/admit"
            first.deadline = replace(first.deadline, wall=0)
            assert (await mac.post(key, json={})).status_code == 409
            assert not dev.sessions and not dev.inventory()["active"]
        await dev.start("127.0.0.1")
        assert dev.server is not first and dev.inventory()["active"] and not dev.sessions
    finally:
        await dev.stop()
