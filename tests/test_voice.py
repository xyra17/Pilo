import hashlib
import io
import json
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import ask

from pilo import actor, documents, growth, speech
from pilo.persona.language import SCENES, cues
from pilo.speech import Speak
from pilo.store import Settings

PRACTICE = {"speech_mode": "英语陪练", "practice_scene": 0, "spoken": True}


def test_settings_are_backwards_compatible_and_silent_by_default(client, db):
    db.run(
        "INSERT OR REPLACE INTO settings VALUES(1,?)",
        json.dumps({"voice": "old-local-URI", "wake": "朋友"}),
    )
    cfg = client.get("/api/settings").json()
    assert cfg["voice"] == "old-local-URI" and cfg["wake"] == "朋友"
    assert cfg["voice_preset"] == "bubble"
    assert cfg["bubble_tone"] == "中性"
    assert Settings.model_validate({"voice": "legacy", "wake": "小皮"}).wake == "Pilo"
    assert Settings.model_validate({"voice_preset": "pine", "wake": "小皮"}).wake == "小皮"
    assert not cfg["speak"] and cfg["speech_mode"] == "日常双语"
    assert Settings().wake == "Pilo"
    for mode in ("中文", "日常双语", "英语陪练"):
        updated = client.patch("/api/settings", json={"voice_preset": "star", "speech_mode": mode})
        assert updated.json()["voice"] == "old-local-URI"
        assert updated.json()["speech_mode"] == db.settings().speech_mode == mode
    assert client.patch("/api/settings", json={"speech_mode": "REMOTE"}).status_code == 422
    assert client.patch("/api/settings", json={"bubble_tone": "../lines"}).status_code == 422


def test_voice_api_and_request_limits(client, monkeypatch):
    monkeypatch.setattr(speech, "available", lambda: True)
    status = client.get("/api/voice").json()
    assert len(status["scenes"]) == len(SCENES) == 14
    assert status["neural"] and all(
        r["line"].endswith("?") and len(r["line"].split()) <= 10 and r["meaning"] for r in status["scenes"]
    )
    for bad in (
        {"text": " "},
        {"text": "👍"},
        {"text": "hi", "rate": 3},
        {"text": "hello", "voice": "--file"},
    ):
        assert client.post("/api/speak", json=bad).status_code == 422
    assert client.post("/api/speak", json={"text": "a" * 501}).status_code == 413
    assert client.post("/api/speak", json={"text": "hi." + " 好。" * 25}).status_code == 413
    assert client.post("/api/speak", headers={"X-Pilo": ""}, json={"text": "Hi!"}).status_code == 403
    assert (
        client.post(
            "/api/stream", json={"message": "Hi", "practice_scene": 14, "speech_mode": "英语陪练"}
        ).status_code
        == 422
    )
    assert client.post("/api/stream", json={"message": "Hi", "practice_scene": 1}).status_code == 422


@pytest.mark.parametrize(("language", "parameter"), [("auto", None), ("zh", "zh"), ("en", "en")])
def test_dictation_passes_supported_languages_to_offline_worker(client, monkeypatch, language, parameter):
    seen = []

    def run(cmd, **kwargs):
        if "--worker" in cmd:
            root = Path(cmd[-1])
            seen.append(root)
            job = json.loads((root / "request.json").read_text())
            assert job["language"] == parameter
            assert job["initial_prompt"] == ""
            (root / "transcript.txt").write_text("I'd like a latte, please.")
        else:
            assert kwargs["input"] == b"RIFFsample" and "pipe:0" in cmd
            Path(cmd[-1]).write_bytes(b"RIFFdata")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(documents, "asr_available", lambda: True)
    monkeypatch.setattr(documents.subprocess, "run", run)
    response = client.post(
        "/api/transcribe",
        files={"file": ("sample.wav", b"RIFFsample")},
        data={} if language == "auto" else {"language": language},
    )
    assert response.json() == {"text": "I'd like a latte, please."}
    assert len(seen) == 1 and not seen[0].exists()
    assert (
        client.post(
            "/api/transcribe", files={"file": ("sample.wav", b"RIFFsample")}, data={"language": "xx"}
        ).status_code
        == 422
    )
    assert client.get("/api/threads").json() == []


def test_playback_boundaries_name_and_speed():
    assert list(speech.sentences(speech.clean("嗨，我是Pilo。How was your day?\nI'm fine!"))) == [
        "嗨,我是 Pilo。",
        "How was your day?",
        "I'm fine!",
    ]
    assert list(speech.system_runs(speech.clean("我是Pilo。今天好！"))) == [
        ("Tingting", "我是"),
        ("Samantha", "Pilo"),
        ("Tingting", "。今天好!"),
    ]
    assert "Pilo" in speech.clean("我是pilo！")
    assert "[" not in speech.clean("[[volm 2]]hello")
    assert "example.org" not in speech.clean("查看 https://example.org/test")
    text = "take a break " * 100
    phrases = list(speech.sentences(text))
    assert max(map(len, phrases)) <= 180 and " ".join(phrases) == text.strip()
    neutral = Speak(text="好呀")
    assert speech.speed(neutral, "How are you?", 1) < speech.speed(neutral, "怎么样", 1)
    assert speech.speed(Speak(text="嘿", mood="倾听"), "你好", 1) < speech.speed(neutral, "你好", 1)
    assert speech.speed(Speak(text="嘿", mood="雀跃"), "你好", 1) > speech.speed(neutral, "你好", 1)
    assert speech.speed(Speak(text="Hi", rate=0.5), "Hi", 0.8) == 0.5


def test_bad_pack_cannot_reach_native_loader(tmp_path):
    assert not speech.verified(tmp_path / "missing")
    (tmp_path / "pilo.json").write_text(json.dumps({"styles": speech.STYLES, "sha256": {}}))
    (tmp_path / "voices.bin").write_bytes(b"short")
    assert not speech.verified(tmp_path)


def test_no_neural_pack_uses_local_system_only(client, monkeypatch):
    monkeypatch.setattr(speech, "available", lambda: False)
    monkeypatch.setattr(actor, "runtime_ready", lambda: False)
    monkeypatch.setattr(speech, "mac", lambda body, parts: [bytes([1, 0]) * 1000 for _ in parts])
    res = client.post("/api/speak", json={"text": "你好。Hi!"})
    assert res.headers["x-pilo-voice"] == "system"
    assert res.headers["cache-control"] == "no-store"
    with wave.open(io.BytesIO(res.content), "rb") as sound:
        assert sound.getframerate() == 24000 and sound.getnframes() > 2000


def test_same_english_name_and_language_prompts(client, llm):
    ask(client, "请用中文介绍一下你自己", temporary=True, spoken=True)
    system = llm[0][0][0]["content"]
    assert "我是 Pilo" in system and "语音聊天" in system and "日常双语" in system
    ask(client, "How was your day?", temporary=True)
    assert "A1–A2" in llm[-1][0][0]["content"]
    assert "仅用简体中文" in cues("今天只说中文", "英语陪练", "平静", "自动")
    assert "停止英语练习" in cues("不练了", "英语陪练", "平静", "自动")
    assert "暂停外语练习" in cues("我今天很难过", "英语陪练", "倾听", "自动")
    assert cues("帮我写周报", "英语陪练", "专注", "自动", spoken=True) == ""
    assert "翻译" in cues("hello", "中文", "平静", "自动")


def test_role_play_has_no_side_effects_and_does_not_color_following_chat(client, db, llm):
    db.configure(Settings(nickname="资料里的姓名", semantic=False))
    before = ask(client, "今早我去海边散步")
    thread = before["thread"]
    rehearsal = ask(client, "记住，以后我喝拿铁", thread=thread, **PRACTICE)
    meta = rehearsal["meta"]
    assert meta["practice_scene"] == 0 and meta["candidates"] == [] and meta["used"] == []
    guide = llm[-1][0][0]["content"]
    assert "What would you like to drink?" in guide and "资料里的姓名" not in guide
    assert len(llm[-1][0]) == 2
    action = ask(client, "明天九点提醒我买咖啡", thread=thread, **PRACTICE)
    assert not action["meta"]["action"] and not action["meta"]["reminder"]
    assert llm[-1][0][1]["content"] == rehearsal["question"]
    ask(client, "I like walking.", thread=thread, **{**PRACTICE, "practice_scene": 1})
    assert len(llm[-1][0]) == 2
    regular = ask(client, "还记得早晨的话题吗", thread=thread)
    assert regular["meta"]["context_turns"] == 1 and llm[-1][0][1]["content"] == before["question"]
    assert len(db.turns(thread)) == 5 and growth.summarize(db, "日", persist=False)["turns"] == 2
    for n in range(13):
        db.add_turn(thread, f"append{n}", f"正常话题{n}", "收到", {})
    summary = db.row("SELECT summary FROM threads WHERE id=?", thread)["summary"]
    assert "拿铁" not in summary and "买咖啡" not in summary


def test_practice_in_temporary_context_is_separate(client, llm):
    history = [
        {"question": "家里的事", "answer": "收到"},
        {"question": "A latte, please.", "answer": "What size?", "practice_scene": 0},
    ]
    result = ask(client, "Small, please.", temporary=True, history=history, **PRACTICE)
    assert result["thread"] is None and result["meta"]["context_turns"] == 1
    assert llm[-1][0][1]["content"] == "A latte, please."
    assert not client.get("/api/threads").json()


def test_selected_outfits_and_prepared_lines_are_in_sync(client, db):
    from typing import get_args

    from pilo.store import Avatar

    root = Path(__file__).resolve().parents[1]
    wardrobe = json.loads((root / "web/src/wardrobe.json").read_text())
    confirmed = {
        "cafe",
        "cat",
        "sprout",
        "baker",
        "snow",
        "artist",
        "post",
        "berry",
        "whale",
        "firefly",
        "sleuth",
        "bamboo",
        "photo",
        "fox",
        "music",
        "kite",
    }
    assert set(wardrobe) == set(get_args(Avatar))
    assert {k for k, v in wardrobe.items() if v["collection"] != "经典"} == confirmed
    assert len(wardrobe) == 24
    assert {
        name: sum(v["collection"] == name for v in wardrobe.values())
        for name in ("云上日常", "奇妙冒险", "经典")
    } == {"云上日常": 8, "奇妙冒险": 8, "经典": 8}
    for key, entry in wardrobe.items():
        asset = "cloud.svg" if key == "classic" else f"pilo-{key}.webp"
        assert (root / "web/public/art" / asset).is_file()
        clip = actor.prepared(speech.clean(entry["desc"]))
        assert clip and clip.stem == key
        cfg = client.patch("/api/settings", json={"avatar": key})
        assert cfg.status_code == 200
        assert db.settings().portrait("thinking") == ("ink-read" if key == "ink" else key)
        assert client.get("/api/desktop/state").json()["avatar"] == key
    for key in ("orbit", "dragon", "rain", "luna", "wish", "crane"):
        assert client.patch("/api/settings", json={"avatar": key}).status_code == 422
        assert not (root / "web/public/art" / f"pilo-{key}.webp").exists()
    assert client.get("/api/threads").json() == []


def test_actor_script_plays_without_warming_or_caching_chat(client, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Fixed lines should never invoke the model")

    monkeypatch.setattr(actor, "perform", unexpected)
    bank = json.loads((actor.ASSETS / "lines.json").read_text())
    assert set(bank) == {x.stem for x in (actor.ASSETS / "lines").glob("*.wav")}
    assert len(bank) == 59
    for key, phrase in bank.items():
        sound = actor.prepared(speech.clean(phrase))
        assert sound and sound.stem == key
        pcm = actor.read_clip(sound)
        assert len(pcm) > 16000 and any(pcm)
    for _, question, _, example in SCENES:
        assert actor.prepared(question) and actor.prepared(example)
    assert actor.prepared("a line that is not in the script") is None
    assert actor.prepared("../bubble.wav") is None
    res = client.post(
        "/api/speak", json={"text": "嘿，你回来啦！ 我是 Pilo。\nHow was your day?", "stream": True}
    )
    assert res.content == (actor.ASSETS / "lines/hello.wav").read_bytes()
    assert res.headers["x-pilo-voice"] == "bubble" and res.headers["cache-control"] == "no-store"
    assert client.get("/api/threads").json() == []


@pytest.mark.parametrize("voice", actor.CAST)
def test_complete_character_banks_are_isolated_and_portable(client, db, monkeypatch, voice):
    from pilo.actor_worker import verify

    monkeypatch.setattr(actor, "runtime_ready", lambda: False)
    meta = json.loads((actor.ASSETS / f"{voice}.json").read_text())
    verify(actor.ASSETS / f"{voice}.wav", meta["sha256"])
    bank = json.loads((actor.ASSETS / "lines.json").read_text())
    folder = actor.ASSETS / ("lines" if voice == "bubble" else voice)
    assert set(bank) == {x.stem for x in folder.glob("*.wav")}
    for key, phrase in bank.items():
        clip = actor.prepared(speech.clean(phrase), voice)
        assert clip == folder / f"{key}.wav"
        assert len(actor.read_clip(clip)) > 16000
        assert (
            len({hashlib.sha256(actor.prepared(phrase, v).read_bytes()).digest() for v in actor.CAST}) == 4
        )
    assert client.patch("/api/settings", json={"voice_preset": voice}).status_code == 200
    assert db.settings().voice_preset == voice
    for key in ("hello", "tap", "rest", "english", "photo", "ask02", "reply06"):
        r = client.post("/api/speak", json={"voice": voice, "text": bank[key], "stream": True})
        assert r.status_code == 200 and r.headers["x-pilo-voice"] == voice
        assert r.content == (folder / f"{key}.wav").read_bytes()
    assert actor.prepared(bank["hello"], "../lines") is None
    assert client.post("/api/speak", json={"text": bank["hello"], "voice": "../lines"}).status_code == 422
    assert client.get("/api/threads").json() == []


@pytest.mark.parametrize("voice", ["bubble", "mochi", "pip"])
def test_character_audio_has_no_chunk_seams_or_added_time(voice):
    np = pytest.importorskip("numpy")
    from pilo.character import Character, finish

    source = np.random.default_rng(256).normal(0, 0.18, 24173).astype("f4")
    full = Character(voice).push(source, final=True)
    live = Character(voice)
    chunks = [live.push(s) for s in np.split(source, [1, 7, 192, 501, 1999, 4000, 4003, 14000, 23009])]
    out = np.concatenate([*chunks, live.push([], final=True)])
    assert len(out) == len(source) and np.isfinite(out).all()
    np.testing.assert_allclose(out, full, atol=1e-6)
    assert not np.allclose(out, source)
    samples = np.frombuffer(finish(out), "<i2")
    assert 10000 < np.abs(samples).max() < 32767
    assert not Character(voice).push(np.zeros(500), final=True).any()


@pytest.mark.parametrize("tone", ["清亮", "中性", "温润"])
def test_bubble_tone_keeps_rhythm_and_words_across_live_speech_and_clips(client, tone, monkeypatch):
    np = pytest.importorskip("numpy")
    from pilo.character import BUBBLE, Character

    assert set(BUBBLE) == set(actor.BUBBLE_BANKS)
    assert client.patch("/api/settings", json={"bubble_tone": tone}).json()["bubble_tone"] == tone
    bank = json.loads((actor.ASSETS / "lines.json").read_text())
    folder = actor.ASSETS / actor.BUBBLE_BANKS[tone]
    assert set(bank) == {p.stem for p in folder.glob("*.wav")}
    for key, phrase in bank.items():
        clip = actor.prepared(phrase, "bubble", tone)
        assert clip == folder / f"{key}.wav"
        # Tuning may move the trim boundary slightly, but must not slow down the line.
        assert (
            abs(len(actor.read_clip(clip)) - len(actor.read_clip(actor.prepared(phrase)))) < actor.HZ // 4
        )
    r = client.post("/api/speak", json={"text": bank["hello"], "tone": tone, "stream": True})
    assert r.content == (folder / "hello.wav").read_bytes()
    assert r.headers["x-pilo-voice"] == "bubble"
    assert actor.prepared(bank["hello"], "bubble", "../lines") is None
    assert client.post("/api/speak", json={"text": "hi", "tone": "unknown"}).status_code == 422
    assert actor.prepared(bank["hello"], "mochi", tone) == actor.ASSETS / "mochi/hello.wav"
    source = (np.sin(np.arange(actor.HZ + 137) * 2 * np.pi * 440 / actor.HZ) * 0.45).astype("f4")
    live = Character("bubble", tone)
    result = np.concatenate(
        [*(live.push(s) for s in np.array_split(source, 47)), live.push([], final=True)]
    )
    assert len(result) == len(source)
    np.testing.assert_allclose(result, Character("bubble", tone).push(source, final=True), atol=1e-6)
    actual = np.argmax(np.abs(np.fft.rfft(result))) * actor.HZ / len(result)
    assert actual == pytest.approx(440 * BUBBLE[tone][0], abs=2)
    monkeypatch.setattr(actor, "runtime_ready", lambda: True)

    def sample(text, *, voice, stream, tone):
        assert text == "呀,你找到我的眼镜啦!" and voice == "bubble" and stream
        yield tone.encode("utf-8")

    monkeypatch.setattr(actor, "perform", sample)
    response = client.post(
        "/api/speak", json={"text": "呀，你找到我的眼镜啦！", "tone": tone, "stream": True}
    )
    assert response.content == tone.encode("utf-8")


def test_actor_tempo_changes_duration_without_transposing():
    np = pytest.importorskip("numpy")
    source = np.arange(actor.HZ * 2)
    pcm = (12000 * np.sin(source * 2 * np.pi * 240 / actor.HZ)).astype("<i2").tobytes()
    assert actor.tempo(pcm, 1) == pcm
    for rate in (0.5, 0.8, 1.25, 2):
        x = np.frombuffer(actor.tempo(pcm, rate), dtype="<i2")
        assert len(x) == round(len(source) / rate)
        freq = np.abs(np.fft.rfft(x)).argmax() * actor.HZ / len(x)
        assert freq == pytest.approx(240, abs=2)


def test_live_voice_is_opt_in_and_supports_cancel(client, monkeypatch):
    from pilo.actor_worker import parameters

    assert parameters("我是 Pilo，欢迎回来。")[:2] == ("我是 Pylo，欢迎回来。", "chinese")
    assert parameters("Pilo flies a pilot's kite.")[:2] == ("Pylo flies a pilot's kite.", "english")
    monkeypatch.setattr(actor, "runtime_ready", lambda: True)
    closed = []

    def sample(text, *, stream, voice, tone):
        assert stream and voice == "mochi" and tone == "中性" and text == "临时句子。 How are you?"
        try:
            yield b"\x02\x03" * 8000
            yield b"\x01\x04" * 4500
        finally:
            closed.append(True)

    monkeypatch.setattr(actor, "perform", sample)
    text = "临时句子。\nHow are you?"
    res = client.post("/api/speak", json={"stream": True, "text": text, "mood": "倾听", "voice": "mochi"})
    assert res.headers["x-pilo-voice"] == "mochi"
    assert res.status_code == 200 and len(res.content) == 25000 and closed == [True]
    assert res.headers["x-pilo-format"] == "s16le-24000" and float(res.headers["x-pilo-tempo"]) < 1
    assert res.headers["cache-control"] == "no-store"
    assert speech.streaming(Speak(text=text)) is None
    assert speech.streaming(Speak(stream=True, text=text, rate=0.8)) is None
    assert client.post("/api/speak", json={"text": text, "ref_audio": "/tmp/file.wav"}).status_code == 422
    assert client.post("/api/voice/warm", headers={"X-Pilo": ""}).status_code == 403
    assert client.get("/api/threads").json() == []


def test_broken_animation_worker_falls_back_without_losing_voice_choice(client, monkeypatch):
    monkeypatch.setattr(actor, "runtime_ready", lambda: True)

    def fail(*args, **kwargs):
        raise OSError("interrupted")
        yield

    monkeypatch.setattr(actor, "perform", fail)
    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "neural", lambda body, parts: [b"\x01\0" * 2500])
    for stream in (False, True):
        res = client.post("/api/speak", json={"text": "即时生成的回答。", "stream": stream})
        assert res.headers["x-pilo-voice"] == "pilo" and res.content.startswith(b"RIFF")
    assert client.get("/api/settings").json()["voice_preset"] == "bubble"
