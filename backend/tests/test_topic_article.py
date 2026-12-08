"""按主题创作的共享强提示词构造测试。"""

from app.services.topic_article import (
    build_content_refine_messages,
    build_topic_article_messages,
    build_topic_refine_messages,
    should_refine_for_quality,
    style_description,
)


def test_style_description_falls_back_to_professional():
    assert style_description("professional") == "专业严谨，深度分析"
    assert style_description("不存在的风格") == "专业严谨，深度分析"


def test_build_messages_without_title_requires_first_line_title():
    messages = build_topic_article_messages(topic="古人如何读书", style="story")

    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    # 无标题时要求正文首行给出标题
    assert "第一行必须是标题" in messages[1]["content"]
    assert "古人如何读书" in messages[1]["content"]
    # 强约束：禁止空话套话 + 真人感
    assert "禁止空话套话" in messages[0]["content"]
    assert "真人感硬约束" in messages[0]["content"]


def test_build_messages_with_title_keeps_it_fixed():
    messages = build_topic_article_messages(
        topic="夜读的乐趣",
        title="一盏灯，一卷书",
        style="professional",
    )

    assert "《一盏灯，一卷书》" in messages[1]["content"]
    assert "标题保持不变" in messages[1]["content"]


def test_refine_messages_embed_issues_and_draft():
    refine = build_topic_refine_messages(
        topic="夜读的乐趣",
        title="一盏灯，一卷书",
        style="professional",
        draft="这是一篇待重写的草稿。",
        blocking_issues=["正文空泛表达过多"],
        warnings=["缺少可执行建议"],
    )

    user_content = refine[1]["content"]
    assert "正文空泛表达过多" in user_content
    assert "缺少可执行建议" in user_content
    assert "这是一篇待重写的草稿。" in user_content
    assert "强化真人感" in user_content
    # system 提示词与首次创作同源
    assert refine[0]["content"] == build_topic_article_messages(
        "夜读的乐趣", "一盏灯，一卷书", "professional"
    )[0]["content"]


def test_should_refine_for_quality_triggers_on_blocked_or_weak_voice():
    assert should_refine_for_quality({"status": "blocked", "dimensions": {}}) is True
    assert should_refine_for_quality({
        "status": "warning",
        "dimensions": {"human_voice": 40},
        "warnings": [],
        "blocking_issues": [],
    }) is True
    assert should_refine_for_quality({
        "status": "pass",
        "dimensions": {"human_voice": 80},
        "warnings": ["第一人称经历偏少"],
        "blocking_issues": [],
    }) is True
    assert should_refine_for_quality({
        "status": "pass",
        "dimensions": {"human_voice": 78},
        "warnings": ["摘要过短"],
        "blocking_issues": [],
    }) is False


def test_build_content_refine_messages_include_voice_metrics():
    quality = {
        "blocking_issues": ["正文几乎没有第一人称经历"],
        "warnings": ["真人感偏弱"],
        "dimensions": {"human_voice": 32},
        "metrics": {"first_person_i_count": 0, "template_voice_markers": ["可截图金句"]},
    }
    messages = build_content_refine_messages(
        title="测试标题",
        topic="测试主题",
        draft="原文草稿",
        style="专业",
        length_hint="1200-1800字",
        audience="创作者",
        goal="有判断",
        evidence_context="无",
        quality=quality,
    )
    user = messages[1]["content"]
    assert "第一人称经历" in user
    assert "可截图金句" in user
    assert "原文草稿" in user
    assert "human_voice" in user
