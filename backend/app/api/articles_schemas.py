from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..models.article import Article, ArticleStatus


def normalize_cover_image_url(cover_image_url: Optional[str]) -> Optional[str]:
    """把本地封面路径统一成 /uploads/...；配置了 PUBLIC_BASE_URL 时返回绝对地址。"""
    if not cover_image_url or cover_image_url.startswith(("http://", "https://")):
        return cover_image_url

    normalized = cover_image_url.replace("\\", "/")
    if normalized.startswith("backend/"):
        normalized = normalized[8:]
    if normalized.startswith("uploads/"):
        normalized = normalized[8:]

    from ..core.config import settings

    base = settings.PUBLIC_BASE_URL.rstrip("/")
    return f"{base}/uploads/{normalized}" if base else f"/uploads/{normalized}"


class ArticleResponse(BaseModel):
    """文章响应模型。服务端拥有状态、质量和微信草稿字段。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    summary: Optional[str]
    content: str
    status: str
    source_topic: Optional[str]
    source_url: Optional[str]
    wechat_draft_id: Optional[str]
    quality_score: Optional[float]
    cover_image_url: Optional[str]
    cover_image_media_id: Optional[str]
    quality_check_status: str = "unchecked"
    quality_check_data: Optional[Dict[str, Any]] = None
    quality_checked_at: Optional[datetime] = None
    gzh_theme: Optional[str] = "moyu-green"
    tags: List[str] = Field(default_factory=list)
    view_count: int = 0
    like_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime]

    @classmethod
    def from_article(cls, article: Article) -> "ArticleResponse":
        cover_image_url = normalize_cover_image_url(article.cover_image_url)

        return cls(
            id=article.id,
            title=article.title,
            summary=article.summary,
            content=article.content,
            status=article.status.value if isinstance(article.status, ArticleStatus) else article.status,
            source_topic=article.source_topic,
            source_url=article.source_url,
            wechat_draft_id=article.wechat_draft_id,
            quality_score=article.quality_score,
            cover_image_url=cover_image_url,
            cover_image_media_id=article.cover_image_media_id,
            quality_check_status=article.quality_check_status or "unchecked",
            quality_check_data=article.get_quality_check_data(),
            quality_checked_at=article.quality_checked_at,
            gzh_theme=getattr(article, "gzh_theme", None) or "moyu-green",
            tags=article.get_tags_list(),
            view_count=article.view_count,
            like_count=article.like_count,
            created_at=article.created_at,
            updated_at=article.updated_at,
        )


class ArticleListItem(BaseModel):
    """文章列表项：不返回正文，避免列表接口传输整篇内容。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    summary: Optional[str]
    status: str
    source_topic: Optional[str]
    source_url: Optional[str]
    wechat_draft_id: Optional[str]
    quality_score: Optional[float]
    cover_image_url: Optional[str]
    quality_check_status: str = "unchecked"
    quality_checked_at: Optional[datetime] = None
    gzh_theme: Optional[str] = "moyu-green"
    tags: List[str] = Field(default_factory=list)
    view_count: int = 0
    like_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime]

    @classmethod
    def from_article(cls, article: Article) -> "ArticleListItem":
        return cls(
            id=article.id,
            title=article.title,
            summary=article.summary,
            status=article.status.value if isinstance(article.status, ArticleStatus) else article.status,
            source_topic=article.source_topic,
            source_url=article.source_url,
            wechat_draft_id=article.wechat_draft_id,
            quality_score=article.quality_score,
            cover_image_url=normalize_cover_image_url(article.cover_image_url),
            quality_check_status=article.quality_check_status or "unchecked",
            quality_checked_at=article.quality_checked_at,
            gzh_theme=getattr(article, "gzh_theme", None) or "moyu-green",
            tags=article.get_tags_list(),
            view_count=article.view_count,
            like_count=article.like_count,
            created_at=article.created_at,
            updated_at=article.updated_at,
        )


class CreateArticleRequest(BaseModel):
    """创建文章请求；状态、质量结果和外部标识只能由服务端设置。"""

    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(None, description="文章标题")
    content: Optional[str] = Field(None, description="文章内容")
    topic: Optional[str] = Field(None, description="文章主题（兼容旧接口）")
    style: Optional[str] = Field(default="professional", description="写作风格（兼容旧接口）")
    length: Optional[str] = Field(default="medium", description="文章长度（兼容旧接口）")
    enable_research: Optional[bool] = Field(default=False, description="是否启用研究（兼容旧接口）")
    generate_cover: Optional[bool] = Field(default=False, description="是否生成封面（兼容旧接口）")
    ai_model: Optional[str] = Field(default=None, description="AI模型（兼容旧接口）")
    summary: Optional[str] = Field(None, description="文章摘要")
    source_topic: Optional[str] = Field(None, description="来源主题")
    source_url: Optional[str] = Field(None, description="来源链接")
    tags: Optional[List[str]] = Field(default=None, description="文章标签列表")
    generate_cover_image: bool = Field(default=True, description="是否生成封面图")
    image_style: str = Field(default="professional", description="图片风格")
    image_provider: str = Field(default="dalle", description="图片生成提供商")
    gzh_theme: Optional[str] = Field(default="moyu-green", description="公众号排版主题 ID")


class UpdateArticleRequest(BaseModel):
    """更新可编辑内容；服务端状态字段不接受浏览器写入。"""

    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(None, description="文章标题")
    content: Optional[str] = Field(None, description="文章内容")
    summary: Optional[str] = Field(None, description="文章摘要")
    source_topic: Optional[str] = Field(None, description="来源主题")
    source_url: Optional[str] = Field(None, description="来源链接")
    cover_image_url: Optional[str] = Field(None, description="封面图URL")
    tags: Optional[List[str]] = Field(None, description="文章标签列表")
    regenerate_cover_image: bool = Field(default=False, description="是否重新生成封面图")
    image_style: str = Field(default="professional", description="图片风格")
    image_provider: str = Field(default="dalle", description="图片生成提供商")
    gzh_theme: Optional[str] = Field(None, description="公众号排版主题 ID")
