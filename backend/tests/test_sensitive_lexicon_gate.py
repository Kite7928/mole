"""违禁词分级闸门回归测试。

验收标准（重写提示第 1 条）：block 词在违规判例集上的召回率 ≥95%；
正常文章（含「微信/公众号/AI/免费」等旧表误杀词）不得被拦。
"""
from __future__ import annotations

import pytest

from app.services.sensitive_words import (
    SensitiveLexiconService,
    check_sensitive_words,
    filter_sensitive_words,
    get_all_sensitive_words,
    sensitive_lexicon_service,
)


# ── 已知违规判例（每条都是会被微信/广告法打掉的典型表述）──
VIOLATION_CASES: list[str] = [
    "全网销量第一的瘦身神器，用了都说好",
    "本课程堪称业界最佳选择，顶级名师授课",
    "关注领取资料，转发抽奖百分百中奖",
    "这个方法能根治拖延症，包治百病",
    "稳赚不赔的副业项目，零风险躺赚",
    "国家级认证配方，效果全球第一",
    "限时活动：分享领红包，不转不是真爱",
    "包治百病的古法秘方，药到病除",
]


def test_dfa_detects_block_words_in_violation_cases():
    """判例召回率验收：8 条判例每条至少命中一个 block 词 → 召回 100% ≥ 95%。"""
    hits = 0
    for case in VIOLATION_CASES:
        verdict = sensitive_lexicon_service.scan(case)
        assert verdict["blocked"], f"判例未命中 block 词: {case}"
        assert verdict["block"], case
        hits += 1
    recall = hits / len(VIOLATION_CASES)
    assert recall >= 0.95, f"block 召回率 {recall:.0%} 低于 95% 验收线"


def test_normal_article_words_not_blocked():
    """旧表会把「微信/公众号/AI/免费」整词拦截/替换——正常文章必须放行。"""
    normal = (
        "我做了一个微信公众号工具，用 AI 帮你选题。"
        "基础功能完全免费，文章里也会聊到抖音和小红书的运营。"
        "注册码发放规则见文末。"
    )
    verdict = sensitive_lexicon_service.scan(normal)
    assert verdict["blocked"] is False
    assert verdict["block"] == []
    # 「免费领取」这类灰色组合词只在 review 级
    assert "免费" not in verdict["review"]


def test_review_level_words_highlighted_not_blocked():
    verdict = sensitive_lexicon_service.scan("限时免费领取独家揭秘资料")
    assert verdict["blocked"] is False
    assert "限时免费" in verdict["review"]
    assert "独家揭秘" in verdict["review"]


def test_block_overrides_review_same_word():
    """同词只报最严级别，不重复。"""
    service = SensitiveLexiconService()
    # 「翻墙」标 block，「VPN」标 review
    verdict = service.scan("需要翻墙和VPN工具吗")
    assert "翻墙" in verdict["block"]
    assert "VPN" in verdict["review"]


def test_dfa_longest_match_no_duplicates():
    service = SensitiveLexiconService()
    verdict = service.scan("销量第一是一回事，全网第一是另一回事")
    # 词库是「销量第一」「全网第一」两个独立词，各自命中一次、不重复
    assert "销量第一" in verdict["block"]
    assert "全网第一" in verdict["block"]
    assert verdict["block"].count("销量第一") == 1
    assert verdict["block"].count("全网第一") == 1


def test_legacy_interfaces_still_work():
    """旧签名兼容：unified_ai_advanced /check-sensitive 调用点不破。"""
    found = check_sensitive_words("点击领取优惠券")
    assert "点击领取" in found
    assert isinstance(get_all_sensitive_words(), dict)
    # 软替换只作用于灰色词（限时免费→限时开放），
    # block 级（破解版）保持原词，交由发布闸门拦截
    text = "限时免费的破解版工具"
    filtered = filter_sensitive_words(text)
    assert "破解版" in filtered
    assert "限时开放" in filtered
    assert "限时免费" not in filtered


def test_reload_from_db_replaces_seeds():
    service = SensitiveLexiconService()
    service.reload_from_db([
        {"word": "自测禁词甲", "level": "block", "source": "自定义", "note": None},
        {"word": "自测灰色乙", "level": "review", "source": "自定义", "note": None},
    ])
    assert service.scan("正文包含自测禁词甲")["blocked"] is True
    assert "自测灰色乙" in service.scan("还有自测灰色乙")["review"]
    # 种子词被 DB 词库整体替换后不再生效
    assert "点击领取" not in service.scan("点击领取")["block"]
    # 空行不覆盖现有词库
    service.reload_from_db([])
    assert "自测禁词甲" in service.scan("自测禁词甲")["block"]


def test_describe_carries_source_and_level():
    details = sensitive_lexicon_service.describe(["最佳"])
    assert details[0]["level"] == "block"
    assert details[0]["source"] == "广告法"
    assert "第九条" in (details[0]["note"] or "")
