"""配图策略回归测试。"""

import pytest
from bs4 import BeautifulSoup
from unittest.mock import AsyncMock

from app.services.prompt_templates import PromptTemplate
from app.services.article_image_service import ArticleImageService


def test_analyze_images_guarantees_2_to_3_paragraph_images_without_h2():
    content = (
        "第一段内容用于引入主题，描述问题背景与用户痛点，保证有足够文本长度。\n\n"
        "第二段内容用于展开分析，加入案例与方法细节，保持信息密度与可读性。\n\n"
        "第三段内容用于给出可执行建议，强调步骤和预期收益，便于读者行动。\n\n"
        "第四段内容用于总结复盘，形成闭环并引导互动，确保文章结构完整。"
    )

    suggestions = PromptTemplate.analyze_article_for_images(content, max_images=4)
    paragraph_items = [item for item in suggestions if item["type"] == "paragraph"]

    assert suggestions[0]["type"] == "cover"
    assert len(paragraph_items) == 3


def test_analyze_images_fill_when_h2_is_insufficient():
    content = (
        "## 章节一\n"
        "这一节介绍核心概念和结论，并给出必要上下文，帮助读者建立理解框架。\n\n"
        "没有标题的段落也需要插图支持，确保文章中段与结尾都具备视觉锚点。\n\n"
        "补充段落继续展开细节说明，避免图文比例失衡，提升阅读完成率。"
    )

    suggestions = PromptTemplate.analyze_article_for_images(content, max_images=4)
    paragraph_items = [item for item in suggestions if item["type"] == "paragraph"]

    assert len(paragraph_items) == 3
    assert paragraph_items[0]["title"] == "章节一"


def test_insert_paragraph_images_fallback_without_h2():
    service = ArticleImageService()
    content = (
        "开头段落说明背景信息，并交代核心问题。\n\n"
        "中间段落给出方法拆解与案例对比。\n\n"
        "结尾段落给出行动建议与复盘要点。"
    )
    images = [
        {"url": "uploads/paragraph_a.jpg"},
        {"url": "uploads/paragraph_b.jpg"},
    ]

    updated = service._insert_paragraph_images(content, images)

    assert "uploads/paragraph_a.jpg" in updated
    assert "uploads/paragraph_b.jpg" in updated
    assert updated.count("![段落配图](") >= 2


def test_analyze_images_spreads_across_long_headings():
    content = (
        "## 开篇背景\n内容A\n\n"
        "## 核心问题\n内容B\n\n"
        "## 方法拆解\n内容C\n\n"
        "## 数据验证\n内容D\n\n"
        "## 风险提示\n内容E\n\n"
        "## 结论行动\n内容F"
    )

    suggestions = PromptTemplate.analyze_article_for_images(content, max_images=4)
    paragraph_titles = [item["title"] for item in suggestions if item["type"] == "paragraph"]

    assert len(paragraph_titles) == 3
    assert "开篇背景" in paragraph_titles
    assert "结论行动" in paragraph_titles


def test_insert_paragraph_images_spreads_over_h2_sections():
    service = ArticleImageService()
    content = (
        "## 第一节\n说明一\n\n"
        "## 第二节\n说明二\n\n"
        "## 第三节\n说明三\n\n"
        "## 第四节\n说明四\n\n"
        "## 第五节\n说明五"
    )
    images = [
        {"url": "uploads/paragraph_1.jpg"},
        {"url": "uploads/paragraph_2.jpg"},
    ]

    updated = service._insert_paragraph_images(content, images)

    first_anchor = updated.find("## 第一节")
    first_image = updated.find("uploads/paragraph_1.jpg")
    last_anchor = updated.find("## 第五节")
    last_image = updated.find("uploads/paragraph_2.jpg")

    assert first_anchor >= 0 and first_image > first_anchor
    assert last_anchor >= 0 and last_image > last_anchor


def test_analyze_html_sections_uses_heading_and_paragraph_text():
    content = (
        "<h2>为什么古人重视夜读</h2>"
        "<p>夜晚书房里，读书人对着竹简和线装书逐字批注，窗外细雨，灯光温暖。</p>"
        "<h2>可以照着做的方法</h2>"
        "<p>先通读，再圈点关键词，最后把疑问写在页边，第二天集中核对。</p>"
    )

    suggestions = PromptTemplate.analyze_article_for_images(content, max_images=3)
    paragraph_items = [item for item in suggestions if item["type"] == "paragraph"]

    assert [item["title"] for item in paragraph_items] == ["为什么古人重视夜读", "可以照着做的方法"]
    assert "竹简" in paragraph_items[0]["description"]
    assert "圈点关键词" in paragraph_items[1]["description"]


def test_insert_paragraph_images_preserves_html_format():
    service = ArticleImageService()
    content = (
        "<h2>第一节</h2><p>第一节正文，介绍书房中的阅读场景。</p>"
        "<h2>第二节</h2><p>第二节正文，给出可以执行的方法。</p>"
    )
    images = [
        {"url": "uploads/paragraph_1.jpg", "position": "paragraph_1", "paragraph_title": "第一节"},
        {"url": "uploads/paragraph_2.jpg", "position": "paragraph_2", "paragraph_title": "第二节"},
    ]

    updated = service._insert_paragraph_images(content, images)

    soup = BeautifulSoup(updated, "html.parser")
    image_sources = [image.get("src") for image in soup.select("figure.article-inline-image img")]

    assert image_sources == ["uploads/paragraph_1.jpg", "uploads/paragraph_2.jpg"]
    assert "![段落配图]" not in updated


def test_build_prompts_respects_max_images_parameter():
    # 内容需达到 2500~4000 字档（最优配图数 7），才能真正检验 max_images 上限；
    # 原测试内容仅约 260 字，密度规则下最优 2 张，与断言 7 冲突（基线即失败）。
    long_paragraph = "这一节详细展开核心方法，包含足够的案例、步骤和边界说明文字，" * 12
    content = "\n\n".join([
        f"## 章节{i}\n{long_paragraph}"
        for i in range(1, 12)
    ])

    prompts = PromptTemplate.build_batch_prompts(
        title="长文测试",
        content=content,
        max_images=7,
    )

    assert len(prompts) == 7


def test_parse_english_prompts_handles_code_fence_and_padding():
    content = (
        "```json\n"
        '["a cozy study at night", "a reader annotating bamboo slips"]\n'
        "```"
    )
    parsed = ArticleImageService._parse_english_prompts(content, expected=3)

    assert parsed[0] == "a cozy study at night"
    assert parsed[1] == "a reader annotating bamboo slips"
    # 数量不足时补齐到 expected，保证与输入一一对应
    assert len(parsed) == 3
    assert parsed[2] == ""


def test_parse_english_prompts_returns_empty_on_garbage():
    assert ArticleImageService._parse_english_prompts("not json at all", expected=2) == []
    assert ArticleImageService._parse_english_prompts("", expected=2) == []


@pytest.mark.asyncio
async def test_rewrite_prompts_to_english_updates_in_place(monkeypatch):
    service = ArticleImageService()
    prompts = [
        {"prompt": "微信公众号横版封面，文章《古人夜读》", "suggested_position": "cover", "tongyi_style": "<photography>"},
        {"prompt": "正文配图，章节《读书方法》", "suggested_position": "paragraph_1", "paragraph_title": "读书方法", "tongyi_style": "<photography>"},
    ]

    fake_response = type("R", (), {"content": '["night study scene", "reader taking notes"]'})()
    monkeypatch.setattr(
        "app.services.unified_ai_service.unified_ai_service.generate",
        AsyncMock(return_value=fake_response),
    )

    await service._rewrite_prompts_to_english(prompts)

    assert prompts[0]["prompt"] == "night study scene"
    assert prompts[1]["prompt"] == "reader taking notes"
    # 英文化后清空通义风格标签，保留中文原文备查
    assert prompts[0]["tongyi_style"] is None
    assert prompts[0]["prompt_zh"] == "微信公众号横版封面，文章《古人夜读》"


@pytest.mark.asyncio
async def test_rewrite_prompts_to_english_falls_back_on_error(monkeypatch):
    service = ArticleImageService()
    original = "微信公众号横版封面，文章《古人夜读》"
    prompts = [{"prompt": original, "suggested_position": "cover", "tongyi_style": "<photography>"}]

    monkeypatch.setattr(
        "app.services.unified_ai_service.unified_ai_service.generate",
        AsyncMock(side_effect=RuntimeError("no provider")),
    )

    await service._rewrite_prompts_to_english(prompts)

    # 失败必须回退到中文原文，且不破坏原有字段
    assert prompts[0]["prompt"] == original
    assert "prompt_zh" not in prompts[0]


def test_replace_paragraph_image_markdown_by_ordinal():
    service = ArticleImageService()
    content = (
        "正文一\n\n![段落配图](uploads/old_1.jpg)\n\n"
        "正文二\n\n![段落配图](uploads/old_2.jpg)\n\n正文三"
    )

    updated, replaced = service._replace_paragraph_image(content, ordinal=2, new_url="uploads/new_2.jpg")

    assert replaced is True
    # 只替换第 2 张，第 1 张保持不变
    assert "uploads/old_1.jpg" in updated
    assert "uploads/new_2.jpg" in updated
    assert "uploads/old_2.jpg" not in updated


def test_replace_paragraph_image_html_by_ordinal():
    service = ArticleImageService()
    content = (
        '<h2>第一节</h2><figure class="article-inline-image"><img src="uploads/old_1.jpg"/></figure>'
        '<h2>第二节</h2><figure class="article-inline-image"><img src="uploads/old_2.jpg"/></figure>'
    )

    updated, replaced = service._replace_paragraph_image(content, ordinal=1, new_url="uploads/new_1.jpg")

    soup = BeautifulSoup(updated, "html.parser")
    sources = [img.get("src") for img in soup.select("figure.article-inline-image img")]

    assert replaced is True
    assert sources == ["uploads/new_1.jpg", "uploads/old_2.jpg"]


def test_replace_paragraph_image_returns_false_when_ordinal_missing():
    service = ArticleImageService()
    content = "正文一\n\n![段落配图](uploads/old_1.jpg)\n\n正文二"

    updated, replaced = service._replace_paragraph_image(content, ordinal=3, new_url="uploads/new.jpg")

    # 序号超出现有图片数量时不替换，交由调用方回退按结构插入
    assert replaced is False
    assert updated == content
