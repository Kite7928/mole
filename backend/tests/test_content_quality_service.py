from app.services.content_quality_service import content_quality_service


def test_substantive_article_passes_value_gate():
    content = """
## 问题不是读得少，而是没有留下判断

我之前读完一本书，往往只记住了结论，却说不清作者用了什么证据。后来才懂：真正有效的阅读，需要把观点、证据和自己的疑问分开。

## 一个可以当晚执行的三步法

我自己现在就这么做。第一步，通读一节后写下一句作者的核心判断。第二步，圈出支撑判断的事实或例子。第三步，用自己的经历写一个反例，检查这条判断适用到哪里。

## 为什么这样做有效

这套方法把“我看懂了”的感觉变成可检查的笔记。第二天复盘时，只要看判断、证据和反例是否对应，就能发现理解中的空白，也能为写作积累可复用的材料。你如果只收藏不落笔，过一周基本会忘。

## 今晚你可以先做这一步

选择十页内容，完成三栏笔记；明天用五分钟复述；一周后删掉无法解释的摘抄，只保留真正形成判断的部分。
"""

    report = content_quality_service.evaluate(
        title="成年人如何把阅读变成可复用的判断力",
        summary="用判断、证据和反例三栏笔记，把阅读结果转化为可复盘、可写作的材料。",
        content=content,
        source_url="https://example.com/source",
    )

    assert report["status"] in {"pass", "warning"}
    assert report["score"] >= 70
    assert report["blocking_issues"] == []
    assert report["dimensions"]["relevance"] >= 60
    assert "human_voice" in report["dimensions"]
    assert report["dimensions"]["human_voice"] >= 50


def test_template_filler_does_not_receive_high_score():
    content = (
        "## 核心观点\n\n"
        "随着时代的发展，这个问题越来越值得关注。未来可期，我们要抓住机遇。\n\n"
        "## 深度分析\n\n"
        "总而言之，这是一件很重要的事情，值得每个人认真思考。\n\n"
        "## 总结\n\n"
        "让我们一起努力，共同迎接更加美好的未来。"
    )

    report = content_quality_service.evaluate(
        title="古文阅读如何提升现代人的表达能力",
        summary="一篇关于阅读的文章",
        content=content,
    )

    assert report["score"] < 70
    assert report["status"] == "blocked"
    assert any("信息" in item or "空泛" in item for item in report["blocking_issues"])


def test_template_voice_without_first_person_is_flagged():
    content = """
## 第一要点：建立框架

可截图金句：方法比努力更重要。读者可执行步骤如下所示，先完成清单再优化。

## 第二要点：深度解读

结论先行。核心看点在于结构，深度解读之后你会发现值得注意的是细节。

## 第三要点：行动清单

行动清单包含三步：准备、执行、复盘。如下所示，按顺序完成即可提升效率。
""" + "补充足够长度以通过字数门禁，说明方法边界与适用场景，避免空泛。" * 8

    report = content_quality_service.evaluate(
        title="三步建立可复用的学习框架",
        summary="用框架、清单和复盘把学习变成可检查的动作，而不是只收藏方法。",
        content=content,
    )

    assert "human_voice" in report["dimensions"]
    assert report["dimensions"]["human_voice"] < 55
    assert report["metrics"]["first_person_i_count"] == 0
    assert len(report["metrics"]["template_voice_markers"]) >= 2
    assert report["status"] in {"blocked", "warning"}
    assert any("真人" in item or "第一人称" in item or "模板" in item for item in (report["blocking_issues"] + report["warnings"]))


def test_human_voice_article_scores_higher_on_voice_dimension():
    content = """
## 我后来只记住一句话

我之前也喜欢收藏方法，转头就忘。后来才懂：真正留下的不是金句，而是自己用过一次的判断。

## 先测你自己

我自己偏慢热。你如果也是，别急着否定冲得快的人——尺子不同，人就看歪。

## 今晚只用做一件事

选一个你最近卡住的问题，写下「我刚才的第一反应是什么」。明天对照一次，通常半句就够。
""" + "再补一点具体场景：上周我和朋友复盘项目，就是因为先说清第一反应，沟通才没有翻车。" * 3

    report = content_quality_service.evaluate(
        title="别再收藏方法了，先写下你的第一反应",
        summary="用第一反应记录把方法变成自己的判断，适合总收藏却用不起来的人。",
        content=content,
    )

    assert report["dimensions"]["human_voice"] >= 60
    assert report["metrics"]["first_person_i_count"] >= 2
    assert report["metrics"]["scene_hit_count"] >= 1
    assert report["blocking_issues"] == [] or not any("真人" in item or "第一人称" in item for item in report["blocking_issues"])


def test_padded_first_person_without_scene_scores_lower_than_real_voice():
    """机械插入「我之前」但无场景，不应轻松拿到高 human_voice。"""
    padded = (
        "## 概述\n\n我之前。我之前。方法很重要，结构很重要，效率很重要。\n\n"
        "## 展开\n\n我之前。继续空泛论述框架与清单。\n\n"
        "## 结尾\n\n我之前。记得执行。\n"
    ) + "补充长度用于通过字数门禁，仍然没有具体时间地点人物动作。" * 12

    real = """
## 我后来只记住一句话
我之前也喜欢收藏方法，转头就忘。上周和朋友复盘时才发现，真正留下的是用过一次的判断。
## 先测你自己
我自己偏慢热。你如果也是，别急着用自己的尺子量别人。
## 今晚只用做一件事
写下你的第一反应，明天对照一次。
""" + "再补场景：那天晚上沟通没有翻车，因为先说清口头禅和边界。" * 3

    padded_score = content_quality_service.evaluate(
        title="方法框架清单",
        summary="讨论方法与结构，但缺少可感场景。",
        content=padded,
    )["dimensions"]["human_voice"]
    real_score = content_quality_service.evaluate(
        title="别再收藏方法了",
        summary="用第一反应记录把方法变成自己的判断。",
        content=real,
    )["dimensions"]["human_voice"]

    assert real_score > padded_score
    assert padded_score < 70


def test_unverified_authority_claim_is_blocked_without_source():
    content = """
## 结论
人民日报推荐了这套方法，专家指出它能让90%的人在七天内显著提升阅读效率。

## 方法
每天阅读十分钟，记录一个观点，再写下一条行动建议。这个方法简单直接，适合大多数成年人。

## 行动
今晚选择一篇文章开始练习，明天复盘自己的记录。
"""

    report = content_quality_service.evaluate(
        title="七天提升阅读效率的方法",
        summary="介绍一个快速提升阅读效率的方法。",
        content=content,
        source_url=None,
    )

    assert report["status"] == "blocked"
    assert any("来源" in item or "权威" in item for item in report["blocking_issues"])


def test_assess_source_alignment_passes_full_structure():
    content = (
        "### 一句话结论\n"
        "开源模型的本地部署正在把配图成本降到接近零。\n\n"
        "### 事实层：发生了什么\n"
        "根据来源摘要，团队把默认图源切换到免费的开源方案。\n\n"
        "### 洞察层：真正值得关注的变量\n"
        "反常识的地方在于，画质瓶颈其实来自提示词工程而非模型本身。\n\n"
        "### 行动清单\n"
        "第一步，本周先把提示词改成英文。第二步，建议在设置里开启增强。第三步，可以按场景挑选图源。\n\n"
        "### 评论区引导\n"
        "你更看重出图速度还是画质？\n"
    ) + "补充说明，保证正文长度达到门禁要求。" * 40

    report = content_quality_service.assess_source_alignment(
        content=content,
        source_text="开源模型 本地部署 配图成本 提示词工程",
    )

    assert set(report.keys()) >= {"total", "dimensions", "mandatory", "qualified"}
    assert report["mandatory"]["has_conclusion"] is True
    assert report["mandatory"]["has_action_list"] is True
    assert report["qualified"] is True


def test_assess_source_alignment_blocks_short_unstructured_text():
    report = content_quality_service.assess_source_alignment(
        content="随便写了几句话，没有结构也没有行动建议。",
        source_text="开源模型 本地部署",
    )

    assert report["qualified"] is False
    assert report["mandatory"]["min_length"] is False
