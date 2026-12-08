"""演示模式 API（试用即价值：无需登录、无需 AI 密钥、无数据落库，纯只读）。

用于让潜在用户在 30 秒内看到「从热点到一篇像样草稿」的核心价值：
- 内置一组真实感示例热点，复用与真实热点同款的选取流程；
- 点击「一键生成」用本地确定性模板（generate_smart_template）生成草稿，不依赖任何 AI 密钥；
- 主题预览复用产品内的公众号排版主题渲染，所见即所得；
- 全程只读，不写库、不调外部服务、不创建草稿，并明确「演示，不发布」。
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..core.logger import logger
from ..models.news import NewsSource
from .news_create import generate_smart_template
from ..services.markdown_converter import markdown_converter_service

router = APIRouter()

# 内置示例热点：结构与真实 NewsItem 一致，仅作展示，不落库。
_FAKE_SOURCES = ("知乎日报", "36氪", "少数派", "IT之家", "虎嗅", "今日科技")


def _demo_hotspots() -> List[Dict[str, Any]]:
    """返回一组带真实感的示例热点（只读，不连数据库）。"""
    now_ts = int(datetime.utcnow().timestamp())
    catalog = [
        {
            "id": 9001,
            "title": "AI 编程助手普及后，初级程序员的工作正在被重新定义",
            "summary": "多家团队开始用 AI 直接生成代码草稿，初级岗位的职责从「写代码」转向「审代码、定结构」。",
            "category": "科技",
            "source_name": "36氪",
            "heat_score": 92,
            "heat_trend": "up",
            "tags": ["AI", "职业", "编程"],
        },
        {
            "id": 9002,
            "title": "国产大模型降价潮：一次全员参与的推理成本大战",
            "summary": "主流厂商先后下调 API 价格，推理成本进入「白菜价」时代，中小团队的门槛进一步降低。",
            "category": "科技",
            "source_name": "虎嗅",
            "heat_score": 88,
            "heat_trend": "up",
            "tags": ["大模型", "定价", "成本"],
        },
        {
            "id": 9003,
            "title": "下班后「副业经济」兴起：重拾爱好的年轻人怎么把兴趣变成现金流",
            "summary": "越来越多职场人在主业之外经营小生意，从手作、自媒体到技能接单，追求的未必是暴富而是掌控感。",
            "category": "职场",
            "source_name": "知乎日报",
            "heat_score": 85,
            "heat_trend": "flat",
            "tags": ["副业", "职场", "生活方式"],
        },
        {
            "id": 9004,
            "title": "新一代折叠屏手机集中发布，是创新还是换壳",
            "summary": "多款折叠屏旗舰扎堆亮相，铰链更薄、机身更轻，但生态适配仍是最大争议点。",
            "category": "数码",
            "source_name": "IT之家",
            "heat_score": 80,
            "heat_trend": "down",
            "tags": ["数码", "折叠屏", "硬件"],
        },
        {
            "id": 9005,
            "title": "「信息过载」的反面：为什么越来越多人开始刻意降低信息摄入",
            "summary": "从断网实验到数字极简，一批人主动关掉推送，重新夺回注意力的主动权。",
            "category": "生活方式",
            "source_name": "少数派",
            "heat_score": 76,
            "heat_trend": "flat",
            "tags": ["注意力", "极简", "数字生活"],
        },
    ]
    for item in catalog:
        item["stable_key"] = f"demo-{item['id']}"
        item["origin"] = "demo"
        item["heat"] = item["heat_score"]
        item["published_at"] = now_ts
    return catalog


def _hotspot_to_news_item(item: Dict[str, Any]) -> SimpleNamespace:
    """把示例热点适配成 generate_smart_template 需要的鸭子类型对象。

    与 news_create._create_article_core 接收热点时相同的约定：
    只需 title/summary/source_name/source/url 五个属性。
    """
    return SimpleNamespace(
        title=item["title"],
        summary=item["summary"],
        source_name=item.get("source_name", "示例"),
        source=NewsSource.OTHER,
        url=f"demo://{item['stable_key']}",
    )


@router.get("/overview")
async def demo_overview():
    """演示模式入口：返回示例热点、可用主题与生成说明，供前端渲染。"""
    try:
        from ..services.gzh_theme_service import gzh_theme_service

        return {
            "mode": "demo",
            "title": "从热点到草稿，一颗星的距离",
            "description": "这里是「启星」的演示模式：用内置示例热点 + 本地确定性模板，30 秒生成一篇像样的公众号草稿。不联网、无需密钥、不留存任何数据。",
            "hotspots": _demo_hotspots(),
            "themes": gzh_theme_service.list_themes(),
            "generation": {
                "mode": "deterministic",
                "ai_required": False,
                "note": "演示模式使用本地模板生成，不调用任何 AI 提供商。",
            },
        }
    except Exception as exc:  # pragma: no cover - 防御性兜底
        logger.error("demo overview 失败: %s", exc)
        raise HTTPException(status_code=500, detail="演示数据加载失败")


class DemoGenerateRequest(BaseModel):
    """演示生成请求参数。"""
    hotspot_id: int = Field(..., description="示例热点 ID")
    theme: str = Field(default="moyu-green", description="公众号排版主题 ID")


@router.post("/generate")
async def demo_generate(request: DemoGenerateRequest):
    """根据选中示例热点，用本地模板生成草稿，并按所选主题渲染预览（只读）。"""
    try:
        item = next(
            (h for h in _demo_hotspots() if h["id"] == request.hotspot_id), None
        )
        if item is None:
            raise HTTPException(status_code=404, detail="示例热点不存在")

        news_item = _hotspot_to_news_item(item)
        markdown_content = generate_smart_template(news_item)

        html = await markdown_converter_service.convert_with_custom_theme(
            markdown_content,
            theme=request.theme,
            inline_css=True,
        )

        return {
            "hotspot": {
                "id": item["id"],
                "title": item["title"],
                "summary": item["summary"],
                "category": item["category"],
                "tags": item["tags"],
            },
            "draft": {
                "markdown": markdown_content,
                "theme": request.theme,
                "html": html,
            },
            "readonly": True,
            "notice": "演示模式生成，未创建草稿，也未发布到任何平台。",
        }
    except HTTPException:
        raise
    except Exception as exc:  # pragma: no cover - 防御性兜底
        logger.error("demo generate 失败: %s", exc)
        raise HTTPException(status_code=500, detail="演示生成失败")