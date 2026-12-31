"""On-demand local observations. Evidence is re-read, never kept after source deletion."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from .memory import NEVER, PUBLIC, QUOTED, SENSITIVE, scene
from .store import now, stamp

# A match can propose a bounded edit, never a tool grant or an unreviewed instruction.
CORRECTIONS = {
    "倾听": (
        r"先听|多听|别.{0,3}给建议|不要.{0,3}解决方案|不想听建议|只需陪|只想聊",
        "我倾诉时，希望你先听，等我明确问办法再给建议。",
    ),
    "长度": (
        r"太长|简短|短一点|精简|简洁|说少|啰嗦|少做总结|少点废话|太多废话|更短",
        "回答时先说最重要的一点，尽量简短。",
    ),
    "依据": (
        r"编造|没有根据|没给过|凭空|不准确|事实错误|空泛|证据|依据|来源|胡说|瞎编|核实|捏造",
        "只引用有依据的信息。资料缺少时列出待确认项，避免猜测。",
    ),
    "判断": (
        r"别附和|别迎合|独立判断|有主见|别总同意|反面|批判|敢反驳|反驳我",
        "讨论决定时，指出有依据的不同看法和容易忽略的代价。",
    ),
    "具体": (
        r"更具体|具体一点|不够具体|举例|可操作|能落地|实际步骤|怎么落地",
        "给建议时，附上一个贴合当前问题、可以立即尝试的步骤。",
    ),
    "表达": (
        r"像人|太生硬|自然一点|别说教|不自然|机械|太官方|模板味|好像客服",
        "用平实自然的语气，少用套话，不替我推断感受。",
    ),
}
EXTRA = [
    (
        "工作",
        "GitHub 项目评估",
        "GitHub",
        "检查项目用途、接口、许可证、近期活动和测试证据。区分已核对的源码、README 描述和待验证推测。明确建议复用与独立实现的部分。",
        "帮我评估这个 GitHub 项目",
        "帮我概括这封邮件",
    ),
    (
        "工作",
        "职业选择",
        "面试",
        "围绕岗位要求对照实际经历，标出缺口，给三个值得向对方确认的问题。不编造经历。",
        "帮我准备面试",
        "帮我整理读书笔记",
    ),
    (
        "生活",
        "一日安排",
        "一日安排",
        "先核对硬截止时间和已约好的事项，留出休息，列出最多三件最重要的事。不要声称已经写入日历。",
        "陪我看看今天的一日安排",
        "一起写一段故事",
    ),
    (
        "工作",
        "代码审查",
        "代码审查",
        "按影响列出可复现的问题、对应文件、缺失的测试和可维护性建议。标明未经实际执行的部分。",
        "请帮我做代码审查",
        "请帮我写一封邮件",
    ),
    (
        "工作",
        "邮件回复",
        "邮件",
        "先辨别来信中的请求和期限，按对方语言起草可编辑的回复。不要代替我承诺未知的交付时间。",
        "帮我拟一封邮件",
        "我们聊一会儿",
    ),
    (
        "通用",
        "选择与取舍",
        "怎么选",
        "先说清决策标准，再列出选项的代价与可逆性。给倾向和会改变判断的条件。",
        "这两条路怎么选",
        "帮我写一份会议记录",
    ),
]
BESPOKE = re.compile(
    r"(?:帮我|请你|麻烦|请|给我|替我)?(?:整理|总结|归纳|复盘|评估|准备|梳理|分析|改写|润色|校对|规划|制作|拟定|提炼|写一份|做一个)(?:一下|这个|一份|这个月的|这次的|今天的|我的|本次的|一篇)?([\u4e00-\u9fffA-Za-z0-9]{2,18})(?=[，。；：:！？、\s]|$)"
)
EXCLUDE = re.compile(
    r"^(?:一下|东西|一个|问题|这个|那个|内容|以上|如下|一份|这段|今天|明天|计划|这里|建议|材料|刚才|自己|怎么|我们|帮我|我|这些|什么|本周|这份|这些内容|资料|下周|上面)$"
)
SENSITIVE_TOPIC = re.compile(
    r"病|情绪|爱人|伴侣|心理|焦虑|工资|金额|隐私|家人|父母|孩子|收入|恋爱|表白|情感|投资|负债|住院|诊断|家庭|存款|课金|借款|诉讼|身份证|手机|密码|用户|联系人|地址|我叫|邮箱|经期"
)


def sources(rows):
    return list(dict.fromkeys(r["thread"] for r in rows))[:5]


def confidence(rows):
    days = len({r["created"][:10] for r in rows})
    threads = len({r["thread"] for r in rows})
    return "较稳定" if days >= 3 and threads >= 3 and len(rows) >= 6 else "还需观察"


def rules(templates):
    return [
        {"name": name, "trigger": word, "scope": scope, "steps": steps, "positive": pos, "negative": neg}
        for scope, name, word, steps, pos, neg in ([(s, *spec) for s, spec in templates.items()] + EXTRA)
    ]


def corrections(feedback):
    if SENSITIVE.search(feedback) or NEVER.search(feedback):
        return []
    found = [k for k, (pattern, _) in CORRECTIONS.items() if re.search(pattern, feedback)]
    if "倾听" in found and "长度" in found and "少做总结" in feedback:
        found.remove("长度")
    return found


def profile(store, templates, applies):
    if not store.settings().learning:
        return [], []
    rows = store.rows(
        "SELECT id,thread,question,meta,rating,feedback,created FROM turns WHERE created>=? ORDER BY created DESC LIMIT 1500",
        stamp(now() - timedelta(days=90)),
    )
    declined = {r["ref"] for r in store.rows("SELECT ref FROM events WHERE kind='忽略建议'")}
    known = {r["name"] for r in store.rows("SELECT name FROM skills")}
    confirmed = {
        r["content"]
        for r in store.rows(
            "SELECT content FROM memories WHERE enabled AND (expires IS NULL OR expires>?)", stamp()
        )
    }
    catalog = rules(templates)
    matched = defaultdict(list)
    proposals = {}
    modes = defaultdict(list)
    feedback = defaultdict(list)
    subjects = defaultdict(list)
    for row in rows:
        meta = json.loads(row["meta"])
        q = row["question"]
        if (
            meta.get("companion")
            or meta.get("practice_scene") is not None
            or NEVER.search(q)
            or SENSITIVE_TOPIC.search(q)
            or SENSITIVE.search(q)
            and not re.search(r"^.{0,30}https://github\.com/[\w.-]+/[\w.-]+/?$", q)
        ):
            continue
        mode = meta.get("mode", "自动")
        if mode != "自动":
            modes[mode].append(row)
        scope = scene(q)
        if scope not in ("通用", "日记", "关系") and not PUBLIC.search(q):
            subjects[scope].append(row)
        if row["rating"] == -1 and row["feedback"]:
            for label in corrections(row["feedback"]):
                feedback[label].append(row)
        spec = next((r for r in catalog if applies(r, q)), None)
        if not spec and (phrase := BESPOKE.search(QUOTED.sub("", q))):
            word = phrase[1]
            if (
                EXCLUDE.match(word)
                or SENSITIVE_TOPIC.search(word)
                or re.search("写入|执行|购买|上传|付款|发送|删除|聊天记录|保存|转发", word)
            ):
                continue
            positive = "请整理" + word
            if scene(positive) == scope and "的" not in word and len(word) >= 3:
                spec = {
                    "name": word + "整理",
                    "scope": scope,
                    "trigger": word,
                    "steps": f"先明确「{word}」的交付目的。只基于提供的资料整理关键结论、依据和待确认项，保留原来的专有名词和时间。",
                    "positive": positive,
                    "negative": "陪我安静坐一会儿",
                }
        if not spec or not applies(spec, q):
            continue
        name = spec["name"]
        matched[name].append(row)
        proposals[name] = spec
    drafts = []
    for name, items in sorted(matched.items(), key=lambda x: -len(x[1])):
        spec = proposals[name]
        key = "技能/" + name
        if len(items) < 3 or name in known or key in declined or spec["scope"] in declined:
            continue
        issues = Counter(label for m in items if m["rating"] < 0 for label in corrections(m["feedback"]))
        if issues:
            spec = {**spec, "steps": spec["steps"] + " " + CORRECTIONS[issues.most_common(1)[0][0]][1]}
        drafts.append(
            {
                "recipe": spec,
                "key": key,
                "count": len(items),
                "evidence": sources(items),
                "confidence": confidence(items),
            }
        )
    observations = []

    def add(key, title, items, text, kind="偏好"):
        if key in declined or text in confirmed:
            return
        observations.append(
            {
                "key": key,
                "text": title,
                "suggestion": text,
                "kind": kind,
                "evidence": sources(items),
                "count": len(items),
                "confidence": confidence(items),
                "latest": items[0]["created"],
                "turn": items[0]["id"],
            }
        )

    for label, items in feedback.items():
        if len(items) >= 2:
            add("反馈/" + label, f"有 {len(items)} 次反馈提到「{label}」", items, CORRECTIONS[label][1])
    for mode, items in modes.items():
        if len(items) >= 3:
            add(mode, f"在 {len(items)} 轮对话里使用了「{mode}」模式", items, f"聊天时我偏好{mode}模式")
    for name, items in subjects.items():
        if len(items) >= 4 and len(sources(items)) >= 2:
            add(
                "关注/" + name,
                f"有 {len(items)} 轮对话涉及「{name}」",
                items,
                "我在关注" + name + "方面的事情",
                "事实",
            )
    return drafts[:12], observations[:12]


def pending(store):
    result = []
    seen = set()
    for r in store.rows(
        """SELECT id,thread,created,meta FROM turns WHERE json_array_length(meta,'$.candidates')>0 ORDER BY created DESC LIMIT 100"""
    ):
        for item in json.loads(r["meta"])["candidates"]:
            if item.get("expires") and datetime.fromisoformat(item["expires"]) <= now():
                continue
            key = (item["scope"], item["content"])
            if key not in seen:
                seen.add(key)
                result.append(
                    {"item": dict(item, origin=r["id"]), "thread": r["thread"], "created": r["created"]}
                )
    return result


def changes(store, start, end):
    rows = store.rows(
        """SELECT m.id,m.kind,m.content,m.updated,m.subject,p.content AS previous,p.id AS old
      FROM memories m JOIN memories p ON p.id=m.supersedes WHERE m.created>=? AND m.created<? AND m.enabled
      AND m.kind='偏好' AND p.kind=m.kind AND (m.expires IS NULL OR m.expires>?) AND (p.expires IS NULL OR p.expires>?)
      ORDER BY m.created DESC LIMIT 12""",
        start,
        end,
        stamp(),
        stamp(),
    )
    return rows
