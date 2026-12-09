"""
公众号排版主题服务

融合：
- doocs/md 的「#nice 容器 + 内联 CSS」渲染思路
- gzh-design-skill 的主题规范（graphite / red-white / zen / olive）
- 本项目品牌 violet 与既有 wechat_style 兼容

不直接依赖外部仓库运行时；主题 CSS 以自维护文件形式放在 templates/gzh_themes。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from bs4 import BeautifulSoup

from ..core.logger import logger

THEMES_DIR = Path(__file__).resolve().parent.parent / "templates" / "gzh_themes"


@dataclass(frozen=True)
class GzhThemeMeta:
    id: str
    name: str
    description: str
    family: str  # doocs | gzh-design | project
    primary: str
    background: str
    text: str
    recommended: bool = False
    css_file: str = ""
    # gzh-design-skill theme-index 抽入的规范字段
    underline_css: str = ""  # 正文关键词下划线 CSS（skill 的核心特色）
    scenarios: str = ""  # 结构化适用题材，驱动前端展示与推荐

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "family": self.family,
            "recommended": self.recommended,
            "underline": self.underline_css,
            "scenarios": self.scenarios,
            "colors": {
                "primary": self.primary,
                "background": self.background,
                "text": self.text,
            },
        }


THEME_CATALOG: list[GzhThemeMeta] = [
    # 新增的 moyu-green / moyu-ticket 取 gzh-design-skill theme-index 色值；
    # 其余主题保留项目既有主色与调色板，下划线色取各主题自身浅色，不改动原风格
    GzhThemeMeta(
        id="moyu-green",
        name="摸鱼绿",
        description="gzh-design 摸鱼绿，卡片丰富、信息密度高（默认推荐）",
        family="gzh-design",
        primary="#059669",
        background="#ffffff",
        text="#333333",
        recommended=True,
        css_file="moyu-green.css",
        underline_css="border-bottom:2px solid #A7F3D0;font-weight:600;",
        scenarios="教程、测评、清单、工具盘点、知识整理",
    ),
    GzhThemeMeta(
        id="red-white",
        name="古典红白",
        description="gzh-design red-white，经典编辑风、红色克制点睛",
        family="gzh-design",
        primary="#8b1a1a",
        background="#fffef9",
        text="#2c2c2c",
        css_file="red-white.css",
        underline_css="border-bottom:2px solid #d4a59a;font-weight:600;",
        scenarios="深度分析、观点、力量感话题",
    ),
    GzhThemeMeta(
        id="graphite",
        name="石墨极简",
        description="gzh-design graphite-minimal，极简克制、全灰阶",
        family="gzh-design",
        primary="#4a5568",
        background="#ffffff",
        text="#2b2b2b",
        css_file="graphite.css",
        underline_css="border-bottom:2px solid #a0aec0;font-weight:600;",
        scenarios="设计、科技评论、专业观点、高端品牌",
    ),
    GzhThemeMeta(
        id="zen",
        name="留白禅意",
        description="gzh-design zen-whitespace，呼吸感最强、慢阅读",
        family="gzh-design",
        primary="#6b7280",
        background="#ffffff",
        text="#333333",
        css_file="zen.css",
        underline_css="border-bottom:1.5px solid #d1d5db;font-weight:500;",
        scenarios="禅意冥想、极简生活、深度随笔、艺术留白",
    ),
    GzhThemeMeta(
        id="moyu-ticket",
        name="摸鱼票据",
        description="gzh-design 摸鱼票据，票据/门票视觉隐喻、星级评分+硬阴影卡片",
        family="gzh-design",
        primary="#059669",
        background="#ffffff",
        text="#333333",
        css_file="moyu-ticket.css",
        underline_css="border-bottom:2px solid #A7F3D0;font-weight:600;",
        scenarios="测评、工具对比、创意评测",
    ),
    GzhThemeMeta(
        id="olive",
        name="橄榄手记",
        description="gzh-design olive-journal，编辑部内刊质感、信息密度偏高",
        family="gzh-design",
        primary="#5c6b3a",
        background="#fbfaf6",
        text="#3d3a32",
        css_file="olive.css",
        underline_css="border-bottom:2px solid #b7c49a;font-weight:600;",
        scenarios="内刊手记、深度评测、案例复盘、系统性说明文档",
    ),
    GzhThemeMeta(
        id="default",
        name="经典蓝",
        description="doocs 经典公众号蓝，稳妥通用兜底",
        family="doocs",
        primary="#576b95",
        background="#ffffff",
        text="#3f3f3f",
        css_file="default.css",
        underline_css="border-bottom:2px solid #c6d0e6;font-weight:600;",
        scenarios="通用、无明显题材倾向时的兜底",
    ),
    GzhThemeMeta(
        id="violet",
        name="品牌紫",
        description="与写作台主色一致的品牌主题",
        family="project",
        primary="#7c3aed",
        background="#ffffff",
        text="#334155",
        css_file="violet.css",
        underline_css="border-bottom:2px solid #ddd6fe;font-weight:600;",
        scenarios="品牌调性优先、与写作台主色统一",
    ),
]

_THEME_BY_ID = {item.id: item for item in THEME_CATALOG}
_CSS_CACHE: dict[str, str] = {}


def list_themes() -> list[dict[str, Any]]:
    return [item.to_dict() for item in THEME_CATALOG]


def get_theme(theme_id: str) -> GzhThemeMeta:
    key = (theme_id or "default").strip().lower()
    # 兼容旧 preview API 名称
    aliases = {
        "blue": "default",
        "green": "moyu-green",
        "emerald": "moyu-green",
        "moyu": "moyu-green",
        "ticket": "moyu-ticket",
        "moyu_ticket": "moyu-ticket",
        "purple": "violet",
        "dark": "graphite",
        "wechat": "default",
        "classic": "default",
        "red_white": "red-white",
        "redwhite": "red-white",
    }
    key = aliases.get(key, key)
    return _THEME_BY_ID.get(key, _THEME_BY_ID["default"])


def load_theme_css(theme_id: str) -> str:
    theme = get_theme(theme_id)
    if theme.id in _CSS_CACHE:
        return _CSS_CACHE[theme.id]

    path = THEMES_DIR / (theme.css_file or f"{theme.id}.css")
    if not path.exists():
        logger.warning("主题 CSS 不存在: %s，回退 default", path)
        path = THEMES_DIR / "default.css"

    try:
        css = path.read_text(encoding="utf-8")
    except Exception as exc:
        logger.error("读取主题 CSS 失败: %s", exc)
        css = "#nice { font-size: 16px; line-height: 1.8; color: #333; }"

    _CSS_CACHE[theme.id] = css
    return css


def looks_like_html(content: str) -> bool:
    text = (content or "").strip()
    if not text:
        return False
    if re.search(r"<(p|div|h[1-6]|ul|ol|li|section|article|blockquote|img|br|strong|em)\b", text, re.I):
        return True
    return False


def wrap_with_nice(html_fragment: str) -> str:
    body = (html_fragment or "").strip()
    if not body:
        return '<section id="nice"><p></p></section>'
    # 已有 #nice 则不重复包
    if re.search(r'id\s*=\s*["\']nice["\']', body, re.I):
        return body
    return f'<section id="nice">{body}</section>'


# 显式下划线标记：`++文字++`（Markdown 转换后仍是纯文本，需在此处理）
_UNDERLINE_PLUSPLUS = re.compile(r"\+\+(.+?)\+\+", re.S)
# 遍历文本节点时跳过的容器（代码/预格式/已有链接内不加下划线）
_UNDERLINE_SKIP_PARENTS = {"pre", "code", "a", "script", "style"}


def apply_underline_marks(fragment: str, underline_css: str) -> str:
    """把显式下划线标记转换为带主题下划线样式的 span。

    只处理两类**显式**标记，保持确定性、不猜关键词：
    - `<u>文字</u>`：给标签补上主题下划线内联样式；
    - `++文字++`：转成 `<span style="{underline_css}">文字</span>`。

    代码块 / 行内代码 / 链接内的文本不处理。关键词的智能挑选属 skill
    生成期职责，不放进此确定性渲染服务。
    """
    css = (underline_css or "").strip()
    if not css or not fragment:
        return fragment

    soup = BeautifulSoup(fragment, "html.parser")

    # 1) <u> 标签补主题下划线样式（覆盖浏览器默认下划线，统一到主题色）
    for u in soup.find_all("u"):
        existing = (u.get("style") or "").rstrip(";")
        u["style"] = f"{existing};{css}" if existing else css

    # 2) 文本节点里的 ++文字++
    from bs4 import NavigableString

    for text_node in list(soup.find_all(string=True)):
        parent = text_node.parent
        if parent is not None and parent.name in _UNDERLINE_SKIP_PARENTS:
            continue
        raw = str(text_node)
        if "++" not in raw or not _UNDERLINE_PLUSPLUS.search(raw):
            continue
        # 用占位切分，重建为文本 + span 混排
        pieces: list[Any] = []
        last = 0
        for m in _UNDERLINE_PLUSPLUS.finditer(raw):
            if m.start() > last:
                pieces.append(NavigableString(raw[last:m.start()]))
            span = soup.new_tag("span")
            span["style"] = css
            span.string = m.group(1)
            pieces.append(span)
            last = m.end()
        if last < len(raw):
            pieces.append(NavigableString(raw[last:]))
        if pieces:
            text_node.replace_with(*pieces)

    return str(soup)


def validate_gzh_html(html: str) -> dict[str, Any]:
    """轻量发布前校验（吸收 gzh-design-skill 双关卡思路的可自动化部分）。"""
    issues: list[str] = []
    warnings: list[str] = []
    soup = BeautifulSoup(html or "", "html.parser")

    if soup.find("script"):
        issues.append("HTML 含 <script>，公众号可能丢弃或拦截")
    if soup.find("iframe"):
        warnings.append("含 iframe，公众号通常不支持")
    if soup.find("style") and "id=\"nice\"" not in (html or "") and "id='nice'" not in (html or ""):
        warnings.append("存在独立 style 标签；建议使用内联样式以提高兼容性")

    for img in soup.find_all("img"):
        src = (img.get("src") or "").strip()
        if not src:
            issues.append("存在无 src 的图片")
        style = img.get("style") or ""
        if "max-width" not in style and not img.get("width"):
            warnings.append("图片建议设置 max-width:100% 以防溢出")

    text = soup.get_text(" ", strip=True)
    if len(text) < 50:
        warnings.append("正文过短，阅读完成率可能偏低")

    empty_p = [p for p in soup.find_all("p") if not p.get_text(strip=True) and not p.find("img")]
    if len(empty_p) >= 3:
        warnings.append(f"空段落较多（{len(empty_p)}），可能影响排版密度")

    return {
        "pass": len(issues) == 0,
        "issues": issues,
        "warnings": warnings,
        "char_count": len(text),
        "image_count": len(soup.find_all("img")),
    }


class GzhThemeService:
    def list_themes(self) -> list[dict[str, Any]]:
        return list_themes()

    def resolve_theme_id(self, theme_id: Optional[str]) -> str:
        return get_theme(theme_id or "default").id

    def get_theme_style_tag(self, theme_id: str) -> str:
        css = load_theme_css(theme_id)
        return f"<style>\n{css}\n</style>"

    def render_fragment_with_theme(
        self,
        content: str,
        theme_id: str = "default",
        *,
        inline_css: bool = True,
        markdown_convert=None,
    ) -> str:
        """
        将 Markdown 或 HTML 片段渲染为公众号可用 HTML。
        markdown_convert: 可选回调 async/sync (md)->html，由 MarkdownConverter 注入。
        """
        theme = get_theme(theme_id)
        raw = content or ""

        if looks_like_html(raw) and not re.search(r"(^|\n)#{1,3}\s+\S+", raw):
            fragment = raw
        else:
            if markdown_convert is None:
                import markdown as md

                fragment = md.markdown(
                    raw,
                    extensions=["tables", "fenced_code", "nl2br", "sane_lists", "attr_list"],
                )
            else:
                fragment = markdown_convert(raw)

        # 显式下划线标记（<u>/++文字++）→ 主题下划线样式，确定性、不猜关键词
        fragment = apply_underline_marks(fragment, theme.underline_css)

        wrapped = wrap_with_nice(fragment)
        style = self.get_theme_style_tag(theme.id)
        soup = BeautifulSoup(style + wrapped, "html.parser")

        if inline_css:
            try:
                from premailer import Premailer

                # premailer 需要完整一点的文档
                html_doc = f"<html><head>{style}</head><body>{wrapped}</body></html>"
                inlined = Premailer(
                    html_doc,
                    keep_style_tags=False,
                    remove_classes=False,
                    strip_important=False,
                ).transform()
                out_soup = BeautifulSoup(inlined, "html.parser")
                nice = out_soup.find(id="nice")
                if nice is not None:
                    return str(nice)
                body = out_soup.body
                if body is not None:
                    return "".join(str(child) for child in body.children)
                return str(out_soup)
            except Exception as exc:
                logger.warning("主题内联 CSS 失败，返回带 style 的 HTML: %s", type(exc).__name__)
                return str(soup)

        return str(soup)

    def validate(self, html: str) -> dict[str, Any]:
        return validate_gzh_html(html)


gzh_theme_service = GzhThemeService()
