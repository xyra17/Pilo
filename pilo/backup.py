"""Portable, passphrase-encrypted snapshots. Restores import data only, never SQL or executable files."""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
import zlib
from datetime import date, datetime
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import APIRouter, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, SecretStr

from .store import Settings, Store, Strict, check, encode, now, stamp, uid

HEADER = b"PILO-SNAPSHOT\x00\x02"
TABLES = (
    "settings",
    "threads",
    "turns",
    "memories",
    "events",
    "goals",
    "reminders",
    "notices",
    "reviews",
    "skills",
    "versions",
    "actions",
    "usage",
    "outcomes",
)
LIMIT = 46 * 1024 * 1024
MAX_PLAIN = 160 * 1024 * 1024
JSON_FIELDS = {
    "settings": ["data"],
    "turns": ["meta"],
    "events": ["extra"],
    "reviews": ["body", "evidence"],
    "versions": ["data", "report"],
    "actions": ["payload"],
}


class Key(BaseModel):
    password: SecretStr = Field(min_length=10, max_length=256)


class Restore(Strict):
    ticket: str = Field(pattern="^[a-f0-9]{32}$")


def snapshot(db):
    tables = {table: [dict(r) for r in db.execute(f'SELECT * FROM "{table}"')] for table in TABLES}
    return {"format": "pilo-portable", "version": 2, "created": stamp(), "tables": tables}


def derive(password, salt):
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode("utf-8"))


def seal(data, password):
    salt = os.urandom(16)
    nonce = os.urandom(12)
    raw = encode(data).encode("utf-8")
    check(len(raw) <= MAX_PLAIN, "记录体积较大，请先导出部分内容并整理操作历史。", 413)
    result = (
        HEADER + salt + nonce + AESGCM(derive(password, salt)).encrypt(nonce, zlib.compress(raw), HEADER)
    )
    check(len(result) <= LIMIT, "备份超出本机恢复容量，请先按对话导出并整理记录。", 413)
    return result


def unpack(content, password):
    check(content.startswith(HEADER) and len(content) < LIMIT + 1, "文件格式或版本不匹配", 422)
    payload = content[len(HEADER) :]
    salt, nonce = payload[:16], payload[16:28]
    try:
        zipped = AESGCM(derive(password, salt)).decrypt(nonce, payload[28:], HEADER)
        inflater = zlib.decompressobj()
        raw = inflater.decompress(zipped, MAX_PLAIN + 1)
        if len(raw) > MAX_PLAIN or not inflater.eof:
            raise ValueError("invalid size")
        d = json.loads(raw)
        if d["format"] != "pilo-portable" or d["version"] != 2 or set(d["tables"]) != set(TABLES):
            raise ValueError("unexpected schema")
        return d
    except Exception:
        raise HTTPException(422, "未能解密。请核对口令，确认文件完整、版本受支持。") from None


def instant(value):
    parsed = datetime.fromisoformat(value)
    if not parsed.tzinfo or not 1 < parsed.year < 9999:
        raise ValueError("invalid local timestamp")
    return parsed


def validate_row(table, row):
    """Reject readable but unusable snapshots before touching the active database."""
    for key in ("at", "created", "updated", "expires", "last_used"):
        if row.get(key):
            instant(row[key])
    if table == "threads":
        excerpt = json.loads(row["summary"] or "[]")
        if (
            not isinstance(excerpt, list)
            or len(excerpt) > 8
            or any(not isinstance(v, str) or len(v) > 151 for v in excerpt)
        ):
            raise ValueError("invalid thread excerpts")
    elif table == "turns":
        meta = json.loads(row["meta"])
        if not isinstance(meta, dict) or any(
            not isinstance(meta.get(k), list) for k in ("used", "files", "candidates")
        ):
            raise ValueError("incomplete conversation")
        usage = meta.get("usage")
        if not isinstance(usage, dict) or any(
            not isinstance(usage.get(k), (float, int)) or usage[k] < 0
            for k in ("input", "output", "seconds")
        ):
            raise ValueError("invalid usage")
        if not all(isinstance(meta.get(k), str) for k in ("model", "mode", "mood")) or row[
            "rating"
        ] not in (0, 1, -1):
            raise ValueError("invalid chat attributes")
        if not all(isinstance(v, dict) and v.get("content") and v.get("scope") for v in meta["candidates"]):
            raise ValueError("invalid suggestions")
        for proposed in meta["candidates"]:
            if proposed.get("expires"):
                instant(proposed["expires"])
    elif table == "memories":
        if row["occurred"]:
            date.fromisoformat(row["occurred"])
        if row["rev"] < 1 or row["enabled"] not in (0, 1):
            raise ValueError("invalid memory revision")
    elif table == "goals":
        if row["due"]:
            date.fromisoformat(row["due"])
        if not 0 <= row["progress"] <= 100:
            raise ValueError("invalid goal progress")
    elif table == "reminders":
        instant(row["due"])
        if row["state"] not in ("done", "active", "paused") or row["period"] not in (
            "一次",
            "每天",
            "工作日",
            "每周",
            "每月",
            "每年",
        ):
            raise ValueError("invalid reminder")
        if not 0 <= row["repeat_anchor"] <= 31:
            raise ValueError("invalid day of month")
    elif table == "reviews":
        if row["period"] not in ("日", "周", "月", "年") or instant(row["end"]) <= instant(row["start"]):
            raise ValueError("invalid review window")
        body = json.loads(row["body"])
        if (
            not isinstance(json.loads(row["evidence"]), list)
            or not isinstance(body, dict)
            or not body.get("next")
        ):
            raise ValueError("invalid review")
        if any(not isinstance(body.get(k), list) for k in ("lines", "moments", "corrections")):
            raise ValueError("invalid recap")
    elif table == "versions":
        from .growth import Recipe

        Recipe.model_validate_json(row["data"])
        if row["report"]:
            report = json.loads(row["report"])
            if not isinstance(report.get("passed"), bool) or not isinstance(report.get("cases"), list):
                raise ValueError("invalid evaluation")
    elif table == "actions":
        from .actions import TOOLS

        if row["kind"] not in TOOLS or not isinstance(json.loads(row["payload"]), dict):
            raise ValueError("invalid preview")
        if row["result"].startswith("{") and not isinstance(json.loads(row["result"]), dict):
            raise ValueError("invalid result")


def check_links(db):
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("dangling reference")
    if db.execute("""SELECT 1 FROM skills s LEFT JOIN versions v
        ON s.id=v.skill AND s.current=v.version WHERE (s.current>0 AND v.version IS NULL)
        OR (s.active AND (s.current<1 OR coalesce(json_extract(v.report,'$.passed'),0)<>1))
        OR NOT EXISTS (SELECT 1 FROM versions vv WHERE vv.skill=s.id) LIMIT 1""").fetchone():
        raise ValueError("invalid active skill")
    # This is a logical graph, not a foreign key: legacy records do not have a parent.
    parent = {r[0]: r[1] for r in db.execute("SELECT id,supersedes FROM memories")}
    done = set()
    for start in tuple(parent):
        key = start
        path = set()
        while key is not None and key not in done:
            if key in path or key not in parent:
                raise ValueError("invalid memory lineage")
            path.add(key)
            key = parent[key]
        done.update(path)
    if db.execute("""SELECT 1 FROM memories m WHERE m.origin<>''
        AND NOT EXISTS (SELECT 1 FROM turns t WHERE t.id=m.origin) LIMIT 1""").fetchone():
        raise ValueError("missing memory source")


def replace(db, data):
    """Reconstruct known rows in one transaction with all references checked."""
    instant(data["created"])
    for table in reversed(TABLES):
        db.execute(f'DELETE FROM "{table}"')
    db.execute("DELETE FROM vectors")
    for table in TABLES:
        columns = [r["name"] for r in db.execute(f'PRAGMA table_info("{table}")')]
        sql = (
            f'INSERT INTO "{table}" ('
            + ",".join(columns)
            + ") VALUES("
            + ",".join("?" for _ in columns)
            + ")"
        )
        for original in data["tables"][table]:
            if set(original) != set(columns):
                raise ValueError("invalid fields")
            row = original.copy()
            for field in JSON_FIELDS.get(table, []):
                if row[field] is not None:
                    json.loads(row[field])
            validate_row(table, row)
            if table == "settings":
                cfg = Settings.model_validate_json(row["data"])
                # A restore is never permission to reconnect accounts or upload context.
                cfg.cloud = False
                cfg.share_profile_cloud = False
                cfg.allow_plan = False
                cfg.calendar_link = False
                cfg.meeting_quiet = False
                if cfg.model.startswith("cloud:"):
                    cfg.model = ""
                row["data"] = cfg.model_dump_json()
            if table == "actions" and row["state"] in ("pending", "running"):
                row["state"] = "expired" if row["state"] == "pending" else "unknown"
            if (
                table == "actions"
                and row["kind"].startswith(("plan_", "calendar_"))
                and row["state"] == "done"
            ):
                result = json.loads(row["result"])
                result["undo"] = False
                row["result"] = encode(result)
                row["undone"] = 1
            db.execute(sql, [row[c] for c in columns])
    check_links(db)


def verify(data):
    with tempfile.TemporaryDirectory(prefix="pilo-check-") as tmp:
        other = Store(Path(tmp) / "check.db")
        try:
            with other.db(write=True) as db:
                replace(db, data)
            other.settings()
        except Exception:
            raise HTTPException(422, "备份中的记录不完整，已停止恢复。") from None


def create(store, password):
    with store.db() as db:
        db.execute("BEGIN")
        data = snapshot(db)
    return seal(data, password)


def apply(store, data, password):
    folder = store.path.parent / "recovery"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / ("before-" + now().strftime("%Y%m%d-%H%M%S") + "-" + uid()[:6] + ".pilo")
    with store.db(write=True) as db:
        check(
            not db.execute("SELECT 1 FROM actions WHERE state='running'").fetchone(),
            "有工具正在执行，请等它完成后再恢复",
            409,
        )
        protected = seal(snapshot(db), password)
        with path.open("xb") as file:
            path.chmod(0o600)
            file.write(protected)
            file.flush()
            os.fsync(file.fileno())
        replace(db, data)
        store.note("恢复", "", "已从加密备份恢复本机数据", db=db)
    return path.name


def routes(store, app):
    api = APIRouter(prefix="/api")
    pending = {}
    lock = asyncio.Lock()

    @api.post("/backup")
    async def backup(body: Key):
        content = await asyncio.to_thread(create, store, body.password.get_secret_value())
        return Response(
            content,
            media_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="Pilo.pilo"'},
        )

    @api.post("/restore/check")
    async def preview(file: UploadFile, password: str = Form(min_length=10, max_length=256)):
        content = await file.read(LIMIT + 1)
        check(len(content) <= LIMIT, "备份文件过大", 413)
        async with lock:
            pending.clear()
            data = await asyncio.to_thread(unpack, content, password)
            await asyncio.to_thread(verify, data)
            ticket = uid()
            pending[ticket] = (time.monotonic() + 150, data, password)
            asyncio.get_running_loop().call_later(151, pending.pop, ticket, None)
        return {
            "ticket": ticket,
            "threads": len(data["tables"]["threads"]),
            "memories": len(data["tables"]["memories"]),
            "created": data["created"],
        }

    @api.post("/restore")
    async def restore(body: Restore):
        async with lock:
            check(
                not getattr(app.state, "active_threads", set()), "还有对话正在生成，请先停止或等待完成", 409
            )
            ticket = pending.pop(body.ticket, None)
            check(ticket and time.monotonic() < ticket[0], "确认已过期，请重新选择备份", 409)
            app.state.restoring = True
            try:
                name = await asyncio.to_thread(apply, store, ticket[1], ticket[2])
                await app.state.plan.close()
                if hasattr(app.state, "weixin"):
                    await app.state.weixin.close()
                if hasattr(app.state, "devices"):
                    await app.state.devices.stop()
            finally:
                app.state.restoring = False
        return {"ok": True, "recovery": name}

    return api
