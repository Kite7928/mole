"""按主题（非新闻）创作公众号文章的共享提示词与质量门禁。

topic 路径（流式生成 / 异步任务）此前是"单次调用 + 极简提示词 + 无质量闸门"，
与"从新闻一键成文"主链路的水准断层明显。这里抽出统一的强提示词构造与质量门禁，
两条 topic 路径共用，消除双水准。

与新闻链路的区别：topic 路径没有原始素材来源，因此不套用"只能使用输入事实"的
硬约束，但仍要求结论先行、结构清晰、给出可执行建议、禁止空话套话。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# 风格文案映射，与 news_create/creator 保持一致的口径
_STYLE_DESCRIPTIONS = {
    "professional": "专业严谨，深度分析",
    "casual": "轻松活泼，通俗易懂",
    "humor": "幽默风趣，生动有趣",
    "story": "故事叙述，情感共鸣",
    "dry_goods": "干货分享，实用至上",
    "opinion": "观点评论，犀利独到",
}


def style_description(style: str) -> str:
    """把风格代号映射成中文写作口径，未知风格回退到专业严谨。"""
    return _STYLE_DESCRIPTIONS.get(style, "专业严谨，深度分析")


# 统一的结尾互动指令，topic 链路与创作台主链路共用，消除"鼓励求转发/禁止求转发"的口径分歧。
# 有效互动的核心：给读者一个能直接对号入座回答的具体问题，而非空泛的求点赞转发。
ENDING_DIRECTIVE = (
    "结尾必须包含两部分：先用一句话收束本文的核心判断；"
    "再抛出一个紧扣本文主题、读者能直接对号入座回答的具体开放式提问"
    "（例如让读者对照文中的判断报出自己的情况或选择）。"
    "禁止使用“你怎么看”“欢迎讨论”“记得点赞转发”这类空泛无信息的收尾。"
)


def build_topic_article_messages(
    topic: str,
    title: Optional[str] = None,
    style: str = "professional",
) -> List[Dict[str, str]]:
    """构造按主题写作的强提示词消息列表。

    Args:
        topic: 写作主题
        title: 可选的既定标题；为空时让模型在正文首行给出标题
        style: 写作风格代号

    Returns:
        可直接传给 unified_ai_service.generate / generate_stream 的 messages
    """
    style_desc = style_description(style)

    system_prompt = """你是一位资深自媒体创作者与内容策略顾问，为微信公众号写作。

【写作理念】
- 内容要有价值：要么提供信息增量，要么提供情绪价值
- 观点要有态度：不人云亦云，敢于表达独立思考
- 表达要有温度：像朋友聊天，但比普通朋友更有见地

【硬约束】
1) 结论先行，不绕圈子
2) 不编造精确数字、时间、引语或研究结论；不确定就用定性表达，不用伪造的量化数据充数
3) 必须给出至少3条可执行建议，并把观点、论证和建议分开
4) 禁止空话套话：不写"随着时代的发展""在这个信息爆炸的时代""未来可期""值得关注"等无信息表达
5) 不要输出"作为AI"等无关表述，输出内容直接可发布
6) 真人感硬约束：
   - 至少两处第一人称经历（我之前/我后来/我自己/我合作时…）
   - 至少一个具体场景（人物+动作+结果），不要只有抽象道理
   - 禁止模板标签：可截图金句、读者可执行步骤、第一要点、结论先行、核心看点、深度解读
   - 小标题用人话，不要目录腔；结尾像聊天收束，不要口号升华"""

    if title:
        title_directive = f'请为既定标题《{title}》撰写正文，标题保持不变。'
        structure_head = "1. 开头用一段结论或场景钩子直接切入（80-150字）"
    else:
        title_directive = "请先拟一个 8-28 字、结论先行或带钩子的标题。"
        structure_head = "1. 第一行必须是标题（8-28字），随后空一行进入正文"

    user_prompt = f"""请围绕以下主题创作一篇公众号文章：

主题：{topic}

创作参数：
- 写作风格：{style_desc}

{title_directive}

输出要求：
{structure_head}
2. 正文用2个以上小标题组织论证，每段不超过3行，适合手机阅读；小标题要像人话
3. 至少给出3条可执行建议，写清"动作+场景+预期结果"
4. 至少两处「我…」的具体经历或判断，并带一个可感知的小场景
5. {ENDING_DIRECTIVE}
6. 字数1200-1800字，Markdown格式，语言自然像真人写作，禁止说明书标签腔"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def build_topic_refine_messages(
    topic: str,
    title: Optional[str],
    style: str,
    draft: str,
    blocking_issues: List[str],
    warnings: List[str],
) -> List[Dict[str, str]]:
    """构造针对质量门禁薄弱项的重写提示词。

    仅用于非流式路径（异步任务 / 正文生成）：流式路径无法在输出后重写，只用强提示词一次成文。
    """
    system_prompt = build_topic_article_messages(topic, title, style)[0]["content"]

    issue_lines = "\n".join(f"- {item}" for item in (blocking_issues + warnings)) or "- 信息密度不足"
    user_prompt = f"""下面这篇按主题创作的文章未通过质量门禁，请高质量重写一次。

需要修复的问题：
{issue_lines}

重写要求：
1) 提高信息密度与论证具体性，用定性判断替代空泛表达
2) 保留同一主题；如已有标题请沿用
3) 至少3条可执行建议，写清动作、场景与预期结果
4) 不得编造数字、时间或引语来充数
5) 强化真人感：至少两处「我之前/我后来/我自己…」；补一个具体场景；删掉可截图金句、第一要点、结论先行等模板标签
6) 输出内容直接可发布，不要解释重写过程

原文：
{draft}"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def should_refine_for_quality(quality: Dict[str, Any]) -> bool:
    """判断是否需要带意见自动重写一次。

    触发条件：
    - 质检 status == blocked，或
    - 真人感维度明显偏弱（human_voice < 55），或
    - 出现真人感相关 blocking/warning
    """
    if not isinstance(quality, dict):
        return False
    if quality.get("status") == "blocked":
        return True

    dimensions = quality.get("dimensions") or {}
    human_voice = dimensions.get("human_voice")
    try:
        if human_voice is not None and float(human_voice) < 55:
            return True
    except (TypeError, ValueError):
        pass

    signals = list(quality.get("blocking_issues") or []) + list(quality.get("warnings") or [])
    keywords = ("真人", "第一人称", "模板腔", "模板")
    return any(any(key in str(item) for key in keywords) for item in signals)


def build_content_refine_messages(
    *,
    title: str,
    topic: str,
    draft: str,
    style: str,
    length_hint: str,
    audience: str,
    goal: str,
    evidence_context: str,
    quality: Dict[str, Any],
) -> List[Dict[str, str]]:
    """写作台 generate-content 路径的带意见重写提示词。"""
    issues = list(quality.get("blocking_issues") or []) + list(quality.get("warnings") or [])
    issue_lines = "\n".join(f"- {item}" for item in issues) or "- 真人感不足，信息偏空"
    metrics = quality.get("metrics") or {}
    dimensions = quality.get("dimensions") or {}

    system_prompt = (
        "你是严谨且有个人声线的中文公众号编辑。"
        "优先修复质检指出的问题，尤其是真人感、信息增量和标题兑现。"
        "不得编造无法核验的数据、研究或权威背书。"
    )
    user_prompt = f"""下面这篇正文未达到发布标准，请按意见重写一次（只输出可发布正文）。

标题：{title}
主题：{topic}
风格：{style}
篇幅：{length_hint}
读者：{audience}
目标：{goal}

已确认材料：
{evidence_context}

质检意见：
{issue_lines}

参考指标：
- human_voice: {dimensions.get('human_voice')}
- first_person_i_count: {metrics.get('first_person_i_count')}
- template_voice_markers: {metrics.get('template_voice_markers')}

重写硬约束：
1. 至少两处第一人称经历（我之前/我后来/我自己/我合作时…）
2. 至少一个具体场景（人物+动作+结果）
3. 删除模板标签：可截图金句、读者可执行步骤、第一要点、结论先行、核心看点、深度解读
4. 保留原标题承诺，补足对应解释与可执行建议
5. 直接输出 Markdown 正文，不要解释过程

原文：
{draft}
"""
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
