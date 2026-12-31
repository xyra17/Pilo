"""Single-user local store. All schema changes are additive for the original v0.1 DB."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SpeechMode = Literal["中文", "日常双语", "英语陪练"]
VoicePreset = Literal["bubble", "mochi", "pip", "original", "star", "cloud", "pine", "system"]
BubbleTone = Literal["清亮", "中性", "温润"]
Avatar = Literal[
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
    "ink",
    "cloud",
    "reading",
    "scarf",
    "glasses",
    "greeting",
    "sitting",
    "classic",
]


def now():
    return datetime.now(UTC)


def stamp(dt=None):
    return (dt or now()).astimezone(UTC).isoformat(timespec="microseconds")


def uid():
    return uuid.uuid4().hex


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def check(ok, detail="内容不存在或已删除", status=404):
    if not ok:
        raise HTTPException(status, detail)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Settings(Strict):
    nickname: str = Field("", max_length=40)
    about: str = Field("", max_length=1200)
    interests: str = Field("", max_length=500)
    values: str = Field("", max_length=500)
    role: str = Field("", max_length=120)
    avatar: Avatar = "ink"
    memory_layout: Literal["companion", "album", "letter"] = "companion"
    ink_pose: Literal["随场景", "招手", "阅读", "倾听"] = "随场景"
    expressive: bool = True
    tone: Literal["温柔", "坦率", "轻松", "理性"] = "温柔"
    detail: Literal["简短", "适中", "详细"] = "适中"
    style: str = Field("", max_length=800)
    background: Literal["晴空", "暮色", "月夜", "跟随系统"] = "晴空"
    # Empty model follows the host's default at runtime.
    model: str = Field("", max_length=128, pattern=r"^[\w./:-]*$")
    temperature: float = Field(0.55, ge=0, le=1.5)
    max_tokens: int = Field(1600, ge=256, le=8192)
    cloud: bool = False
    personalization: bool = True
    semantic: bool = True
    learning: bool = True
    proactive: bool = True
    nudge_goals: bool = True
    nudge_reflection: bool = True
    nudge_memories: bool = False
    nudge_decisions: bool = False
    quiet_start: str = Field("22:30", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str = Field("08:30", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    daily_limit: int = Field(2, ge=0, le=8)
    focus_until: str = ""
    # Keep the user's old macOS voice URI separate from Pilo's bilingual preset.
    voice: str = Field("", max_length=256)
    voice_preset: VoicePreset = "bubble"
    bubble_tone: BubbleTone = "中性"
    speech_mode: SpeechMode = "日常双语"
    speech_rate: float = Field(1, ge=0.5, le=2)
    speak: bool = False
    wake: str = Field("Pilo", min_length=1, max_length=12)
    allow_plan: bool = False
    plan_budget: int = Field(0, ge=0, le=1440)
    plan_rest: int = Field(0, ge=0, le=720)
    calendar_link: bool = False
    meeting_quiet: bool = False
    allow_tools: bool = True
    share_profile_cloud: bool = False

    @model_validator(mode="before")
    @classmethod
    def previous_voice_defaults(cls, data):
        if isinstance(data, dict) and "voice_preset" not in data and data.get("wake") == "小皮":
            return {**data, "wake": "Pilo"}
        return data

    def portrait(self, state="idle"):
        """Resolve a saved look without reading or sending any conversation text."""
        if self.avatar != "ink":
            return self.avatar
        if self.ink_pose == "阅读" or self.ink_pose == "随场景" and state in ("thinking", "working"):
            return "ink-read"
        if self.ink_pose == "倾听" or self.ink_pose == "随场景" and state == "listening":
            return "ink-listen"
        return "ink"

    @field_validator("focus_until")
    @classmethod
    def valid_until(cls, value):
        if value and not datetime.fromisoformat(value).tzinfo:
            raise ValueError("需要带时区的时间")
        return value


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS threads (
 id TEXT PRIMARY KEY,title TEXT NOT NULL,created TEXT NOT NULL,updated TEXT NOT NULL,
 pinned INTEGER NOT NULL DEFAULT 0,summary TEXT DEFAULT '',summary_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS turns (
 id TEXT PRIMARY KEY,thread TEXT NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
 question TEXT NOT NULL,answer TEXT NOT NULL,created TEXT NOT NULL,
 meta TEXT NOT NULL DEFAULT '{}',rating INTEGER DEFAULT 0,feedback TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS turns_history ON turns(thread,created);
CREATE INDEX IF NOT EXISTS turns_by_date ON turns(created);
CREATE TABLE IF NOT EXISTS memories (
 id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL,content TEXT NOT NULL, UNIQUE(scope,content));
CREATE TABLE IF NOT EXISTS vectors (
 memory INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
 model TEXT NOT NULL, vector TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,ref TEXT NOT NULL DEFAULT '',
 summary TEXT NOT NULL,at TEXT NOT NULL,extra TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS bytime ON events(at);
CREATE TABLE IF NOT EXISTS goals (
 id TEXT PRIMARY KEY,title TEXT NOT NULL,area TEXT NOT NULL,description TEXT NOT NULL,
 due TEXT NOT NULL,progress INTEGER NOT NULL,created TEXT NOT NULL,updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
 id TEXT PRIMARY KEY,title TEXT NOT NULL,due TEXT NOT NULL,period TEXT NOT NULL,kind TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'active',created TEXT NOT NULL,repeat_anchor INTEGER NOT NULL DEFAULT 0,
 fingerprint TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS notices (
 id TEXT PRIMARY KEY,kind TEXT NOT NULL,title TEXT NOT NULL,detail TEXT NOT NULL,created TEXT NOT NULL,
 read INTEGER NOT NULL DEFAULT 0,source TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS reviews (
 id TEXT PRIMARY KEY,period TEXT NOT NULL,start TEXT NOT NULL,end TEXT NOT NULL,created TEXT NOT NULL,
 body TEXT NOT NULL,evidence TEXT NOT NULL, UNIQUE(period,start,end));
CREATE TABLE IF NOT EXISTS skills (
 id TEXT PRIMARY KEY,name TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 0,
 current INTEGER NOT NULL DEFAULT 0,created TEXT NOT NULL,updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS versions (
 skill TEXT NOT NULL REFERENCES skills(id) ON DELETE CASCADE,version INTEGER NOT NULL,
 data TEXT NOT NULL,report TEXT,created TEXT NOT NULL,
 PRIMARY KEY(skill, version));
CREATE TABLE IF NOT EXISTS actions (
 id TEXT PRIMARY KEY,kind TEXT NOT NULL,payload TEXT NOT NULL,state TEXT NOT NULL,
 label TEXT NOT NULL,created TEXT NOT NULL,expires TEXT NOT NULL,result TEXT NOT NULL DEFAULT '',
 undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS usage (
 id INTEGER PRIMARY KEY AUTOINCREMENT,model TEXT NOT NULL,prompt INTEGER NOT NULL,
 completion INTEGER NOT NULL,created TEXT NOT NULL,cost REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS outcomes (
 event INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
 type TEXT NOT NULL,ref TEXT NOT NULL,at TEXT NOT NULL);
"""
COLUMNS = {
    "kind": "TEXT NOT NULL DEFAULT '偏好'",
    "source": "TEXT NOT NULL DEFAULT '手动填写'",
    "created": "TEXT NOT NULL DEFAULT ''",
    "updated": "TEXT NOT NULL DEFAULT ''",
    "expires": "TEXT",
    "rev": "INTEGER NOT NULL DEFAULT 1",
    "enabled": "INTEGER NOT NULL DEFAULT 1",
    "subject": "TEXT NOT NULL DEFAULT ''",
    "occurred": "TEXT NOT NULL DEFAULT ''",
    "last_used": "TEXT",
    "supersedes": "INTEGER",
    "origin": "TEXT NOT NULL DEFAULT ''",
}


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        self.path.chmod(0o600)
        with self.db() as db:
            db.executescript(SCHEMA)
            keys = {r["name"] for r in db.execute("PRAGMA table_info(memories)")}
            for name, spec in COLUMNS.items():
                if name not in keys:
                    db.execute(f"ALTER TABLE memories ADD COLUMN {name} {spec}")
            db.execute("UPDATE memories SET updated=?,created=? WHERE created=''", (stamp(), stamp()))
            db.execute(
                "UPDATE actions SET state='unknown',result='上次操作中断，请核对实际结果。' WHERE state='running'"
            )
            db.execute("PRAGMA user_version=2")

    @contextmanager
    def db(self, write=False):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            with conn:
                yield conn
        finally:
            conn.close()

    def rows(self, sql, *params):
        with self.db() as db:
            return [dict(r) for r in db.execute(sql, params)]

    def row(self, sql, *params):
        with self.db() as db:
            r = db.execute(sql, params).fetchone()
            return dict(r) if r else None

    def run(self, sql, *params):
        with self.db(write=True) as db:
            return db.execute(sql, params).rowcount

    def settings(self):
        row = self.row("SELECT data FROM settings WHERE id=1")
        return Settings.model_validate_json(row["data"]) if row else Settings()

    def configure(self, settings: Settings):
        self.run("INSERT OR REPLACE INTO settings VALUES(1,?)", settings.model_dump_json())

    def note(self, kind, ref, summary, extra=None, db=None):
        sql = "INSERT INTO events(kind,ref,summary,at,extra) VALUES(?,?,?,?,?)"
        args = (kind, str(ref), summary, stamp(), encode(extra or {}))
        if db is not None:
            db.execute(sql, args)
        else:
            self.run(sql, *args)

    def normalize(self, limit=500):
        # Exclude handled events before LIMIT, including when timestamps tie.
        with self.db(write=True) as db:
            return db.execute(
                """INSERT OR IGNORE INTO outcomes(event,type,ref,at)
            SELECT e.id,e.kind,e.ref,e.at FROM events e
            WHERE e.kind IN ('反馈','拒绝','采纳','完成','撤销','技能运行')
            AND NOT EXISTS(SELECT 1 FROM outcomes o WHERE o.event=e.id)
            ORDER BY e.id LIMIT ?""",
                (limit,),
            ).rowcount

    def usage(self, model, prompt, completion, cost=0):
        self.run(
            "INSERT INTO usage(model,prompt,completion,created,cost) VALUES(?,?,?,?,?)",
            model,
            prompt,
            completion,
            stamp(),
            cost,
        )

    def threads(self, q=""):
        fields = """t.id,t.title,t.created,t.updated,t.pinned,
            (SELECT count(*) FROM turns WHERE thread=t.id) AS count"""
        order = " ORDER BY t.pinned DESC,t.updated DESC"
        if not q:
            return self.rows(f"SELECT {fields} FROM threads t" + order)
        # Only return an identifier, never a second copy of the matched private text.
        # A title-only match still opens at the latest message.
        return self.rows(
            f"""SELECT {fields}, (SELECT id FROM turns WHERE thread=t.id
                AND (instr(lower(question),lower(?1)) OR instr(lower(answer),lower(?1)))
                ORDER BY created DESC LIMIT 1) AS match_turn
            FROM threads t WHERE instr(lower(t.title),lower(?1)) OR match_turn IS NOT NULL"""
            + order,
            q,
        )

    def turns(self, key, limit=1000):
        rows = self.rows("SELECT * FROM turns WHERE thread=? ORDER BY created DESC LIMIT ?", key, limit)
        return [dict(r, meta=json.loads(r["meta"])) for r in reversed(rows)]

    def add_turn(self, thread, tid, question, answer, meta, replace=None):
        t = stamp()
        with self.db(write=True) as db:
            if replace:
                previous = db.execute(
                    "SELECT id FROM turns WHERE thread=? ORDER BY created DESC LIMIT 1", (thread,)
                ).fetchone()
                check(previous and previous["id"] == replace, "只能重新生成最新一条回答", 409)
                db.execute("DELETE FROM turns WHERE id=?", (replace,))
                db.execute("DELETE FROM events WHERE ref=?", (replace,))
                db.execute("UPDATE memories SET origin=? WHERE origin=?", (tid, replace))
                db.execute(
                    "DELETE FROM reviews WHERE EXISTS(SELECT 1 FROM json_each(reviews.evidence) WHERE value=?)",
                    (thread,),
                )
            db.execute(
                "INSERT INTO threads(id,title,created,updated) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated",
                (thread, question.strip().splitlines()[0][:34], t, t),
            )
            db.execute(
                "INSERT INTO turns(id,thread,question,answer,created,meta) VALUES(?,?,?,?,?,?)",
                (tid, thread, question, answer, t, encode(meta)),
            )
            # Rolling, verbatim excerpts avoid fabricating facts or mixing accounts.
            if not replace:
                row = db.execute(
                    "SELECT question,json_extract(meta,'$.practice_scene') AS practice FROM turns WHERE thread=? ORDER BY created DESC LIMIT 1 OFFSET 12",
                    (thread,),
                ).fetchone()
                if row and row["practice"] is None:
                    from .memory import NEVER, SENSITIVE

                    part = row["question"]
                    if not (SENSITIVE.search(part) or NEVER.search(part)):
                        old = db.execute("SELECT summary FROM threads WHERE id=?", (thread,)).fetchone()[
                            "summary"
                        ]
                        excerpts = json.loads(old) if old else []
                        excerpts.append(part[:150] + ("…" if len(part) > 150 else ""))
                        db.execute(
                            "UPDATE threads SET summary=?,summary_count=summary_count+1 WHERE id=?",
                            (encode(excerpts[-8:]), thread),
                        )

    def remove_thread(self, key):
        with self.db(write=True) as db:
            db.execute(
                "DELETE FROM events WHERE ref IN (SELECT id FROM turns WHERE thread=?) OR ref=?", (key, key)
            )
            db.execute(
                "UPDATE memories SET source='已删除的对话',origin='' WHERE origin IN (SELECT id FROM turns WHERE thread=?)",
                (key,),
            )
            check(db.execute("DELETE FROM threads WHERE id=?", (key,)).rowcount)
            db.execute(
                "DELETE FROM reviews WHERE EXISTS(SELECT 1 FROM json_each(reviews.evidence) WHERE value=?)",
                (key,),
            )

    def activity(self):
        return self.rows("SELECT * FROM events ORDER BY id DESC LIMIT 150")


def data_path():
    return Path(os.getenv("PILO_DATA_DIR", Path(__file__).resolve().parent.parent / ".data")) / "pilo.db"
