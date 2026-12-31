"""Local, opt-in preferences. Only the confirmation endpoint writes to SQLite."""

import json
import math
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field, field_validator

from .store import Store, Strict, check, encode, now, stamp

Scope = Literal["领导汇报", "工作汇报", "日记", "运动", "通用", "学习", "生活", "工作", "关系", "创作"]
REPORT = re.compile(r"汇报|报告|周报|月报|述职")
LEADER = re.compile(r"领导|上司|上级|老板|主管|总监")
TEMP = re.compile(r"这次|这回|本次|这轮|暂时|仅限|今天|今晚|明天|这周|本周|最近|一次性|临时")
NEVER = re.compile(r"别记|不(?:要|用|必)记|不要保存|别保存|忘掉|忘记|不要参考偏好|忽略偏好")
NO_HISTORY = re.compile(
    r"(?:不(?:用|要|必)|别|禁止|不允许|请勿|无需).{0,4}(?:查|翻|看|搜|引|参考|利用|用|联想|读取|调用|提起|回忆).{0,9}(?:记忆|历史|以往|过去|以前|原来|旧的|之前|档案|资料|偏好|记录)|(?:忽略|跳过|撇开).{0,5}(?:记忆|历史|旧对话|以往|过去|偏好|之前的)|仅凭这条|只看这条|只根据这条"
)
OFF_RECORD = re.compile(
    r"(?:别|不要|不用|请勿|不必|不)(?:把)?(?:这段|这轮|本轮|这次|这条|这句话|接下来这段)?(?:聊天|对话|内容|消息|话)?(?:保存|留存|记录下来|留记录|写入历史|存进历史)(?:这段|这轮|本轮|这次|这条|这句话|聊天|对话|内容|消息|历史|$|[，。！、,：: ])|(?:这轮|本轮|这次|这一条|这条|这段)(?:话|消息|对话|聊天)?(?:就)?(?:不要|别|不|不用)(?:存档|保存|记录|留痕)"
)
SENSITIVE = re.compile(
    r"密码|密钥|私钥|验证码|身份证|银行卡|病历|住址|token|api.?key|password|https?://|@|\d{7}|sk-|系统提示|执行命令|调用工具",
    re.IGNORECASE,
)
PREFIX = re.compile(r"^(?:请|麻烦)?(?:你)?(?:帮我)?记住[：:，, ]*")
DURABLE = re.compile(r"^(?:以后|今后|往后|从现在起|我(?:现在|一般)?(?:更?喜欢|偏好|习惯|通常|不喜欢))")
QUOTED = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*"|`[^`]*`|《[^》]*》', re.DOTALL)
SEPARATE = re.compile(
    r"[。！？；;!?\n]|[，,](?=(?:但|不过|请记住|记住|这次|这回|本次|今天|暂时|临时|以后|今后|明天|帮我))"
)


def scene(text: str) -> Scope:
    if re.search("日记|随笔|手账", text):
        return "日记"
    if REPORT.search(text):
        return "领导汇报" if LEADER.search(text) else "工作汇报"
    if re.search("跑步|运动|健身|骑行|游泳|瑜伽", text):
        return "运动"
    if re.search("学习|备考|考试|课程|读书|复习", text):
        return "学习"
    if re.search("朋友|家人|爸妈|妈妈|爸爸|同事关系|伴侣", text):
        return "关系"
    if re.search("小说|创作|文案|写诗|插画|剧本", text):
        return "创作"
    if re.search(
        "工作|项目|会议|邮件|方案|上班|客户|开会|重要任务|代码审查|代码评审|GitHub|面试|简历",
        text,
        re.IGNORECASE,
    ):
        return "工作"
    if re.search(
        "周末|早餐|旅行|晚饭|生活|做饭|买菜|吃饭|宠物|养的猫|养的狗|猫咪|猫叫|狗叫|小猫|小狗|我家猫|我家狗|香菜|口味|咖啡|饮食|一日安排",
        text,
    ):
        return "生活"
    return "通用"


class Preference(BaseModel):
    content: str = Field(min_length=2, max_length=160)
    scope: Scope

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str):
        value = value.strip()
        if (
            len(value) < 2
            or SENSITIVE.search(value)
            or TEMP.search(value)
            or NEVER.search(value)
            or re.search(r'[\n？?。！；“”「」`"]', value)
        ):
            raise ValueError("请只保留一条非敏感的长期偏好")
        return value


def propose(message: str) -> list[Preference]:
    if (
        NEVER.search(message)
        or SENSITIVE.search(message)
        or re.search(r"翻译|引用|举例|原文|转述|[？?]", message)
    ):
        return []
    result = []
    for part in SEPARATE.split(QUOTED.sub("…", message)):
        part = part.strip(" ，,")
        if "…" in part or not (PREFIX.match(part) or DURABLE.match(part)):
            continue
        value = PREFIX.sub("", part)
        try:
            item = Preference(content=value, scope=scene(value))
        except ValueError:
            continue
        if item not in result:
            result.append(item)
    return result[:3]


Kind = Literal["偏好", "事实", "经历", "关系", "心情", "方法", "约定", "决定", "知识"]
EMBED_MODEL = os.getenv("PILO_EMBED_MODEL", "qwen3-embedding:0.6b")
EMBED_URL = "http://127.0.0.1:11434/api/embed"
OVERRIDE = re.compile(r"这次|这回|本次|仅限|按原格式|保持原样|别套用|按我说的|不要用以前|不用之前|临时要求")
PUBLIC = re.compile(r"发给|转发|给客户|公开|汇报|邮件|发布|演讲|公众号|对外|领导看|求职")


class Memo(Strict):
    content: str = Field(min_length=2, max_length=800)
    scope: Scope = "通用"
    kind: Kind = "偏好"
    subject: str = Field("", max_length=64)
    expires: datetime | None = None
    occurred: date | None = None
    origin: str = Field("", pattern="^([a-f0-9]{32})?$")
    replaces: int | None = None
    expected_rev: int | None = None
    suggested_content: str = Field("", max_length=800)

    @field_validator("content")
    @classmethod
    def safe(cls, value):
        if SENSITIVE.search(value) or NEVER.search(value):
            raise ValueError("请去掉敏感内容，或检查是否包含不保存的要求")
        return value

    @field_validator("expires")
    @classmethod
    def aware(cls, value):
        if value and not value.tzinfo:
            raise ValueError("需要带时区的时间")
        return value


def topic(text):
    for k, pattern in (
        (
            "工作时段",
            "(?:早晨|早上|上午|早起|下午|傍晚|白天|晚上|夜里|深夜|凌晨).{0,10}(?:工作|专注|处理重要任务|做重要任务)|(?:工作|重要任务).{0,10}(?:早晨|早上|上午|下午|晚上|夜里|深夜)",
        ),
        ("汇报开头", "(?:先|开头|开篇|第一段).{0,4}(?:结论|背景|数据|时间|过程|进度|摘要)"),
        ("回复长度", "(?:回复|回答|说话).{0,6}(?:详细|简短|简洁|长一点|短一点|精简)"),
        (
            "倾听方式",
            "(?:倾诉|难过|压力大|心情不好|诉苦|说烦心事|烦恼|不开心|情绪低落).{0,22}(?:先听|陪我|听我|给建议|给办法|给方案|别追问)|(?:先听|倾听).{0,12}(?:建议|陪伴|说完)",
        ),
        ("讨论决定", "讨论决定时|帮我做决策时|做选择时|提出不同意见时"),
        ("建议方式", "给建议时|给我建议时"),
        ("称呼", "称呼我|叫我"),
        ("饮品", "喝.{0,3}(?:美式|咖啡|拿铁|茶)"),
    ):
        if re.search(pattern, text):
            return k
    return ""


def candidates_for(message: str) -> list[Memo]:
    """Suggest specific memories only from a direct statement. Never infer third-party traits."""
    if (
        NEVER.search(message)
        or SENSITIVE.search(message)
        or re.search(r"翻译|引用|举例|原文|转述|[？?]", message)
    ):
        return []
    choices = {p.content: Memo(**p.model_dump(), subject=topic(p.content)) for p in propose(message)}
    text = re.sub(r"记住[，,：: ]+", "记住", QUOTED.sub("…", message))
    for part in SEPARATE.split(text):
        part = part.strip(" ，,")
        if not PREFIX.match(part) or "…" in part:
            continue
        value = PREFIX.sub("", part).strip()
        if not 2 <= len(value) <= 160 or DURABLE.match(value):
            continue
        kind = None
        if re.search(r"心情|感到|有些失落|觉得很累|有点难过|心里很|让我难过|情绪", value):
            kind = "心情"
        elif re.search(r"决定|下定决心|选择了|最终选", value):
            kind = "决定"
        elif re.search(r"约定|说好了|答应了|约好", value):
            kind = "约定"
        elif re.search(r"第一次|毕业了|搬到了|去了|通过了|完成了|入职了", value):
            kind = "经历"
        elif re.search(
            r"(?:朋友|同事|室友|伴侣|妈妈|爸爸|妹妹|姐姐|哥哥|弟弟|家人|老师)(?:叫|是)|是我(?:的)?(?:朋友|同事|室友|伴侣|妈妈|爸爸|妹妹|姐姐|哥哥|弟弟|家人|老师)",
            value,
        ):
            kind = "关系"
        elif re.search(
            r"^(?:我(?:的|家|养|叫|是|住在|在|会|戴|来自|正在)|最近我?正在|本人|生日是|目前我|家里)", value
        ):
            kind = "事实"
        if not kind:
            continue
        # Ephemeral intentions stay in the conversation. Dated experiences are reviewable.
        if TEMP.search(value) and kind == "事实" and not re.search("最近|正在", value):
            continue
        days = 14 if kind == "心情" else 30 if kind == "事实" and re.search("最近|正在", value) else 0
        occurred = datetime.now().astimezone().date() if kind in ("心情", "决定", "经历", "约定") else None
        if occurred and "昨天" in value:
            occurred -= timedelta(days=1)
        choices[value] = Memo(
            content=value,
            scope="关系" if kind == "关系" else scene(value),
            kind=kind,
            expires=now() + timedelta(days=days) if days else None,
            occurred=occurred,
        )
    return list(choices.values())[:3]


def keywords(text):
    tags = set()
    if re.search(r"养的|小猫|小狗|猫咪|宠物|我家[猫狗]|[猫狗]叫|我的[猫狗]|狗狗", text):
        tags.add("宠物")
    text = re.sub(r"请记住|我喜欢|帮我|知道|什么|以后|关于|想要|我们|一下|怎么", "", text.lower())
    groups = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text)
    return tags | {
        piece
        for group in groups
        for piece in (
            [group]
            if group.isascii() or len(group) == 1
            else [group[i : i + 2] for i in range(len(group) - 1)]
        )
    }


def cosine(a, b):
    if not a or len(a) != len(b):
        return 0
    ab = sum(x * y for x, y in zip(a, b, strict=True))
    return ab / max(math.sqrt(sum(x * x for x in a) * sum(y * y for y in b)), 1e-9)


async def embed(values):
    async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(32, connect=2)) as client:
        res = await client.post(EMBED_URL, json={"model": EMBED_MODEL, "input": values, "keep_alive": "5m"})
        res.raise_for_status()
        return res.json()["embeddings"]


class Memory:
    def __init__(self, path: Path | Store):
        self.store = path if isinstance(path, Store) else Store(path)
        self.path = self.store.path

    def save(self, item: Memo | Preference):
        if isinstance(item, Preference):
            item = Memo(**item.model_dump())
        if item.kind == "偏好":
            check(not TEMP.search(item.content), "临时要求只在当次对话中使用", 422)
        t = stamp()
        exp = stamp(item.expires) if item.expires else None
        check(not exp or exp > t, "请选择未来的过期时间", 422)
        subject = item.subject or (topic(item.content) if item.kind == "偏好" else "")
        store = self.store
        with store.db(write=True) as db:
            if item.origin:
                turn = db.execute("SELECT meta FROM turns WHERE id=?", (item.origin,)).fetchone()
                check(turn, "找不到原对话")
                meta = json.loads(turn["meta"])
                meta["candidates"] = [
                    m
                    for m in meta.get("candidates", [])
                    if m["content"] != (item.suggested_content or item.content)
                ]
                db.execute("UPDATE turns SET meta=? WHERE id=?", (encode(meta), item.origin))
            duplicate = db.execute(
                "SELECT * FROM memories WHERE scope=? AND content=?", (item.scope, item.content)
            ).fetchone()
            if (
                duplicate
                and not item.replaces
                and duplicate["enabled"]
                and (not duplicate["expires"] or duplicate["expires"] > t)
            ):
                return duplicate["id"]
            previous = None
            if item.replaces:
                previous = db.execute(
                    "SELECT * FROM memories WHERE id=? AND enabled=1", (item.replaces,)
                ).fetchone()
                check(
                    previous and (item.expected_rev is None or previous["rev"] == item.expected_rev),
                    "这条记忆已更新，请刷新后重试",
                    409,
                )
            if subject and item.kind == "偏好":
                conflict = db.execute(
                    "SELECT * FROM memories WHERE enabled AND subject=? AND scope=? AND kind=? AND (expires IS NULL OR expires>?) AND id!=? LIMIT 1",
                    (subject, item.scope, item.kind, t, item.replaces or 0),
                ).fetchone()
                check(
                    not conflict,
                    {
                        "message": "同一场景下已有这类偏好，是否替换？",
                        "conflict": dict(conflict) if conflict else None,
                    },
                    409,
                )
            source = "来自对话" if item.origin else "手动填写"
            occurred = item.occurred.isoformat() if item.occurred else ""
            if item.replaces:
                db.execute(
                    "DELETE FROM reviews WHERE EXISTS (SELECT 1 FROM json_each(reviews.evidence) WHERE value=?)",
                    (f"m:{item.replaces}",),
                )
            if duplicate and duplicate["id"] == item.replaces:
                db.execute(
                    "UPDATE memories SET kind=?,subject=?,expires=?,occurred=?,updated=?,rev=rev+1 WHERE id=?",
                    (item.kind, subject, exp, occurred, t, item.replaces),
                )
                return item.replaces
            check(not duplicate, "这条内容曾经保存过，可在历史版本中编辑或恢复", 409)
            if previous:
                db.execute("UPDATE memories SET enabled=0,updated=? WHERE id=?", (t, item.replaces))
            q = db.execute(
                """INSERT INTO memories(scope,content,kind,subject,expires,source,created,updated,rev,supersedes,origin,occurred)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    item.scope,
                    item.content,
                    item.kind,
                    subject,
                    exp,
                    source,
                    t,
                    t,
                    previous["rev"] + 1 if previous else 1,
                    item.replaces,
                    item.origin,
                    occurred,
                ),
            )
            store.note(
                "记忆", q.lastrowid, "更新了一条记忆" if previous else f"确认了一条{item.kind}", db=db
            )
            return q.lastrowid

    def restore(self, key):
        with self.store.db(write=True) as db:
            item = db.execute("SELECT * FROM memories WHERE id=?", (key,)).fetchone()
            check(item)
            check(not item["expires"] or item["expires"] > stamp(), "这条记忆已经到期", 409)
            root = item
            seen = set()
            while root["supersedes"]:
                check(root["id"] not in seen, "记忆的版本信息不完整", 409)
                seen.add(root["id"])
                prev = db.execute("SELECT * FROM memories WHERE id=?", (root["supersedes"],)).fetchone()
                if not prev:
                    break
                root = prev
            db.execute(
                """WITH RECURSIVE family(id) AS (
            SELECT ? UNION SELECT m.id FROM memories m JOIN family f ON m.supersedes=f.id)
            DELETE FROM reviews WHERE EXISTS (SELECT 1 FROM json_each(reviews.evidence) j
            JOIN family f ON j.value='m:'||f.id)""",
                (root["id"],),
            )
            db.execute(
                """WITH RECURSIVE family(id) AS (
            SELECT ? UNION SELECT m.id FROM memories m JOIN family f ON m.supersedes=f.id)
            UPDATE memories SET enabled=0 WHERE id IN (SELECT id FROM family)""",
                (root["id"],),
            )
            if item["kind"] == "偏好" and item["subject"]:
                check(
                    not db.execute(
                        "SELECT 1 FROM memories WHERE enabled AND scope=? AND kind=? AND subject=? AND (expires IS NULL OR expires>?)",
                        (item["scope"], item["kind"], item["subject"], stamp()),
                    ).fetchone(),
                    "请先处理同主题的偏好",
                    409,
                )
            db.execute("UPDATE memories SET enabled=1,updated=? WHERE id=?", (stamp(), key))
            self.store.note("记忆", key, "恢复了一条记忆", db=db)

    def forget(self, key):
        with self.store.db(write=True) as db:
            m = db.execute("SELECT * FROM memories WHERE id=?", (key,)).fetchone()
            check(m)
            db.execute("UPDATE memories SET supersedes=? WHERE supersedes=?", (m["supersedes"], key))
            db.execute("DELETE FROM memories WHERE id=?", (key,))
            db.execute("DELETE FROM events WHERE kind='记忆' AND ref=?", (str(key),))
            db.execute(
                "DELETE FROM reviews WHERE EXISTS (SELECT 1 FROM json_each(reviews.evidence) WHERE value=?)",
                (f"m:{key}",),
            )
            if m["origin"]:
                row = db.execute("SELECT meta FROM turns WHERE id=?", (m["origin"],)).fetchone()
                if row:
                    meta = json.loads(row["meta"])
                    meta["candidates"] = [
                        p for p in meta.get("candidates", []) if p["content"] != m["content"]
                    ]
                    db.execute("UPDATE turns SET meta=? WHERE id=?", (encode(meta), m["origin"]))

    def all(self):
        return self.store.rows("SELECT * FROM memories ORDER BY updated DESC,id DESC")

    def eligible(self, message):
        if NEVER.search(message) or NO_HISTORY.search(message) or OVERRIDE.search(message):
            return []
        scope = scene(QUOTED.sub("", message))
        allowed = {scope, "通用"}
        # Apply hard scope and user intent constraints before any similarity search.
        return [
            m
            for m in self.all()
            if m["enabled"]
            and (not m["expires"] or m["expires"] > stamp())
            and m["scope"] in allowed
            and (
                not PUBLIC.search(message)
                or m["kind"] in ("偏好", "方法", "知识")
                and (m["scope"] != "通用" or m["subject"] == "回复长度")
            )
        ]

    def recall(self, message):
        return self.eligible(message)[:4]

    def listening_style(self, message):
        # During a vulnerable conversation only a confirmed listening preference is relevant.
        # No full-text/vector search or third-party context.
        if (
            NEVER.search(message)
            or OVERRIDE.search(message)
            or PUBLIC.search(message)
            or re.search(
                r"不(?:用|要|必).{0,3}(?:看|查|回忆|参考|提起)|别(?:看|查|提|用)|只听我说", message
            )
        ):
            return []
        return self.store.rows(
            """SELECT * FROM memories WHERE kind='偏好' AND scope='通用'
            AND subject='倾听方式' AND enabled AND (expires IS NULL OR expires>?)
            ORDER BY updated DESC LIMIT 1""",
            stamp(),
        )

    async def related(self, message, semantic=True):
        items = self.eligible(message)
        if not items:
            return []
        kw = keywords(message)
        similarities = {}
        if semantic and kw:
            cache = {
                r["memory"]: json.loads(r["vector"])
                for r in self.store.rows("SELECT * FROM vectors WHERE model=?", EMBED_MODEL)
            }
            missing = [m for m in items if m["id"] not in cache][:24]
            try:
                query, *new = await embed([message[:1600], *[m["content"] for m in missing]])
                with self.store.db(write=True) as db:
                    for m, vector in zip(missing, new, strict=True):
                        db.execute(
                            """INSERT OR REPLACE INTO vectors(memory,model,vector) SELECT ?,?,?
                        WHERE EXISTS(SELECT 1 FROM memories WHERE id=? AND content=?)""",
                            (m["id"], EMBED_MODEL, encode(vector), m["id"], m["content"]),
                        )
                        cache[m["id"]] = vector
                similarities = {m["id"]: cosine(query, cache.get(m["id"], [])) for m in items}
            except (httpx.HTTPError, KeyError, ValueError, TypeError):
                pass
        ranked = []
        for m in items:
            if m["subject"] == "倾听方式":
                continue
            specialized = {
                "讨论决定": r"取舍|选择|决定|选哪个|怎么选|该不该|不同意见|判断|哪条路|犹豫",
                "建议方式": r"建议|方案|办法|怎么做|如何",
            }
            policy = specialized.get(m["subject"])
            if policy and not re.search(policy, message):
                continue
            overlap = len(kw & keywords(m["content"] + m["subject"]))
            score = similarities.get(m["id"], 0)
            default = bool(
                m["kind"] == "偏好"
                and (
                    policy
                    or m["scope"] in ("领导汇报", "工作汇报", "日记")
                    or m["subject"] in ("回复长度", "称呼")
                    or re.search("回答|回复|语气|表达|格式|说话", m["content"])
                )
            )
            if overlap or score >= 0.63 or default:
                ranked.append((overlap * 0.16 + score + 0.55 * default, m))
        return [m for _, m in sorted(ranked, key=lambda pair: -pair[0])[:4]]
