from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from typing import Any
import time
from pathlib import Path
import json

from .core.auth import ADMIN_SESSION_COOKIE, request_requires_admin_auth, unauthorized_response
from .core.config import settings, validate_runtime_security_settings
from .core.logger import logger
from .core.database import close_db, get_db_session, init_db
from .models import *  # 导入所有模型以注册到 Base.metadata
from .api import auth, articles, news, unified_ai, wechat, config, health, hotspots, ai_streaming, unified_ai_advanced, preview, rss_sources, sources, search, image_providers, article_images, ai_enhance, observability, demo, uploads
from .services.unified_ai_service import (
    unified_ai_service,
    AIProviderError,
    NoAvailableProviderError
)
from .services.task_queue import initialize_task_queue, close_task_queue
from .services.image_provider_manager import image_provider_manager
from .services.news_fetcher import news_fetcher_service
from .services.image_generation_service import image_generation_service
from .services.hotspot_service import hotspot_service
from .services.wechat_service import wechat_service
from .services.admin_auth_service import admin_auth_service
from .services.runtime_credentials import runtime_credential_service
from .services.inprocess_scheduler import inprocess_hotspot_scheduler
from .services.search_service import search_service


class CustomJSONResponse(JSONResponse):
    """自定义JSON响应，支持中文显示"""
    
    def render(self, content: Any) -> bytes:
        # 使用标准json，确保中文不被转义
        # orjson虽然更快但不支持ensure_ascii参数
        return json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
            indent=None,
            separators=(",", ":"),
        ).encode("utf-8")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理器"""
    # 启动
    logger.info(f"启动 {settings.APP_NAME} v{settings.APP_VERSION}")
    validate_runtime_security_settings()
    if settings.LOCAL_DEV_DB_BOOTSTRAP:
        await init_db()
        logger.info("本地开发数据库初始化完成")
    else:
        logger.info("跳过自动建表；数据库结构必须由 Alembic 迁移维护")

    # 恢复管理页面保存的加密运行时凭据
    try:
        from .core.database import async_session_maker
        async with async_session_maker() as session:
            await runtime_credential_service.hydrate_settings(session)
    except Exception as e:
        logger.warning(f"恢复运行时凭据失败: {type(e).__name__}")

    # 从 DB 加载违禁词分级词库（无表/空表时回退种子词库，不阻断启动）
    try:
        from sqlalchemy import select as _select
        from .core.database import async_session_maker as _maker
        from .models.sensitive_lexicon import SensitiveWordLexicon as _Lexicon
        from .services.sensitive_words import sensitive_lexicon_service as _svc
        async with _maker() as session:
            rows = (await session.scalars(_select(_Lexicon))).all()
            _svc.reload_from_db([r.to_dict() for r in rows])
        logger.info("违禁词分级词库加载完成（block/review 分级生效）")
    except Exception as e:
        logger.warning(f"违禁词库 DB 加载失败，使用内置种子词库: {type(e).__name__}")

    # 初始化AI服务
    await unified_ai_service.initialize()
    logger.info("AI服务初始化完成")

    # 初始化任务队列。Redis 只影响后台任务，不应阻断本地工作台启动。
    try:
        await initialize_task_queue()
        logger.info("任务队列初始化完成")
    except Exception as e:
        logger.warning("任务队列不可用，进入本地降级模式: %s", e)
        if settings.DATABASE_URL.startswith("sqlite"):
            await inprocess_hotspot_scheduler.start()

    # SQLite 本地模式：初始化 FTS5 全文搜索
    if settings.DATABASE_URL.startswith("sqlite"):
        try:
            await search_service.ensure_ready()
            logger.info("全文搜索初始化完成")
        except Exception as e:
            logger.warning("全文搜索初始化失败: %s", e)

    # 初始化图片提供商默认配置
    try:
        from .core.database import async_session_maker
        async with async_session_maker() as session:
            default_configs = await image_provider_manager.initialize_default_configs(session)
            if default_configs:
                logger.info(f"已初始化默认图片提供商配置: {[c['name'] for c in default_configs]}")
    except Exception as e:
        logger.warning(f"初始化默认图片提供商配置失败: {e}")

    yield

    # 关闭
    logger.info("关闭应用...")
    await unified_ai_service.close()
    await inprocess_hotspot_scheduler.stop()
    await close_task_queue()

    managed_services = [
        ("news_fetcher_service", news_fetcher_service),
        ("image_generation_service", image_generation_service),
        ("hotspot_service", hotspot_service),
        ("wechat_service", wechat_service),
    ]
    for service_name, service in managed_services:
        try:
            await service.close()
        except Exception as e:
            logger.warning(f"关闭 {service_name} 失败: {e}")

    await close_db()
    logger.info("所有服务已关闭")


# 自定义JSON编码器
def custom_json_encoder(obj):
    """自定义JSON编码器"""
    return jsonable_encoder(obj)


# 创建 FastAPI 应用
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI驱动的微信公众号内容生成与发布系统 - 个人商用版",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
    default_response_class=CustomJSONResponse  # 使用自定义JSON响应类
)
app.state.admin_auth_session_context = get_db_session

# 添加中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)


# 请求日志中间件
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """记录所有请求和响应时间"""
    start_time = time.time()

    # 记录请求
    logger.info(f"{request.method} {request.url.path}")

    # 处理请求
    response = await call_next(request)

    # 记录响应
    process_time = time.time() - start_time
    logger.info(f"{request.method} {request.url.path} - 状态: {response.status_code} - 耗时: {process_time:.3f}s")

    # 添加处理时间到响应头
    response.headers["X-Process-Time"] = str(process_time)

    return response


@app.middleware("http")
async def require_admin_session(request: Request, call_next):
    """Protect every non-health API endpoint with an opaque server-side session."""
    if not request_requires_admin_auth(request):
        return await call_next(request)

    token = request.cookies.get(ADMIN_SESSION_COOKIE)
    if not token:
        return unauthorized_response()

    async with request.app.state.admin_auth_session_context() as db:
        account = await admin_auth_service.authenticate_session(db, token)
    if account is None:
        return unauthorized_response()

    request.state.admin_account = account
    return await call_next(request)


# AI服务异常处理器
@app.exception_handler(NoAvailableProviderError)
async def no_provider_handler(request: Request, exc: NoAvailableProviderError):
    """处理无可用提供商异常"""
    logger.error(f"无可用AI提供商: {str(exc)}")
    return CustomJSONResponse(
        status_code=503,
        content={
            "detail": "AI服务暂时不可用",
            "error": "没有配置可用的AI提供商，请检查配置",
            "type": "no_available_provider"
        }
    )


@app.exception_handler(AIProviderError)
async def ai_provider_error_handler(request: Request, exc: AIProviderError):
    """处理AI提供商错误"""
    logger.error(f"AI提供商错误: {str(exc)}")
    return CustomJSONResponse(
        status_code=503,
        content={
            "detail": "AI服务调用失败",
            "error": str(exc) if settings.DEBUG else "AI服务暂时不可用，请稍后重试",
            "type": "ai_provider_error"
        }
    )


# 全局异常处理器
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """处理所有未捕获的异常"""
    logger.error(f"未处理的异常: {str(exc)}", exc_info=True)

    return CustomJSONResponse(
        status_code=500,
        content={
            "detail": "内部服务器错误",
            "error": str(exc) if settings.DEBUG else "发生错误，请稍后重试"
        }
    )


# 注册路由
app.include_router(health.router, prefix="/api/health", tags=["健康检查"])
app.include_router(auth.router, prefix="/api/auth", tags=["管理员认证"])
app.include_router(articles.router, prefix="/api/articles", tags=["文章管理"])
app.include_router(article_images.router, prefix="/api/articles/{article_id}/images", tags=["文章配图"])
app.include_router(news.router, prefix="/api/news", tags=["新闻热点"])
app.include_router(wechat.router, prefix="/api/wechat", tags=["微信集成"])
app.include_router(unified_ai.router, prefix="/api/ai", tags=["AI服务"])
app.include_router(unified_ai_advanced.router, prefix="/api/ai/advanced", tags=["AI服务-进阶"])
app.include_router(ai_streaming.router, prefix="/api/ai-stream", tags=["AI流式服务"])
app.include_router(config.router, prefix="/api/config", tags=["配置管理"])
app.include_router(hotspots.router, prefix="/api/hotspots", tags=["热门话题"])
# charts / creator / templates：无前端入口，规格范围外，不再挂载（文件保留只读遗留）
app.include_router(preview.router, prefix="/api/preview", tags=["文章预览"])
app.include_router(rss_sources.router, prefix="/api/rss-sources", tags=["RSS源管理"])
app.include_router(demo.router, prefix="/api/demo", tags=["演示模式"])
app.include_router(sources.router, prefix="/api/sources", tags=["可信来源与候选"])
app.include_router(search.router, prefix="/api/search", tags=["全文搜索"])
app.include_router(image_providers.router, prefix="/api/image-providers", tags=["图片生成配置"])
app.include_router(ai_enhance.router, prefix="/api/ai-enhance", tags=["AI增强"])
app.include_router(observability.router, prefix="/api/observability", tags=["可观测性"])
app.include_router(uploads.router, prefix="/api", tags=["文件上传"])

# 挂载静态文件服务（用于提供上传的图片）
uploads_dir = Path(settings.UPLOAD_DIR)
uploads_dir.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")
logger.info(f"静态文件服务已挂载: /uploads -> {uploads_dir.absolute()}")


# 根端点
@app.get("/")
async def root():
    """根端点"""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "docs": "/docs"
    }


# 健康检查端点
@app.get("/health")
async def health_check():
    """健康检查端点"""
    return {
        "status": "healthy",
        "version": settings.APP_VERSION
    }
