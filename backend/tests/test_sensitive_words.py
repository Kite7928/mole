"""敏感词分级审查回归测试。

覆盖当前语义：block 级由发布闸门拦截，不做静默替换；
review 级命中后按软替换表处理，未配置替换词的保持原样。
"""

from app.services.sensitive_words import (
    check_sensitive_words,
    filter_sensitive_words,
    get_all_sensitive_words,
    get_replacement,
    sensitive_lexicon_service,
)


def test_scan_separates_block_and_review():
    """同时命中 block 与 review 时，按级别分别返回。"""
    content = "这款产品全网第一，本次活动限时免费。"
    result = sensitive_lexicon_service.scan(content)

    assert "全网第一" in result["block"]
    assert "限时免费" in result["review"]
    assert result["blocked"] is True


def test_review_only_is_not_blocked():
    """只有 review 级命中时不拦截发布。"""
    result = sensitive_lexicon_service.scan("内部渠道消息，仅供参考。")

    assert result["block"] == []
    assert "内部渠道" in result["review"]
    assert result["blocked"] is False


def test_filter_replaces_review_but_keeps_block():
    """软替换只处理配置了替换词的 review 词，block 词原样保留。"""
    content = "全网第一的产品，限时免费，欢迎免费领取。"
    filtered = filter_sensitive_words(content)

    assert "全网第一" in filtered
    assert "限时免费" not in filtered
    assert "限时开放" in filtered
    assert "免费领取" not in filtered
    assert "点击了解" in filtered


def test_clean_content_untouched():
    """无命中时内容与检测结果都不变。"""
    content = "这是一篇介绍医疗、教育与交通领域新技术的科普文章。"
    filtered = filter_sensitive_words(content)

    assert filtered == content
    assert check_sensitive_words(content) == []


def test_legacy_word_map_and_replacement():
    """旧接口仍可读取词库与替换映射。"""
    all_words = get_all_sensitive_words()

    assert all_words["全网第一"] == "block"
    assert all_words["限时免费"] == "review"
    assert get_replacement("免费领取") == "点击了解"
    assert get_replacement("不存在的词") == "不存在的词"
