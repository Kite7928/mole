import pytest

from app.services.gzh_theme_service import (
    gzh_theme_service,
    apply_underline_marks,
    get_theme,
    load_theme_css,
    list_themes,
    validate_gzh_html,
    wrap_with_nice,
)


def test_list_themes_contains_doocs_and_gzh_design():
    themes = list_themes()
    ids = {item["id"] for item in themes}
    assert "default" in ids
    assert "red-white" in ids
    assert "graphite" in ids
    assert "zen" in ids
    assert "olive" in ids
    assert "violet" in ids
    # 新增的两套 gzh-design 摸鱼系主题
    assert "moyu-green" in ids
    assert "moyu-ticket" in ids


def test_moyu_green_is_recommended_first():
    """摸鱼绿为默认推荐，且位列主题清单首位。"""
    themes = list_themes()
    assert themes[0]["id"] == "moyu-green"
    assert themes[0]["recommended"] is True


def test_theme_metadata_has_underline_and_scenarios():
    """每套主题都应带非空下划线 CSS 与适用场景（skill theme-index 抽入字段）。"""
    for item in list_themes():
        assert item["underline"].strip(), f"{item['id']} 缺下划线 CSS"
        assert item["scenarios"].strip(), f"{item['id']} 缺适用场景"


def test_theme_alias_and_css_load():
    assert get_theme("blue").id == "default"
    assert get_theme("purple").id == "violet"
    # 摸鱼系别名对齐到新主题
    assert get_theme("green").id == "moyu-green"
    assert get_theme("emerald").id == "moyu-green"
    assert get_theme("ticket").id == "moyu-ticket"
    css = load_theme_css("red-white")
    assert "#nice" in css
    assert len(css) > 100
    # 新主题 CSS 可加载
    assert "#nice" in load_theme_css("moyu-green")
    assert "#nice" in load_theme_css("moyu-ticket")


def test_apply_underline_marks_plusplus_and_u_tag():
    """显式下划线标记 ++文字++ 与 <u> 转成带主题下划线的样式。"""
    css = "border-bottom:2px solid #A7F3D0;font-weight:600;"
    out = apply_underline_marks("<p>这是++重点短语++结尾</p>", css)
    assert "重点短语" in out
    assert "border-bottom:2px solid #A7F3D0" in out
    # <u> 标签补主题样式
    out_u = apply_underline_marks("<p>含<u>下划线</u>词</p>", css)
    assert "border-bottom:2px solid #A7F3D0" in out_u


def test_apply_underline_marks_skips_code():
    """代码/行内代码内的 ++ 不应被当作下划线标记。"""
    css = "border-bottom:2px solid #A7F3D0;font-weight:600;"
    out = apply_underline_marks("<p><code>a++b++c</code></p>", css)
    assert "border-bottom" not in out


def test_wrap_and_validate():
    wrapped = wrap_with_nice("<p>你好世界</p>" * 5)
    assert 'id="nice"' in wrapped
    result = validate_gzh_html(wrapped)
    assert "char_count" in result
    assert result["pass"] is True


@pytest.mark.asyncio
async def test_render_with_theme_inline():
    md = "## 标题\n\n这是一段用于测试的正文内容，长度需要稍微长一点。\n\n- 要点一\n- 要点二"
    html = gzh_theme_service.render_fragment_with_theme(md, "default", inline_css=True)
    assert "标题" in html or "h2" in html.lower()
    assert "要点" in html
