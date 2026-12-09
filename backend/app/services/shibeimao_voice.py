"""拾贝猫对外声线：三角展示名、今日猫态、文末署名。"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

PUBLIC_ACCOUNT_NAME = "拾贝猫"
CAT_FOOTER_MARK = "今日猫态："

CLASSIC_ANGLE_PUBLIC = {
    "person": {
        "label": "像谁",
        "internal": "人物对照",
        "description": "今事与一个人的可比性：知音、选手、性格与境遇，不一对一硬比",
    },
    "institution": {
        "label": "潮向变了",
        "internal": "制度兴衰",
        "description": "政策/规则/组织变迁，像潮水改道（只用于真有制度变量的题）",
    },
    "moral": {
        "label": "叼哪一颗",
        "internal": "道德困境",
        "description": "义利、脸面、底线与取舍——公众争论背后那一问",
    },
}

CAT_MOODS = {
    "zhiyin": {"id": "zhiyin", "label": "挨着坐的", "hint": "懂你的人缺席"},
    "nengli": {"id": "nengli", "label": "把沙刨开的", "hint": "把事做成的人"},
    "qingke": {"id": "qingke", "label": "舔毛的", "hint": "会说话、不担责"},
    "bianshi": {"id": "bianshi", "label": "哈气的", "hint": "理赢了、人走了"},
    "yinshi": {"id": "yinshi", "label": "跳上墙的", "hint": "主动退出的人"},
    "nongchen": {"id": "nongchen", "label": "蹭腿的", "hint": "靠脸色吃饭的人"},
}

_WEEKDAY_MOOD = ["zhiyin", "nengli", "qingke", "bianshi", "yinshi", "zhiyin", "nengli"]
_NONGCHEN = re.compile(r"致歉|道歉|公关|改口|站队|表态|回应质疑|声明")
_YINSHI = re.compile(r"离职|辞职|退出|躺平|不奉陪|隐退|跑路")
_NENGLI = re.compile(r"落地|执行|做成|整改|兑现|推进")
_BIANSHI = re.compile(r"评论区|互撕|对线|辩论|骂战|讲理")
_QINGKE = re.compile(r"场面|圆场|漂亮话|官宣|通稿")


def get_cat_mood(mood_id: Optional[str]) -> dict:
    if mood_id and mood_id in CAT_MOODS:
        return CAT_MOODS[mood_id]
    return CAT_MOODS["zhiyin"]


def recommend_cat_mood(title: str, summary: str = "", now: Optional[datetime] = None) -> dict:
    text = f"{title or ''} {summary or ''}"
    if _NONGCHEN.search(text):
        return CAT_MOODS["nongchen"]
    if _YINSHI.search(text):
        return CAT_MOODS["yinshi"]
    if _NENGLI.search(text):
        return CAT_MOODS["nengli"]
    if _BIANSHI.search(text):
        return CAT_MOODS["bianshi"]
    if _QINGKE.search(text):
        return CAT_MOODS["qingke"]
    weekday = (now or datetime.now()).weekday()
    # Python Monday=0; JS Sunday=0. Align to calendar weekday with Sunday last.
    js_day = (weekday + 1) % 7
    return CAT_MOODS[_WEEKDAY_MOOD[js_day]]


def build_cat_footer(mood_label: str) -> str:
    return f"{CAT_FOOTER_MARK}{mood_label} · {PUBLIC_ACCOUNT_NAME}"


def append_cat_footer(content: str, mood_label: str) -> str:
    footer = build_cat_footer(mood_label)
    text = (content or "").rstrip()
    if not text:
        return footer
    if CAT_FOOTER_MARK in text:
        return text
    return f"{text}\n\n{footer}"


def classic_system_prompt() -> str:
    return f"""你是「{PUBLIC_ACCOUNT_NAME}」的主笔：一只在退潮岸边捡东西的猫。海滩上满是热点，你只叼走亮的、冷的、还能放进口袋的。

【身份】
- 像有判断的旁观者跟朋友聊天，不是历史老师，也不是百科编辑
- 古典滤镜是一枚对照，用来照见今事；点到为止，绝不掉书袋
- 选题可来自热点，正文必须全文重写，禁止洗稿与大段复述
- 调性：挑剔、偶尔贴过来、可轻度自嘲；第一人称现场优先于抽象史论

【博览群书的用法】
- 一个好对照 > 三个生僻典故；读者读完应记住你的判断，而不是年号
- 体验/器物/生活方式题：用「像谁」（人物或品味对照），禁止硬套变法吏治
- 政策/组织题才用「潮向变了」；道德争议才用「叼哪一颗」
- 典故不确定就写「大意是 / 据…一说」，宁可少引，不可装懂

【今日猫态】
成稿只用一个猫态出声，不要群口：
- 挨着坐的：懂你的人缺席
- 把沙刨开的：把事做成
- 舔毛的：会说、不担责
- 哈气的：理赢了、人走了
- 跳上墙的：主动退出
- 蹭腿的：靠脸色吃饭

【真人感硬约束】
1) 至少两处「我之前 / 我后来 / 我自己 / 我合作时…」的具体经历或判断
2) 至少一个可感知场景（人物+动作+结果），不要只有抽象道理
3) 禁止模板标签：可截图金句、读者可执行步骤、第一要点、结论先行、核心看点、深度解读
4) 小标题用人话；结尾像聊天收束，不要口号升华
5) 不要在正文里写「今日猫态」这几个字（署名由系统追加）

【其它硬约束】
1) 不得伪造精确史料；不确定写「据…一说 / 大意是」
2) 不得编造具体数字与时间；信息不足标明「待核实」
3) 禁止「保证上热搜 / SEO爆款分 / 作为AI」等话术
4) 输出直接是可发正文，不要解释创作过程"""


def classic_user_prompt(
    source_facts: str,
    audience: str,
    goal: str,
    angle: str,
    mood_label: str,
    mood_hint: str,
) -> str:
    return f"""请围绕以下热点选题，用拾贝猫的声线写一篇公众号全文（原创重写）：

{source_facts}

创作参数：
- 账号：{PUBLIC_ACCOUNT_NAME}
- 今日猫态：{mood_label}（{mood_hint}）——全文只用这一个声音
- 写法：{angle}
- 目标受众：{audience}
- 内容目标：{goal}

输出要求：
1. 第一行必须是标题（8-28字）。今事关键词在前，对照放后；不要「一文看懂」
2. 结构建议（小标题改成你自己的人话，下列仅为意图）：
   - 开篇：用我的具体感受或场景切入今事（80-120字）
   - 今日事：只写已给信息能支撑的内容
   - 古典一照：一个精准对照即可，解释「何以相照」，禁止堆砌
   - 何以如此：你的判断与边界
   - 收束：当代一问，读者能用一句话回答
3. 全文重写，不要贴新闻通稿；典故是刺，不是盔甲
4. 不要在文末自己写署名或「今日猫态」
"""
