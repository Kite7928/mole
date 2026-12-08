from app.services.shibeimao_voice import (
    PUBLIC_ACCOUNT_NAME,
    append_cat_footer,
    recommend_cat_mood,
)


def test_apology_topic_uses_nongchen():
    mood = recommend_cat_mood("某公司深夜致歉声明", "公关改口")
    assert mood["id"] == "nongchen"
    assert mood["label"] == "蹭腿的"


def test_footer_appends_once():
    body = "正文第一段"
    once = append_cat_footer(body, "舔毛的")
    twice = append_cat_footer(once, "舔毛的")
    assert PUBLIC_ACCOUNT_NAME in once
    assert once.count("今日猫态：") == 1
    assert twice == once
