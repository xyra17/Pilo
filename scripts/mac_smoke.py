"""Run the Mac app detached from personal data, exercise its service and verify migration."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pilo.app import create_app
from pilo.store import Settings

ROOT = Path(__file__).resolve().parent.parent


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def check(*cmd, env=None):
    subprocess.run(cmd, cwd=ROOT, env=env, check=True, timeout=100)


async def create_fixture(folder, password):
    app = create_app(folder / "from-source/test.db")
    app.state.store.configure(Settings(nickname="小岛", ink_pose="阅读", allow_plan=True, semantic=False))
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8765", headers={"X-Pilo": "1"}, transport=httpx.ASGITransport(app=app)
    ) as source:
        data = await source.post("/api/stream", json={"message": "请记住，我的猫叫蓝莓。"})
        row = json.loads(data.raise_for_status().text.splitlines()[-1])["turn"]
        memo = {**row["meta"]["candidates"][0], "origin": row["id"]}
        (await source.post("/api/memories", json=memo)).raise_for_status()
        archive = (await source.post("/api/backup", json={"password": password})).raise_for_status().content
        return row, archive


def migration(client, folder):
    # The source lives in a second synthetic database and never uses the user's profile.
    password = secrets.token_urlsafe(30)
    row, archive = asyncio.run(create_fixture(folder, password))
    t = row["thread"]
    ticket = (
        client.post(
            "/api/restore/check", data={"password": password}, files={"file": ("move.pilo", archive)}
        )
        .raise_for_status()
        .json()
    )
    assert ticket["threads"] == ticket["memories"] == 1
    assert client.get("/api/threads").json() == []
    result = client.post("/api/restore", json={"ticket": ticket["ticket"]}).raise_for_status().json()
    assert (folder / "data/recovery" / result["recovery"]).is_file()
    settings = client.get("/api/settings").json()
    assert settings["nickname"] == "小岛" and settings["ink_pose"] == "阅读"
    assert not settings["allow_plan"] and not settings["cloud"]
    assert client.get("/api/memories").json()[0]["content"] == "我的猫叫蓝莓"
    assert client.get(f"/api/threads/{t}").json()["turns"][0]["answer"] == row["answer"]
    assert client.post("/api/restore", json={"ticket": ticket["ticket"]}).status_code == 409
    print("PASS  encrypted migration, thread, memory, settings, recovery copy, single-use preview")


def files(client):
    for fmt in ["docx", "xlsx", "pptx", "pdf", "eml", "ics"]:
        raw = (
            client.post(
                "/api/documents",
                json={
                    "title": "这周的书单",
                    "text": "咖啡和读书",
                    "format": fmt,
                    "start": "2027-04-08T15:00:00+08:00",
                },
            )
            .raise_for_status()
            .content
        )
        result = (
            client.post("/api/extract", files={"file": (f"sample.{fmt}", raw)}).raise_for_status().json()
        )
        assert "咖啡和读书" in result["text"], fmt
    print("PASS  created and re-read DOCX, XLSX, PPTX, PDF, EML, ICS")


def run(app, *, compact=False):
    exe = app / "Contents/MacOS/Pilo"
    runtime = app / "Contents/Resources/Runtime"
    packaged = runtime.is_dir()
    if app != ROOT / "Pilo.app" and not packaged:
        raise RuntimeError("No embedded runtime in this copy")
    cmd = [runtime / "PiloService"] if packaged else [ROOT / ".venv/bin/python", "-m", "pilo"]
    companion = (runtime / "_internal" if packaged else ROOT) / "build/PiloCompanion"
    check("codesign", "--verify", "--deep", "--strict", app)
    check("plutil", "-lint", app / "Contents/Info.plist", "desktop/CalendarInfo.plist")
    with TemporaryDirectory(prefix="pilo-mac-test-") as tmp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PILO_", "PYTHON", "VIRTUAL_ENV"))}
        env.update(
            PATH="/usr/bin:/bin:/usr/sbin:/sbin",
            PILO_DATA_DIR=str(Path(tmp) / "data"),
            PILO_PORT=str(free_port()),
        )
        check(exe, "--self-test", env=env)
        assert (Path(tmp) / "data/pilo.db").is_file()
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", int(env["PILO_PORT"]))) != 0
        port = env["PILO_PORT"] = str(free_port())
        url = f"http://127.0.0.1:{port}"
        with subprocess.Popen(cmd, cwd=tmp if packaged else ROOT, env=env) as service:
            try:
                with httpx.Client(
                    base_url=url, trust_env=False, timeout=15, headers={"X-Pilo": "1"}
                ) as client:
                    for _ in range(300):
                        if service.poll() is not None:
                            raise RuntimeError("The isolated service stopped unexpectedly")
                        try:
                            if client.get("/api/health").json().get("app") == "pilo.personal":
                                break
                        except httpx.HTTPError:
                            pass
                        time.sleep(0.1)
                    else:
                        raise RuntimeError("The isolated service did not become ready")
                    check(exe, "--self-test", "--check-workbench", env=env)
                    assert service.poll() is None
                    pet = subprocess.run(
                        [companion, url, "--self-test"],
                        env=env,
                        check=True,
                        timeout=25,
                        capture_output=True,
                        text=True,
                    )
                    assert "OK: desktop companion loaded" in pet.stdout, pet.stdout
                    assert client.get("/api/threads").json() == []
                    assert client.get("/api/tools").json()["vision"]
                    voice = client.get("/api/voice").raise_for_status().json()
                    assert len(voice["scenes"]) == 14
                    if compact:
                        assert packaged and voice["samples"] and voice["system"]
                        assert not voice["actor"] and not voice["neural"]
                        for line, engine in [("How was your day?", "bubble"), ("本机语音测试。", "system")]:
                            audio = client.post("/api/speak", json={"text": line}).raise_for_status()
                            assert audio.headers["x-pilo-voice"] == engine
                            assert audio.content.startswith(b"RIFF") and len(audio.content) > 2400
                        print("PASS  compact character samples and macOS speech")
                    elif packaged or voice["neural"]:
                        assert voice["neural"], "The offline voice pack is missing from the bundle"
                        if packaged:
                            assert voice["actor"] and voice["samples"]
                        audio = client.post(
                            "/api/speak", json={"text": "我是 Pilo。How was your day?"}, timeout=65
                        )
                        audio.raise_for_status()
                        assert audio.headers["x-pilo-voice"] == ("bubble" if voice["actor"] else "pilo")
                        assert audio.content.startswith(b"RIFF") and len(audio.content) > 48000
                        print("PASS  offline Pilo voice pack, bilingual WAV")
                        if voice["actor"]:
                            samples = set()
                            for key in ("bubble", "mochi", "pip", "original"):
                                take = client.post(
                                    "/api/speak",
                                    json={
                                        "text": "咦？云朵怎么会打喷嚏呀？嘿嘿，好痒！",
                                        "voice": key,
                                        "stream": True,
                                    },
                                    timeout=10,
                                ).raise_for_status()
                                assert take.headers["x-pilo-voice"] == key
                                assert take.content.startswith(b"RIFF") and len(take.content) > 24000
                                samples.add(take.content)
                            assert len(samples) == 4
                            print("PASS  four distinct character previews without a model round trip")
                            registers = set()
                            for tone in ("清亮", "中性", "温润"):
                                preview = client.post(
                                    "/api/speak",
                                    json={
                                        "text": "嘿，你回来啦！我是 Pilo。How was your day?",
                                        "voice": "bubble",
                                        "tone": tone,
                                        "stream": True,
                                    },
                                    timeout=10,
                                ).raise_for_status()
                                assert preview.headers["x-pilo-voice"] == "bubble"
                                assert preview.content.startswith(b"RIFF") and len(preview.content) > 48000
                                registers.add(preview.content)
                            assert len(registers) == 3
                            print("PASS  all three Bubble registers included")
                            stream = client.post(
                                "/api/speak",
                                json={"text": "嘿，咱们出去走两步吧。", "stream": True, "voice": "pip"},
                                timeout=50,
                            ).raise_for_status()
                            assert (
                                stream.headers.get("x-pilo-format") == "s16le-24000"
                                and stream.headers.get("x-pilo-voice") == "pip"
                                and len(stream.content) > 24000
                            )
                            print("PASS  offline cartoon character, live stream")
                    files(client)
                    migration(client, Path(tmp))
            finally:
                service.terminate()
                try:
                    service.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    service.kill()
    check("codesign", "--verify", "--deep", "--strict", app)
    print("PASS  cold and attached launch, companion, unchanged signatures, cleanup")


if __name__ == "__main__":
    run(
        Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "Pilo.app",
        compact="--compact" in sys.argv,
    )
