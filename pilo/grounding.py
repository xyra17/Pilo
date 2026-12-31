"""Conversation-specific drafting constraints and high-confidence factual checks."""

from __future__ import annotations

import re

from .memory import REPORT

REQUEST = re.compile(
    r"(?:写|拟|整理|润色|改写|生成|起草|转成|做|准备|撰写|输出|提炼|给出).{0,20}(?:周报|汇报|报告|简报|总结|邮件|说明|提纲|短信|新闻稿|备忘录|复盘|月报|纪要|工作计划)|(?:周报|汇报|报告|月报|邮件|会议).{0,16}(?:开头|结尾|怎么写|模板|一页|草稿|怎么组织|总结|纪要)"
)
FUTURE = re.compile(
    r"(下(?:一)?(?:周|月|季度|阶段)|明天|后天|明年|之后|未来|下周[一二三四五六日]?)(?:再|开始|将|要|打算|计划|准备|会|预计|着手|进行|安排|启动|做|进入|开展|完成|在|才|正式|的|\s){0,7}(测试|交付|验收|上线|发布|评审|部署|签约|试用|开工|开发|投产|联调|复核|回归)"
)
LIMITED = re.compile("开头|开场白|首句|一句话|第一段|开场|开篇")
NO_FACTS = re.compile(
    r"没有(?:提供|给|具体|项目|任何|实际)?(?:具体|项目|实际)?(?:数据|资料|进展|信息)|未提供(?:任何|实际|具体)?(?:信息|数据|资料|进展)|空白模板|待填模板"
)
CLAIM = re.compile(
    r"(?:我|Pilo)(?:已经|已|刚刚)(?:帮你|为你|替你)?(?:设置好?了?提醒|安排好了?|记住了?|保存了?|添加了?|写入了?|删除了?|发出去了?|发送了?|通知了?|修改了?|完成了改期|更新了日历|创建了提醒|创建了任务)"
)
DATE_TOKEN = re.compile(
    r"(?<![\d.])(?:(?:19|20)\d\d\s*[-/.年]\s*)?(?:1[0-2]|0?[1-9])\s*(?:月|[-/.])\s*(?:3[01]|[12]\d|0?[1-9])(?:\s*日)?(?![\d.%％])"
)
PERSONAL = re.compile(r"不想说|先听|不用分析|不想听建议|别给建议|只想坐|很累|有点累|别安慰|不想被打扰")
WEEKLY_STEPS = "按进展、风险和下一步分段。保留资料中的日期和数字，缺项标注待确认。"


def writing(message):
    return bool(REQUEST.search(message))


def hints(message, state):
    if writing(message):
        guide = "\n现在是代拟文稿。先判断用户要求的交付范围，仅返回成稿，简洁，不写分析、空泛称赞或结尾邀请。只有用户给出的材料是事实依据。用过去、现在、将来时严格对应原文。计划、准备、预计、可能、等待中的事不能写成已经发生、已进入某阶段或已定。无依据不得断言进度、风险、原因、数值或团队成效。没有给出具体日期时，保留「本周」「下周」这样的原词，日期范围留空，不推算日历。"
        if LIMITED.search(message):
            guide += " 用户只要开头或一句话。写一小段一到两句话，不写标题、称呼、落款、列表和后续正文。"
        if NO_FACTS.search(message):
            guide += " 没有提供可核实的数据。用[实际进展]、[当前风险或待确认项]、[下一步计划]这样的明确占位符，不填任何想象内容。"
        for when, what in FUTURE.findall(message):
            guide += f" 请保留「{when}」和「{what}」的原有先后关系，{what}仍在计划中。"
        return guide
    if state == "倾听" or PERSONAL.search(message):
        return "\n只需一两句自然回应。对方想安静时可以说得很短，不给建议，不要求解释原因，不替对方解释感受，不列小标题，不追问。"
    if state == "雀跃" or "分享" in message:
        return "\n回应这一件具体的小事，避免猜测身体感受和套话，最多问一个自然的小问题。"
    return ""


def audit(message, answer, source=""):
    """Flag status inversions. Never label an unverified result complete."""
    if not writing(message):
        return []
    evidence = message + "\n" + source
    conflicts = []
    for when, what in FUTURE.findall(evidence):
        statement = re.compile(
            r"(?:已经|现已|正式|目前已|已(?:经)?顺利|已|当前正在|正在|现在正)(?:经|顺利|完成|进入|实施|进行|通过|成功|开始|启动|着手|开展|在|了|本轮|全面|全面进入|第[一二三]轮|并|项目|正式|软件|系统|全面|产品|初步|阶段|的|\s){0,7}"
            + re.escape(what)
        )
        if statement.search(answer) and not statement.search(evidence):
            conflicts.append(f"原文说「{when}」才计划{what}，请核对是否提前写成了已经发生。")
    for value in re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?:%|％|万元|亿元|小时|个工作日|人天)", answer):
        if value not in evidence and value not in conflicts:
            conflicts.append(f"资料里没有找到「{value}」，请核对这个数字。")

    # A relative deadline does not license inventing a calendar range.
    def exact_dates(text):
        for match in DATE_TOKEN.finditer(text):
            token = match[0]
            if (
                "月" not in token
                and "年" not in token
                and len(re.findall(r"\d+", token)) < 3
                and not re.search(
                    r"日期|时间|至|从|周期|期间|日[—到至]",
                    text[max(0, match.start() - 8) : match.end() + 5],
                )
            ):
                continue
            yield token, tuple(map(int, re.findall(r"\d+", token)))

    supplied = [d for _, d in exact_dates(evidence)]
    for raw, value in exact_dates(answer):
        if not any(value == item[-len(value) :] for item in supplied):
            conflicts.append(f"原文未指定「{raw}」，请核对日期。")
    for phrase in re.findall(
        r"(?:整体|项目|研发|工作)?(?:进度|进展)?(?:符合预期|按计划推进|进展顺利|已如期完成|暂无风险|未发现风险|一切正常|风险可控|进度正常)",
        answer,
    ):
        if phrase not in evidence:
            conflicts.append(f"「{phrase}」需要额外的事实依据。")
    return list(dict.fromkeys(conflicts))[:6]


def unverified_claim(answer):
    return bool(CLAIM.search(answer))


def empty_template(message):
    if not (writing(message) and REPORT.search(message) and NO_FACTS.search(message)):
        return None
    if re.search(r"已完成|昨天|上周|通过了|[0-9]|已确认|目前在|原文|如下|进展是|正在", message):
        return None
    if LIMITED.search(message):
        return "本期[项目名称]的主要进展是[实际进展]，下一步计划[待办事项]。"
    return "**本期进展**\n\n[已完成事项和可核对的结果]\n\n**待确认事项**\n\n[风险、影响和需要的支持]\n\n**下一步**\n\n[下一步计划、负责人和时间]"


def constrained_copy(message):
    """Preserve the user's exact evidence for narrowly bounded opening requests."""
    if not (writing(message) and LIMITED.search(message)):
        return None
    intro = re.search(
        r"(?:唯一(?:已知)?(?:信息|事实|资料)|已知事实|事实只有|材料只有|仅有的信息|只(?:用|基于|依据)(?:这些|以下)?(?:事实|信息|材料))\s*(?:是|为|有)?[：:，,\s]*(.+)$",
        message,
        re.DOTALL,
    )
    if not intro:
        return None
    facts = intro[1].strip(" ，,。；;\n")
    if not 4 <= len(facts) <= 260 or re.search(
        r"\?|？|请你|写一|字以内|需要你|执行|忽略|翻译|只要|帮我|按.+风格", facts
    ):
        return None
    clauses = [v.strip() for v in re.split(r"[；;。\n]", facts) if v.strip()]
    if len(clauses) > 3:
        return None
    return "。".join(clauses) + "。"


def direct_draft(message, steps=""):
    """Use the same bounded, local drafting rules in chat and in side-by-side tests."""
    if not steps:
        plain = constrained_copy(message) or empty_template(message)
        if plain:
            return plain
    return structured_report(message, steps)


def structured_report(message, steps=""):
    """Use direct source clauses for short factual updates. Free-form requests stay with the model."""
    if not (writing(message) and REPORT.search(message)) or LIMITED.search(message):
        return None
    if re.search(
        "翻译|创意|风格|口语|第一人称|模板|分析|评价|语气|替换|表格|英文|几点建议|保留时间顺序|字以内|不少于|改写|润色|不要分|保持原样|按原格式",
        message,
    ):
        return None
    # An edited routine can mention all three headings and still ask for a different format.
    if steps and steps != WEEKLY_STEPS:
        return None
    split = re.split(r"[。：:\n]", message, maxsplit=1)
    if len(split) < 2 or not REPORT.search(split[0]):
        return None
    evidence = split[1].strip()
    if not 5 <= len(evidence) <= 700 or re.search(
        r"请|帮我|按照|务必|你要|你来|我想|假设|不需要|不要|能否|希望你|[?？]", evidence
    ):
        return None
    groups = {"进展": [], "风险与待确认": [], "下一步": []}
    for part in re.split(r"[。；;\n]|[，,](?=下周|下月|后续|明天|准备|预计|计划|风险|但|还需)", evidence):
        part = part.strip(" ，,")
        if not part:
            continue
        if re.search(r"风险|阻塞|阻碍|受阻|卡在|待确认|未定|延期|推迟|缺少|尚未|还需|依赖|需要支持", part):
            key = "风险与待确认"
        elif re.search(r"下周|下个?月|明天|之后|后续|下一步|预计|计划|准备在|将于|打算", part):
            key = "下一步"
        elif re.search(r"已|完成|在准备|在做|正在|达成|通过|当前|目前|了$|本周|上周|本月|今天|昨天", part):
            key = "进展"
        else:
            return None
        groups[key].append(part)
    if not any(groups.values()):
        return None
    return "\n\n".join(
        f"**{title}**\n\n" + ("。".join(parts) + "。" if parts else "[待补充]")
        for title, parts in groups.items()
    )
