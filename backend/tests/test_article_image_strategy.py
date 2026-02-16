"""配图策略回归测试。"""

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


def test_build_prompts_respects_max_images_parameter():
    content = "\n\n".join([
        f"## 章节{i}\n这是第{i}节内容，包含足够文字用于配图分析。"
        for i in range(1, 12)
    ])

    prompts = PromptTemplate.build_batch_prompts(
        title="长文测试",
        content=content,
        max_images=7,
    )

    assert len(prompts) == 7
