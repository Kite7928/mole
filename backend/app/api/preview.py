"""
文章预览API路由
支持 Markdown 实时转换、多主题预览、排版校验
"""

from fastapi import APIRouter, HTTPException
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from ..core.logger import logger
from ..services.markdown_converter import markdown_converter_service
from ..services.gzh_theme_service import gzh_theme_service

router = APIRouter()


class ConvertRequest(BaseModel):
    """Markdown 转换请求"""
    markdown: str = Field(..., description="Markdown 或 HTML 内容")
    style: Optional[str] = Field(None, description="自定义样式（可选）")
    inline_css: bool = Field(True, description="是否内联 CSS")
    use_wechat_style: bool = Field(False, description="是否使用微信样式（兼容旧字段）")
    theme: str = Field(default="default", description="主题 ID")


class ConvertResponse(BaseModel):
    """转换响应"""
    html: str
    word_count: int
    theme: str = "default"
    validation: Optional[Dict[str, Any]] = None
    preview_url: Optional[str] = None


class ThemeRequest(BaseModel):
    """主题请求"""
    theme: str = Field(default="default", description="主题名称")


class ThemeResponse(BaseModel):
    """主题响应"""
    style: str
    theme: str
    colors: Dict[str, str]


class ConvertWithThemeRequest(BaseModel):
    """带主题的转换请求"""
    markdown: str = Field(..., description="Markdown 或 HTML 内容")
    theme: str = Field(default="default", description="主题名称")
    inline_css: bool = Field(True, description="是否内联 CSS")
    with_validation: bool = Field(True, description="是否返回排版校验")


class ValidateRequest(BaseModel):
    html: str = Field(..., description="待校验 HTML")


@router.post("/convert", response_model=ConvertResponse)
async def convert_markdown(request: ConvertRequest):
    """Markdown/HTML 转公众号 HTML（支持 theme）"""
    try:
        theme_id = gzh_theme_service.resolve_theme_id(
            request.theme if request.theme else ("default" if request.use_wechat_style else "default")
        )
        logger.info("转换内容 length=%s theme=%s", len(request.markdown), theme_id)

        if request.style:
            html = await markdown_converter_service.convert_to_html(
                request.markdown,
                style=request.style,
                inline_css=request.inline_css,
                use_wechat_style=False,
            )
        else:
            html = await markdown_converter_service.convert_with_custom_theme(
                request.markdown,
                theme=theme_id,
                inline_css=request.inline_css,
            )

        validation = gzh_theme_service.validate(html)
        return ConvertResponse(
            html=html,
            word_count=len(request.markdown),
            theme=theme_id,
            validation=validation,
        )
    except Exception as e:
        logger.error("转换 Markdown 失败: %s", str(e))
        raise HTTPException(status_code=500, detail=f"转换失败: {str(e)}")


@router.post("/convert/wechat", response_model=ConvertResponse)
async def convert_to_wechat_html(request: ConvertRequest):
    """Markdown 转微信 HTML（主题包默认经典蓝）"""
    try:
        theme_id = gzh_theme_service.resolve_theme_id(request.theme or "default")
        html = await markdown_converter_service.convert_to_wechat_html(
            request.markdown,
            inline_css=request.inline_css,
            theme=theme_id,
        )
        validation = gzh_theme_service.validate(html)
        return ConvertResponse(
            html=html,
            word_count=len(request.markdown),
            theme=theme_id,
            validation=validation,
        )
    except Exception as e:
        logger.error("转换微信 HTML 失败: %s", str(e))
        raise HTTPException(status_code=500, detail=f"转换失败: {str(e)}")


@router.post("/convert/theme", response_model=ConvertResponse)
async def convert_with_theme(request: ConvertWithThemeRequest):
    """使用指定主题转换"""
    try:
        theme_id = gzh_theme_service.resolve_theme_id(request.theme)
        logger.info("使用主题转换: %s", theme_id)
        html = await markdown_converter_service.convert_with_custom_theme(
            request.markdown,
            theme=theme_id,
            inline_css=request.inline_css,
        )
        validation = gzh_theme_service.validate(html) if request.with_validation else None
        return ConvertResponse(
            html=html,
            word_count=len(request.markdown),
            theme=theme_id,
            validation=validation,
        )
    except Exception as e:
        logger.error("主题转换失败: %s", str(e))
        raise HTTPException(status_code=500, detail=f"转换失败: {str(e)}")


@router.get("/themes")
async def get_available_themes():
    """获取可用主题列表（doocs + gzh-design + 项目主题）"""
    try:
        result = gzh_theme_service.list_themes()
        logger.info("返回 %s 个可用主题", len(result))
        return result
    except Exception as e:
        logger.error("获取主题列表失败: %s", str(e))
        raise HTTPException(status_code=500, detail=f"获取主题列表失败: {str(e)}")


@router.post("/theme/generate", response_model=ThemeResponse)
async def generate_theme(request: ThemeRequest):
    """返回主题 CSS 与色板"""
    try:
        theme_id = gzh_theme_service.resolve_theme_id(request.theme)
        meta = next((t for t in gzh_theme_service.list_themes() if t["id"] == theme_id), None)
        style = gzh_theme_service.get_theme_style_tag(theme_id)
        colors = (meta or {}).get("colors") or {
            "primary": "#576b95",
            "background": "#ffffff",
            "text": "#333333",
        }
        return ThemeResponse(style=style, theme=theme_id, colors=colors)
    except Exception as e:
        logger.error("生成主题样式失败: %s", str(e))
        raise HTTPException(status_code=500, detail=f"生成主题样式失败: {str(e)}")


@router.post("/validate")
async def validate_html(request: ValidateRequest):
    """公众号 HTML 轻量校验"""
    return gzh_theme_service.validate(request.html)


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "preview",
        "themes": len(gzh_theme_service.list_themes()),
    }
