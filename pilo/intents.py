"""Small, inspectable shortcuts from direct instructions to reviewable forms. No execution."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from .memory import NEVER, QUOTED
from .store import now
from .today import TZ, parse_reminder

CONTACT = re.compile(r"(?:邮件|微信|短信|私信)")
NO_ACTION = re.compile(
    r"无需|别帮|别替|先别|不用|不要|别发|不需要|别去|请勿|禁止|能不能别|取消|先听|为什么|什么意思|请翻译|举例|示例代码|不想|我不打算|不准"
)
FORMATS = {
    "word": "Word",
    "docx": "Word",
    "pdf": "PDF",
    "excel": "Excel",
    "xlsx": "Excel",
    "ppt": "演示文稿",
    "幻灯片": "演示文稿",
    "演示文稿": "演示文稿",
    "表格文件": "Excel",
    "markdown": "Markdown",
    "md文件": "Markdown",
    "文档": "Word",
}


def route(message, store, rows, has_files, draft):
    q = QUOTED.sub("…", message)
    if (
        NO_ACTION.search(q)
        or NEVER.search(q)
        or draft
        or has_files
        and re.search("分析|总结", q)
        and not ("导出" in q or CONTACT.search(q))
    ):
        return None, None
    current = now().astimezone(TZ)
    if re.search(
        r"(?:现在|今天|当地).{0,4}(?:几号|星期几|几时|几点|什么时间|日期|时间是什么)[呢吗呀？?。!\s]*$", q
    ):
        return (
            None,
            f"现在是 {current.year} 年 {current.month} 月 {current.day} 日，星期{'一二三四五六日'[current.weekday()]}，{current:%H:%M}。",
        )
    if (
        re.search(r"日历|日程|会议|开会", q)
        and re.search(r"查看|看看|有哪些|有几个|查一|调到|改期|调整|什么时候|几点开|有什么|安排了什么", q)
    ) or (
        store.settings().calendar_link
        and re.search(r"写入|放到|添加|加入|放进|新建|创建", q)
        and "日历" in q
    ):
        day = current.date() + timedelta(days=2 if "后天" in q else 1 if "明天" in q else 0)
        return {
            "kind": "mac",
            "section": "我的 Mac",
            "text": day.isoformat(),
            "label": "查看 Mac 日历",
        }, "可以在这里核对选定日期的日程。你选择带入对话后，我再结合具体安排给建议。"
    if re.search(
        r"打开.{0,8}(?:日历|微信|访达|Safari|邮件|备忘录|Chrome|计算器|提醒事项)|快捷指令|当前.{0,6}应用|读取.{0,9}邮件|我选中的邮件",
        q,
        re.IGNORECASE,
    ):
        return {
            "kind": "mac",
            "section": "我的 Mac",
            "label": "打开我的 Mac",
        }, "可以在「我的 Mac」中选定应用或邮件，再确认这次操作。"
    if re.search(
        r"(?:今天|明天|我|还有|最近|这周).{0,9}(?:哪些|什么|几个|多少|有没有|有没|看看|一下|所有|已设|尚未).{0,5}提醒|(?:看一下|看看|列出|查看).{0,8}(?:我的|今天|明天|所有)?(?:提醒|日程安排)",
        q,
    ):
        day = current.date() + timedelta(days=int("明天" in q))
        found = store.rows("SELECT title,due FROM reminders WHERE state='active' ORDER BY due")
        if "今天" in q or "明天" in q:
            found = [r for r in found if datetime.fromisoformat(r["due"]).astimezone(TZ).date() == day]
        if found:
            result = "你在 Pilo 里有这些待提醒的事。\n\n" + "\n".join(
                "- "
                + datetime.fromisoformat(r["due"]).astimezone(TZ).strftime("%m 月 %d 日 %H:%M")
                + " · "
                + r["title"]
                for r in found[:18]
            )
        else:
            result = "这个时段在 Pilo 里还没有待提醒的事。"
        return {"kind": "today", "label": "查看我的安排"}, result
    if re.search(
        r"(?:查看|看看|我的|进展|几个|什么|哪些|列出).{0,5}目标(?:进展|进度|还有|如何|怎么样|呢|了|达成|[?？。]|$)",
        q,
    ):
        goals = store.rows(
            "SELECT title,progress,due FROM goals ORDER BY progress=100,updated DESC LIMIT 15"
        )
        result = (
            "你记录的目标进度如下。\n\n" + "\n".join(f"- {g['title']} · {g['progress']}%" for g in goals)
            if goals
            else "还没有记录长期目标。想从一件小事开始吗？"
        )
        return {"kind": "today", "label": "查看目标"}, result
    if re.search("帮我|请|能否|能不能|我要|我想|我希望|给我|替我|开始|建|添加|记下|设定", q) and (
        match := re.search(
            r"(?:新建|设定|建立|添加|定|设|记下|创建)(?:一个|个|我的)?(?:长期|生活|学习|工作)?目标[：:，,是为\s]*(.*)",
            message,
        )
    ):
        return {
            "kind": "goal",
            "label": "编辑目标",
            "title": match[1].strip("。！？ ")[:120],
        }, "可以。先看看目标和进度，确认后再放进「今日」。"
    if re.search(r"(?:提醒我|叫我|给我设.{0,3}提醒|建.{0,4}提醒)", q) and not re.search(
        r"[?？]|假如|如果", q
    ):
        return {
            "kind": "reminder",
            "label": "补充时间和内容",
            "title": re.split(r"提醒我|叫我", message)[-1].strip("。 ")[:240],
        }, "还需要确认时间或内容。填好后，我再安排提醒。"
    if re.search(r"(?:分析|看看|阅读|评估|调研|查找|查看|读一下|了解|读读|整理|搜一下|审阅)", q) and (
        github := re.search(
            r"(?:https://github\.com/|github[\s：:]+)([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)", q, re.IGNORECASE
        )
    ):
        return {
            "kind": "research",
            "label": "预览公开仓库",
            "section": "GitHub",
            "text": github[1].removesuffix(".git"),
        }, "我可以读取公开仓库的项目说明、目录、许可证和问题记录。选定源码后再逐个查看。"
    if search := re.search(
        r"(?:上网查一下|上网搜一下|上网搜搜|搜一下|网上查一下|搜索一下|上网搜索|联网查找|联网搜索|上网查查|搜索网页)[，,：: ]*(.+)",
        q,
    ):
        return {
            "kind": "research",
            "label": "查看搜索词",
            "section": "搜索",
            "text": search[1].strip(" 。")[:350],
        }, "我把搜索词准备好了。你确认后再交给搜索服务。"
    if re.search(r"连接微信|微信收件箱|微信收到的|从微信接收|微信发来的", q):
        return {
            "kind": "research",
            "label": "打开微信收件箱",
            "section": "微信",
        }, "可以用微信扫码连接本人账号，然后选取要带入的消息。"
    if re.search(
        r"(?:帮我|请|打开|访问|阅读|看看|读一下|提取|总结|概括|整理|分析).{0,15}(?:https://|网页|网址|链接|文章)",
        q,
        re.IGNORECASE,
    ) and (url := re.search(r"https://[^\s<>\"'，。；！？）]+", q)):
        return {
            "kind": "web",
            "label": "预览网页请求",
            "url": url[0].rstrip(".,)")[:2000],
        }, "我可以读取这个公开网页。先核对网址，读取后再选是否放进对话。"
    if re.search("PlanPilot|计划助手", q, re.IGNORECASE):
        if re.search("改期|挪到|挪一下|重新安排|调整|预览|调到|延期|腾出", q):
            return {
                "kind": "plan_run",
                "label": "打开 PlanPilot 预览",
                "text": message[:2000],
            }, "我会把这条请求带到 PlanPilot 的预览页。提交后还能先看变更，再决定是否批准。"
        if re.search("添加|创建|新建|新增|记到|记一|加个", q) and "任务" in q:
            title = re.split(r"任务[：:，,为叫\s]*", message, maxsplit=1)[-1].strip("。 ")[:120]
            date = current.date() + timedelta(days=int("明天" in q))
            return {
                "kind": "plan_add",
                "label": "核对任务",
                "title": title,
                "date": date.isoformat(),
            }, "请先核对任务名称和日期。确认执行后，再由 PlanPilot 保存。"
        if re.search("看看|查看|找|查|搜|读|列出|有哪些|有什么", q):
            area = "资料" if re.search("知识|资料|笔记|文档", q) else "任务"
            return {
                "kind": "plan",
                "label": "查看 PlanPilot " + area,
                "section": area,
            }, "可以从 PlanPilot 里选择需要的" + area + "，只把选中的内容带回对话。"
    if re.search(r"(?:添加|放进|放入|生成|创建|记到|加入|记进|排进|写入).{0,24}(?:日历|日程|日程表)", q):
        when = parse_reminder(q + "提醒我待定")
        return {
            "kind": "calendar",
            "label": "编辑日历事件",
            "title": "",
            "start": when["due"] if when else "",
        }, "我可以先生成一个日历文件。你可以核对时间，再自行导入日历。"
    if CONTACT.search(q) and re.search("帮我|起草|写一|拟一|代拟|替我|给.{0,15}发|润色", q):
        mail = "邮件" in q
        return {
            "kind": "email" if mail else "wechat",
            "label": "编辑邮件草稿" if mail else "查看消息草稿",
            "from": "answer",
        }, None
    if re.search("导出|生成|做成|制成|存为|保存成|转成|转为|给我做|帮我做|排成|整理成", q):
        fmt = next((v for k, v in FORMATS.items() if k in q.lower()), None)
        if fmt:
            last = bool(
                rows
                and not has_files
                and (re.search("刚刚|上一|刚才|这段|这份|上面|前面|刚写|这条", q) or len(q) < 13)
            )
            action = {
                "kind": "document",
                "label": "导出为 " + fmt,
                "format": fmt,
                "from": "previous" if last else "answer",
            }
            return action, ("我会用上一条回答生成文件。可以先检查内容和文件名。" if last else None)
    return None, None
