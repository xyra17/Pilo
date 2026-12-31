"""Conversation cues and a small, local deck of everyday English role plays."""

import re

from ..grounding import writing

# The opening line is offered for listening before the microphone opens. It isn't a user turn.
SCENES = (
    ("点咖啡", "What would you like to drink?", "你想喝点什么？", "A small latte, please."),
    ("散步", "Want to go for a walk?", "想一起散步吗？", "Sure. Let's go to the park."),
    ("下班后", "How was your day?", "今天过得怎么样？", "It was good, but I'm tired."),
    ("约时间", "Are you free tomorrow?", "你明天有空吗？", "Yes, after lunch."),
    ("买面包", "Would you like anything else?", "还想要点别的吗？", "No, thanks. That's all."),
    ("周末", "What are your plans for the weekend?", "周末有什么打算？", "I want to see a movie."),
    ("吃午饭", "What should we have for lunch?", "午饭我们吃什么？", "How about noodles?"),
    ("问路", "Where are you going?", "你要去哪儿？", "I'm looking for the train station."),
    ("试衣服", "How does it fit?", "穿着合身吗？", "It's a little too big."),
    ("早晨", "Did you sleep well?", "昨晚睡得好吗？", "Yes, I slept well."),
    ("出门", "Do we need an umbrella?", "我们要带伞吗？", "Yes, it might rain."),
    ("工作间隙", "Shall we take a break?", "一起歇一会儿吗？", "Good idea. Let's get some tea."),
    ("打车", "Where should I drop you off?", "你想在哪儿下车？", "By the main gate, please."),
    ("聊爱好", "What do you like to do for fun?", "平时喜欢做什么放松？", "I like taking photos."),
)


def cues(message, style, state, mode, *, spoken=False, scene=None):
    """Keep practice out of deliverables and moments that call for listening."""
    if scene is None and (writing(message) or mode in ("专注", "参谋", "创作") or state == "专注"):
        return ""
    brief = (
        "\n这轮是语音聊天。像熟悉的伙伴一样接话，真诚、灵动，给对方接话的空隙。"
        "只输出要说出口的一两句，中文总共不超过40个字，英文总共不超过20个词。"
        "整段不要加标题、表格、表情符号、括号中的动作或音效。不要捏造自己眼前的景象。"
        if spoken
        else ""
    )
    if re.search(
        r"只(?:用|说|讲)中文|中文就好|别(?:再)?(?:说|用|练)英[语文]|不练了|chinese only", message, re.I
    ):
        return brief + "\n本轮仅用简体中文，自然接话，停止英语练习。"
    if state in ("倾听", "谨慎", "困惑") or mode == "倾听":
        return brief + (
            "\n只用中文回应。"
            if style == "中文"
            else "\n顺着对方当前的语言，语气放柔，暂停外语练习和纠错。"
        )
    if re.search(r"只(?:用|说|讲)英[语文]|english only", message, re.I):
        return brief + "\nUse only simple, natural English. Keep each sentence short."
    practice = style == "英语陪练" or re.search(
        r"练(?:习)?(?:一下|点|一会儿)?(?:日常)?英[语文]|英语陪练|practice (?:my )?english", message, re.I
    )
    if practice:
        role = ""
        if scene is not None:
            topic, opening, _, _ = SCENES[scene]
            role = f"这是「{topic}」情景对练。你开场已经问过 “{opening}”，根据对方的回答接下去，不要复读开场。练习台词不代表真实经历或委托，不承诺执行操作。"
        return (
            brief
            + "\n日常英语陪练。"
            + role
            + (
                "用初学者能懂的日常英语接话。只说一两句，每句最多十个词，最多问一个容易接的小问题。不要另加开场赞美。"
                "对方说中文、卡住或询问意思时，用一句中文搭桥，再给一句好模仿的英文。"
                "发现明显语法错误，先在接话里示范一次正确说法。例如对方说 I like swim，你说 You like swimming? Me too! "
                "不要逐词纠错、打分或推测发音。对方说对了就自然接话。"
                "对方要求换话题、换语言或结束练习时照做。"
                "Use everyday words. One or two short sentences only. No emoji."
            )
        )
    if style == "中文":
        return (
            brief
            + "\n日常交流只用简体中文。用户明确要求的翻译、英文原文或其他语言任务照常完成。Even when the user speaks English, reply in Simplified Chinese unless they explicitly ask for another language."
        )
    english = bool(re.search("[a-zA-Z]", message) and not re.search("[一-鿿]", message))
    if english:
        return (
            brief
            + "\nReply in simple conversational English at A1–A2 level. Use one or two short sentences. No emojis. Follow explicit language requests."
        )
    return brief + (
        "\n日常双语聊天。以自然的中文接话，合适时可以顺带说一句贴合当下的简单生活英语，"
        "不需要每次都加英文或逐句翻译。用户说英语时用常用短句聊下去。具体的语言和任务要求优先。"
    )
