"""
微信集成API路由 - 简化版
支持配置管理、连接测试、发布草稿、图片上传
"""

from fastapi import APIRouter, HTTPException, UploadFile, File, Depends
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional
from pathlib import Path
from datetime import datetime
import asyncio
import shutil
import uuid
import tempfile
import os
import httpx
from ..services.wechat_service import wechat_service
from ..services.content_quality_service import content_quality_service
from ..services.sensitive_words import check_sensitive_words, sensitive_lexicon_service
from ..services.image_generation_service import image_generation_service
from ..services.markdown_converter import markdown_converter
from ..services.commercial_growth_service import commercial_growth_service
from ..services.runtime_credentials import runtime_credential_service
from ..core.config import settings
from ..core.logger import logger
from ..core.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

router = APIRouter()


WECHAT_INLINE_IMAGE_MAX_BYTES = 8 * 1024 * 1024
WECHAT_INLINE_IMAGE_UPLOAD_RETRIES = 3


def _require_wechat_draft_write() -> None:
    if not settings.WECHAT_DRAFT_WRITES_ENABLED:
        raise HTTPException(
            status_code=503,
            detail={
                "type": "wechat_draft_write_disabled",
                "message": "微信草稿写入将在确定性质量门槛和幂等操作完成后启用",
            },
        )


def _raise_for_blocked_content_quality(report: dict) -> None:
    if report["status"] == "blocked":
        raise HTTPException(
            status_code=400,
            detail={
                "error": "内容价值门禁拦截",
                "message": "文章尚未达到可推送微信草稿的最低质量要求。",
                "quality": report,
            },
        )


def _enforce_content_quality(*, title: str, summary: str, content: str, source_url: str | None = None) -> dict:
    report = content_quality_service.evaluate(
        title=title,
        summary=summary,
        content=content,
        source_url=source_url,
    )
    _raise_for_blocked_content_quality(report)
    return report


def _enforce_sensitive_content(content: str) -> list[str]:
    """分级违禁词闸门：block 级拦截发布，review 级高亮放行。

    旧行为把「微信/AI/免费」等普通词全量拦截，正常文章无法发布；
    现在只有词库标注 block（法律/平台规范明文禁止）的词才拦。
    """
    verdict = sensitive_lexicon_service.scan(content or "")
    if verdict["blocked"]:
        details = sensitive_lexicon_service.describe(verdict["block"])
        raise HTTPException(
            status_code=400,
            detail={
                "error": "敏感词门禁拦截",
                "message": "正文包含法律/平台规范明文禁止词，请替换后重新发布。",
                "sensitive_words": verdict["block"],
                "sensitive_details": details,
                "review_words": verdict["review"],
            },
        )
    return verdict["review"]


def _enforce_publish_compliance(
    *,
    title: str,
    content: str,
    summary: str = "",
    declared_qualifications: list[str] | None = None,
    trace_id: str = "",
) -> dict:
    report = commercial_growth_service.check_publish_compliance(
        title=title,
        content=content,
        summary=summary,
        declared_qualifications=declared_qualifications,
    )
    if report["block_publish"]:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "发布前资质闸门拦截",
                "message": "检测到可能需要专项资质的内容，已阻止发布以降低限流/处罚风险。",
                "compliance": report,
            },
        )
    if report["warnings"]:
        logger.warning("[%s] 发布前资质闸门预警: %s", trace_id or "wechat", report["warnings"])
    return report


def _safe_error_code(error: Exception | str) -> str:
    value = str(error)
    return value if value.startswith("wechat_") else "wechat_operation_failed"


def _reference_kind(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    if normalized.startswith(("http://", "https://")):
        return "remote_url"
    if normalized.startswith("data:"):
        return "data_uri"
    if normalized.startswith(("uploads/", "/uploads/")):
        return "managed_upload"
    return "local_path" if normalized else "empty"


def _build_access_token_error_detail(error_msg: str) -> tuple[int, dict]:
    """Return a stable, sanitized access-token error payload."""
    error_code = _safe_error_code(error_msg)
    status_code = 503 if error_code in {
        "wechat_access_token_unavailable",
        "wechat_access_token_failed",
    } else 400
    messages = {
        "wechat_access_token_rejected:40013": (
            "AppID 无效，请检查 WECHAT_APP_ID",
            "在微信公众平台核对 AppID，并确认当前部署环境使用的是同一组凭据。",
        ),
        "wechat_access_token_rejected:40001": (
            "AppSecret 无效，请检查 WECHAT_APP_SECRET",
            "在微信公众平台重新复制 AppSecret，并更新部署环境变量后重启服务。",
        ),
        "wechat_access_token_rejected:40164": (
            "服务器 IP 不在微信白名单中",
            "将当前服务出口 IP 加入微信公众平台的 IP 白名单。",
        ),
    }
    message, guide = messages.get(
        error_code,
        (
            "微信连接或凭据校验失败，请由部署管理员检查配置",
            "请检查 WECHAT_APP_ID、WECHAT_APP_SECRET、网络连通性与微信后台白名单",
        ),
    )
    return status_code, {
        "error": "获取微信access_token失败",
        "message": message,
        "guide": guide,
        "error_code": error_code,
    }


class PublishRequest(BaseModel):
    """旧正文型草稿请求；仅保留到 DraftOperation 完成迁移。"""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., description="文章标题")
    content: str = Field(..., description="文章内容（HTML格式）")
    digest: str = Field(default="", description="摘要")
    cover_media_id: str = Field(default="", description="封面图media_id（优先使用）")
    cover_image_url: str = Field(default="", description="封面图URL（当media_id为空时自动上传）")
    author: str = Field(default="拾贝猫", description="作者")
    theme: str = Field(default="default", description="公众号排版主题 ID（gzh themes）")


class PublishComplianceCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=500)
    content: str = Field(..., min_length=1)
    summary: str = Field(default="", max_length=2000)


@router.post("/compliance/check", response_model=dict)
async def check_publish_compliance(request: PublishComplianceCheckRequest):
    result = commercial_growth_service.check_publish_compliance(
        title=request.title,
        content=request.content,
        summary=request.summary,
    )
    return {"success": True, "result": result}


def _mask_app_id(app_id: str) -> str:
    if not app_id:
        return ""
    if len(app_id) <= 8:
        return app_id[:2] + "***"
    return f"{app_id[:4]}***{app_id[-4:]}"


async def _get_wechat_credentials(db: AsyncSession) -> tuple[str, str, str]:
    """Return UI-managed encrypted credentials first, then deployment environment values."""
    stored = await runtime_credential_service.get(db, "wechat")
    app_id = str(stored.get("app_id") or settings.WECHAT_APP_ID or "")
    app_secret = str(stored.get("app_secret") or settings.WECHAT_APP_SECRET or "")
    source = "database" if stored.get("app_id") or stored.get("app_secret") else "env"
    return app_id, app_secret, source


class WeChatConfigWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_id: str = Field(..., min_length=1, max_length=100)
    app_secret: Optional[str] = Field(default=None, max_length=500)
    draft_writes_enabled: Optional[bool] = None


async def _convert_markdown_to_wechat_html(markdown_text: str, theme: str = "default") -> tuple[str, str]:
    """优先使用多主题高级转换器，失败时回退简单转换。返回 (html, engine)。"""
    try:
        html = await markdown_converter.convert_to_wechat_html(
            markdown_text,
            inline_css=True,
            theme=theme or "default",
        )
        return html, f"theme:{theme or 'default'}"
    except Exception as error:
        logger.warning("高级转换器失败，回退简单转换 type=%s", type(error).__name__)
        return wechat_service._simple_markdown_to_html(markdown_text), "simple"


def _prepare_image_for_wechat_upload(
    file_path: str,
    trace_id: str,
    index: int,
) -> tuple[str, list[str], dict]:
    """发布前图片预检：格式/大小检查，必要时转码压缩。"""
    source_path = Path(file_path)
    if not source_path.exists():
        raise ValueError("wechat_image_file_missing")

    original_size = source_path.stat().st_size
    if original_size <= 0:
        raise ValueError("wechat_image_file_empty")

    cleanup_paths: list[str] = []
    report = {
        "original_size": original_size,
        "prepared_size": original_size,
        "source_suffix": source_path.suffix.lower(),
        "target_suffix": source_path.suffix.lower(),
        "transcoded": False,
        "compressed": False,
        "resized": False,
    }

    allowed_suffix = {".jpg", ".jpeg", ".png", ".gif"}
    need_transcode = source_path.suffix.lower() not in allowed_suffix
    need_compress = original_size > WECHAT_INLINE_IMAGE_MAX_BYTES

    if not need_transcode and not need_compress:
        return str(source_path), cleanup_paths, report

    try:
        from PIL import Image
    except Exception as pil_error:
        if need_transcode:
            raise ValueError("wechat_image_transcode_unavailable")
        logger.warning("[%s] PIL 不可用，跳过图片压缩 index=%s", trace_id, index)
        return str(source_path), cleanup_paths, report

    with Image.open(source_path) as source_image:
        working_image = source_image.convert("RGB") if source_image.mode != "RGB" else source_image.copy()

    if max(working_image.size) > 2400:
        working_image.thumbnail((2400, 2400))
        report["resized"] = True

    fd, prepared_path = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    cleanup_paths.append(prepared_path)

    quality = 88
    save_options = {"format": "JPEG", "quality": quality, "optimize": True}
    working_image.save(prepared_path, **save_options)

    prepared_size = Path(prepared_path).stat().st_size
    while prepared_size > WECHAT_INLINE_IMAGE_MAX_BYTES and quality > 55:
        quality -= 10
        save_options["quality"] = quality
        working_image.save(prepared_path, **save_options)
        prepared_size = Path(prepared_path).stat().st_size
        report["compressed"] = True

    if prepared_size > WECHAT_INLINE_IMAGE_MAX_BYTES and max(working_image.size) > 1600:
        working_image.thumbnail((1600, 1600))
        save_options["quality"] = min(quality, 70)
        working_image.save(prepared_path, **save_options)
        prepared_size = Path(prepared_path).stat().st_size
        report["compressed"] = True
        report["resized"] = True

    if prepared_size > WECHAT_INLINE_IMAGE_MAX_BYTES:
        raise ValueError("wechat_image_file_too_large")

    report["prepared_size"] = prepared_size
    report["target_suffix"] = ".jpg"
    report["transcoded"] = need_transcode or source_path.suffix.lower() != ".jpg"

    logger.info(
        "[%s] 正文图片预检完成 index=%s original_size=%s prepared_size=%s",
        trace_id,
        index,
        original_size,
        prepared_size,
    )
    return prepared_path, cleanup_paths, report


async def _upload_image_with_retry(
    access_token: str,
    file_path: str,
    trace_id: str,
    index: int,
    retries: int = WECHAT_INLINE_IMAGE_UPLOAD_RETRIES,
) -> tuple[str, int]:
    """上传正文图片，失败自动重试。"""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            wechat_url = await wechat_service.upload_article_image(
                access_token=access_token,
                file_path=file_path,
            )
            return wechat_url, attempt
        except Exception as upload_error:
            last_error = upload_error
            logger.warning(
                "[%s] 正文图片上传失败 index=%s attempt=%s/%s error_code=%s",
                trace_id,
                index,
                attempt,
                retries,
                _safe_error_code(upload_error),
            )
            if attempt < retries:
                await asyncio.sleep(0.6 * attempt)

    raise ValueError(_safe_error_code(last_error or "wechat_inline_image_upload_failed"))


async def _rewrite_html_images_for_wechat(
    html_content: str,
    access_token: str,
    trace_id: str,
) -> tuple[str, dict]:
    """将正文中的图片上传到微信并替换为微信URL。"""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_content, "html.parser")
    images = soup.find_all("img")
    stats = {
        "total": len(images),
        "replaced": 0,
        "failed": 0,
        "skipped": 0,
        "details": [],
    }

    logger.info(f"[{trace_id}] 开始重写正文图片: total={len(images)}")

    for index, img in enumerate(images, start=1):
        src = (img.get("src") or "").strip()
        if not src:
            stats["skipped"] += 1
            stats["details"].append({"index": index, "status": "skipped", "reason": "empty_src"})
            logger.info(f"[{trace_id}] 正文图片跳过(index={index}): src 为空")
            continue

        if src.startswith("data:"):
            stats["skipped"] += 1
            stats["details"].append({"index": index, "status": "skipped", "source_kind": "data_uri", "reason": "unsupported"})
            logger.info(f"[{trace_id}] 正文图片跳过(index={index}): data URI 不支持上传")
            continue

        source_kind = _reference_kind(src)
        logger.info("[%s] 正文图片处理 index=%s source_kind=%s", trace_id, index, source_kind)

        temp_path = None
        cleanup_paths: list[str] = []
        try:
            # 1) 准备本地文件
            if src.startswith("http://") or src.startswith("https://"):
                async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
                    response = await client.get(src)
                    response.raise_for_status()
                    suffix = ".jpg"
                    content_type = response.headers.get("content-type", "")
                    if "png" in content_type:
                        suffix = ".png"
                    elif "gif" in content_type:
                        suffix = ".gif"

                    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                        tmp_file.write(response.content)
                        temp_path = tmp_file.name
                        cleanup_paths.append(temp_path)
            else:
                normalized = src.replace("\\", "/")
                if normalized.startswith("/uploads/"):
                    temp_path = str(Path(settings.UPLOAD_DIR) / normalized.replace("/uploads/", "", 1))
                elif normalized.startswith("uploads/"):
                    temp_path = str(Path(settings.UPLOAD_DIR) / normalized.replace("uploads/", "", 1))
                else:
                    path_obj = Path(normalized)
                    temp_path = str(path_obj if path_obj.is_absolute() else (Path(settings.UPLOAD_DIR) / normalized))

            logger.info("[%s] 正文图片解析完成 index=%s", trace_id, index)

            if not temp_path or not Path(temp_path).exists():
                raise ValueError("wechat_image_file_missing")

            upload_path, prepare_cleanup_paths, precheck_report = _prepare_image_for_wechat_upload(
                file_path=temp_path,
                trace_id=trace_id,
                index=index,
            )
            cleanup_paths.extend(prepare_cleanup_paths)

            logger.info(
                f"[{trace_id}] 正文图片上传(index={index}): "
                f"source_size={precheck_report['original_size']} bytes, "
                f"upload_size={precheck_report['prepared_size']} bytes"
            )

            # 2) 上传到微信正文图片接口
            wechat_url, used_attempts = await _upload_image_with_retry(
                access_token=access_token,
                file_path=upload_path,
                trace_id=trace_id,
                index=index,
            )
            img["src"] = wechat_url
            stats["replaced"] += 1
            stats["details"].append({
                "index": index,
                "status": "replaced",
                "source_kind": source_kind,
                "attempts": used_attempts,
                "prepared": precheck_report,
            })
            logger.info("[%s] 正文图片已替换 index=%s", trace_id, index)
        except Exception as image_error:
            stats["failed"] += 1
            stats["details"].append({
                "index": index,
                "status": "failed",
                "source_kind": source_kind,
                "error_code": _safe_error_code(image_error),
            })
            logger.warning(
                "[%s] 正文图片替换失败 index=%s source_kind=%s error_code=%s",
                trace_id,
                index,
                source_kind,
                _safe_error_code(image_error),
            )
        finally:
            for cleanup_path in set(cleanup_paths):
                if cleanup_path and os.path.exists(cleanup_path):
                    try:
                        os.remove(cleanup_path)
                    except Exception:
                        pass

    logger.info(
        f"[{trace_id}] 正文图片重写结束: total={stats['total']}, replaced={stats['replaced']}, "
        f"failed={stats['failed']}, skipped={stats['skipped']}"
    )

    return str(soup), stats


@router.get("/config", response_model=dict)
async def get_wechat_config(db: AsyncSession = Depends(get_db)):
    """
    获取微信配置（隐藏密钥）
    
    Returns:
        微信配置信息（密钥已隐藏）
    """
    try:
        app_id, app_secret, source = await _get_wechat_credentials(db)
        stored = await runtime_credential_service.get(db, "wechat")
        return {
            "configured": bool(app_id and app_secret),
            "app_id_configured": bool(app_id),
            "app_secret_configured": bool(app_secret),
            "app_id": app_id,
            "app_id_masked": _mask_app_id(app_id),
            "config_source": source,
            "draft_writes_enabled": bool(stored.get("draft_writes_enabled", settings.WECHAT_DRAFT_WRITES_ENABLED)),
        }
    except Exception as e:
        logger.error("获取微信配置失败 type=%s", type(e).__name__)
        raise HTTPException(status_code=500, detail="获取微信配置失败") from e


@router.post("/config", response_model=dict)
async def save_wechat_config(request: WeChatConfigWriteRequest, db: AsyncSession = Depends(get_db)):
    """Save encrypted WeChat credentials and non-secret write preferences."""
    app_id = request.app_id.strip()
    if not app_id:
        raise HTTPException(status_code=422, detail="AppID 不能为空")

    current = await runtime_credential_service.get(db, "wechat")
    app_secret = (
        request.app_secret.strip()
        if request.app_secret is not None
        else str(current.get("app_secret") or settings.WECHAT_APP_SECRET or "")
    )
    if not app_secret:
        raise HTTPException(status_code=422, detail="AppSecret 不能为空")

    payload = {
        "app_id": app_id,
        "app_secret": app_secret,
        "draft_writes_enabled": (
            request.draft_writes_enabled
            if request.draft_writes_enabled is not None
            else bool(current.get("draft_writes_enabled", settings.WECHAT_DRAFT_WRITES_ENABLED))
        ),
    }
    await runtime_credential_service.save(db, "wechat", payload)
    settings.WECHAT_APP_ID = app_id
    settings.WECHAT_APP_SECRET = app_secret
    settings.WECHAT_DRAFT_WRITES_ENABLED = bool(payload["draft_writes_enabled"])
    logger.info("微信公众号配置已保存（密钥已加密）")
    return {"success": True, "message": "微信公众号配置已保存，请执行连接测试"}


@router.post("/test", response_model=dict)
async def test_wechat_connection(db: AsyncSession = Depends(get_db)):
    """
    测试微信连接
    
    Returns:
        测试结果
    """
    try:
        app_id, app_secret, _ = await _get_wechat_credentials(db)
        if not app_id or not app_secret:
            raise HTTPException(status_code=400, detail="未配置微信AppID和AppSecret")
        
        logger.info("测试微信连接")
        
        # 尝试获取access_token
        access_token = await wechat_service.get_access_token(
            app_id=app_id,
            app_secret=app_secret
        )
        
        del access_token
        return {
            "success": True,
            "message": "微信连接测试成功",
            "token_obtained": True,
        }
        
    except ValueError as ve:
        error_msg = str(ve)
        status_code, detail = _build_access_token_error_detail(error_msg)
        raise HTTPException(status_code=status_code, detail=detail)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("测试微信连接失败 type=%s", type(e).__name__)
        raise HTTPException(status_code=500, detail="微信连接测试失败") from e


@router.get("/diagnose", response_model=dict)
async def diagnose_wechat_connection(db: AsyncSession = Depends(get_db)):
    """微信诊断：配置、连通性、白名单错误识别。"""
    app_id, app_secret, source = await _get_wechat_credentials(db)

    diagnose_result = {
        "configured": bool(app_id and app_secret),
        "config_source": source,
        "app_id_masked": _mask_app_id(app_id),
        "access_token": {
            "ok": False,
            "detail": None,
        },
    }

    if not app_id or not app_secret:
        diagnose_result["access_token"]["detail"] = {
            "error": "未配置微信公众号",
            "message": "缺少 AppID 或 AppSecret",
            "guide": "请由部署管理员配置 WECHAT_APP_ID 与 WECHAT_APP_SECRET。",
        }
        return diagnose_result

    try:
        token = await wechat_service.get_access_token(app_id=app_id, app_secret=app_secret)
        del token
        diagnose_result["access_token"] = {
            "ok": True,
            "detail": {
                "message": "获取 access_token 成功",
            },
        }
        return diagnose_result
    except ValueError as ve:
        error_msg = str(ve)
        status_code, detail = _build_access_token_error_detail(error_msg)
        diagnose_result["access_token"] = {
            "ok": False,
            "status_code": status_code,
            "detail": detail,
        }
        return diagnose_result
    except Exception as e:
        diagnose_result["access_token"] = {
            "ok": False,
            "status_code": 500,
            "detail": {
                "error": "诊断异常",
                "message": "微信草稿请求失败，请稍后重试",
            },
        }
        return diagnose_result


@router.post("/test-cover-upload/{article_id}", response_model=dict)
async def test_cover_upload(
    article_id: int,
    db: AsyncSession = Depends(get_db)
):
    _require_wechat_draft_write()
    """
    测试文章封面图上传（诊断用）
    
    Args:
        article_id: 文章ID
    
    Returns:
        上传测试结果
    """
    try:
        trace_id = f"covertest-{uuid.uuid4().hex[:8]}"
        logger.info(f"[{trace_id}] 测试封面图上传，文章ID: {article_id}")
        
        # 1. 查询文章
        from ..models.article import Article
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()
        
        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")
        
        if not article.cover_image_url:
            raise HTTPException(status_code=400, detail="文章没有设置封面图")
        
        # 2. 仅从部署环境读取微信凭据
        wechat_app_id, wechat_app_secret, _ = await _get_wechat_credentials(db)
        if not wechat_app_id or not wechat_app_secret:
            raise HTTPException(status_code=400, detail="微信公众号凭据未在部署机密中配置")

        # 3. 获取access_token
        try:
            access_token = await wechat_service.get_access_token(
                app_id=wechat_app_id,
                app_secret=wechat_app_secret,
            )
        except ValueError as ve:
            status_code, detail = _build_access_token_error_detail(str(ve))
            raise HTTPException(status_code=status_code, detail=detail) from ve
        
        # 4. 准备封面图路径
        cover_path = article.cover_image_url
        logger.info("[%s] 封面图诊断开始 source_kind=%s", trace_id, _reference_kind(cover_path))
        
        # 处理URL或本地路径
        if cover_path.startswith('http://') or cover_path.startswith('https://'):
            import httpx
            import hashlib
            
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.get(cover_path, timeout=30.0)
                    response.raise_for_status()
                    
                    filename = f"cover_test_{hashlib.md5(cover_path.encode()).hexdigest()[:8]}.jpg"
                    download_dir = Path(settings.UPLOAD_DIR)
                    download_dir.mkdir(parents=True, exist_ok=True)
                    cover_path = str(download_dir / filename)
                    
                    with open(cover_path, 'wb') as f:
                        f.write(response.content)
                    
                    logger.info("[%s] 封面图下载成功", trace_id)
            except Exception as e:
                raise HTTPException(status_code=400, detail="下载封面图失败") from e
        else:
            # 处理本地路径
            if not Path(cover_path).is_absolute():
                if cover_path.startswith('uploads/'):
                    project_root = Path(__file__).parent.parent.parent.parent
                    cover_path = str(project_root / cover_path)
                else:
                    cover_path = str(Path(settings.UPLOAD_DIR) / cover_path)
        
        # 5. 检查文件
        path_obj = Path(cover_path)
        if not path_obj.exists():
            raise HTTPException(status_code=400, detail="封面图文件不存在")
        
        file_size = path_obj.stat().st_size
        file_ext = path_obj.suffix.lower()
        
        # 6. 尝试上传
        logger.info("[%s] 开始上传封面图 size=%s", trace_id, file_size)
        try:
            media_id = await wechat_service.upload_permanent_material(
                access_token=access_token,
                media_type="thumb",
                file_path=cover_path,
                description={"introduction": article.title}
            )
            
            return {
                "success": True,
                "message": "封面图上传测试成功",
                "trace_id": trace_id,
                "cover_source_kind": _reference_kind(article.cover_image_url),
                "file_size": file_size,
                "file_extension": file_ext,
            }
        except ValueError as ve:
            return {
                "success": False,
                "message": "封面图上传失败",
                "trace_id": trace_id,
                "cover_source_kind": _reference_kind(article.cover_image_url),
                "file_size": file_size,
                "file_extension": file_ext,
                "error_code": _safe_error_code(ve),
            }
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error("测试封面图上传失败 type=%s", type(e).__name__)
        raise HTTPException(status_code=500, detail="封面图上传测试失败") from e


@router.post("/publish", response_model=dict)
async def publish_to_wechat(request: PublishRequest, db: AsyncSession = Depends(get_db)):
    _require_wechat_draft_write()
    """
    发布文章到微信草稿箱

    Args:
        request: 发布请求
        db: 数据库会话

    Returns:
        发布结果
    """
    try:
        trace_id = f"wxapi-{uuid.uuid4().hex[:8]}"
        # 微信凭据只允许部署环境维护
        wechat_app_id, wechat_app_secret, _ = await _get_wechat_credentials(db)
        if not wechat_app_id or not wechat_app_secret:
            raise HTTPException(status_code=400, detail="微信公众号凭据未在部署机密中配置")

        logger.info(f"发布文章到微信，标题: {request.title}")

        quality_result = _enforce_content_quality(
            title=request.title,
            summary=request.digest,
            content=request.content,
        )
        sensitive_words = _enforce_sensitive_content(
            "\n".join([request.title or "", request.digest or "", request.content or ""])
        )
        compliance_result = _enforce_publish_compliance(
            title=request.title,
            content=request.content,
            summary=request.digest,
            declared_qualifications=list(settings.PUBLISH_DECLARED_QUALIFICATIONS or []),
            trace_id=trace_id,
        )

        # 获取access_token
        try:
            access_token = await wechat_service.get_access_token(
                app_id=wechat_app_id,
                app_secret=wechat_app_secret
            )
        except ValueError as ve:
            error_msg = str(ve)
            status_code, detail = _build_access_token_error_detail(error_msg)
            raise HTTPException(status_code=status_code, detail=detail)

        # 创建草稿
        try:
            # 处理封面图：优先使用 cover_media_id，否则从 cover_image_url 上传
            cover_media_id = request.cover_media_id or ""
            
            # 如果未提供 media_id 但提供了图片URL，尝试自动上传
            if not cover_media_id and request.cover_image_url:
                logger.info("[%s] 自动处理封面图 source_kind=%s", trace_id, _reference_kind(request.cover_image_url))
                try:
                    cover_path = request.cover_image_url
                    
                    # 处理URL或本地路径
                    if cover_path.startswith('http://') or cover_path.startswith('https://'):
                        # 下载远程图片
                        import httpx
                        import hashlib
                        
                        async with httpx.AsyncClient() as client:
                            img_response = await client.get(cover_path, timeout=30.0)
                            img_response.raise_for_status()
                            
                            filename = f"cover_auto_{hashlib.md5(cover_path.encode()).hexdigest()[:8]}.jpg"
                            download_dir = Path(settings.UPLOAD_DIR)
                            download_dir.mkdir(parents=True, exist_ok=True)
                            cover_path = str(download_dir / filename)
                            
                            with open(cover_path, 'wb') as f:
                                f.write(img_response.content)
                            
                            logger.info("[%s] 封面图下载成功", trace_id)
                    else:
                        # 处理本地路径
                        if not Path(cover_path).is_absolute():
                            if cover_path.startswith('uploads/'):
                                project_root = Path(__file__).parent.parent.parent.parent
                                cover_path = str(project_root / cover_path)
                            else:
                                cover_path = str(Path(settings.UPLOAD_DIR) / cover_path)
                    
                    # 检查文件是否存在
                    if Path(cover_path).exists():
                        cover_media_id = await wechat_service.upload_permanent_material(
                            access_token=access_token,
                            media_type="thumb",
                            file_path=cover_path,
                            description={"introduction": request.digest or request.title}
                        )
                        logger.info("[%s] 封面图自动上传成功", trace_id)
                    else:
                        logger.warning("[%s] 封面图文件不存在", trace_id)
                except Exception as cover_error:
                    logger.warning("[%s] 封面图自动上传失败 error_code=%s", trace_id, _safe_error_code(cover_error))
                    # 封面上传失败不阻断主流程，继续发布（微信会使用默认封面）
                    cover_media_id = ""
            
            # 转换 Markdown/HTML 为带主题的公众号 HTML
            html_content, format_engine = await _convert_markdown_to_wechat_html(
                request.content,
                theme=getattr(request, "theme", None) or "default",
            )
            logger.info(f"[{trace_id}] 内容已转换为 HTML，转换器: {format_engine}，长度: {len(html_content)} 字符")

            html_content, image_stats = await _rewrite_html_images_for_wechat(
                html_content=html_content,
                access_token=access_token,
                trace_id=trace_id,
            )
            logger.info(f"[{trace_id}] 正文图片重写完成: total={image_stats['total']}, replaced={image_stats['replaced']}, failed={image_stats['failed']}")
            
            # 微信标题限制64字符
            title = request.title[:64] if len(request.title) > 64 else request.title
            
            draft_id = await wechat_service.create_draft(
                access_token=access_token,
                title=title,
                author=request.author,
                digest=request.digest,
                content=html_content,
                cover_media_id=cover_media_id
            )
        except ValueError as ve:
            error_msg = str(ve)
            logger.error("创建草稿失败 error_code=%s", _safe_error_code(error_msg))
            
            if "无法连接" in error_msg or "连接失败" in error_msg:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "error": "无法连接到微信API",
                        "message": "创建草稿时网络连接失败",
                        "guide": "请检查网络连接和代理设置"
                    }
                )
            else:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": "创建草稿失败",
                        "message": "微信草稿创建失败，请检查文章内容与部署配置",
                        "guide": "请检查：\n1. 封面图是否上传成功\n2. 文章标题、摘要长度是否符合规范\n3. 文章内容格式是否正确"
                    }
                )

        logger.info("微信草稿创建成功")

        return {
            "success": True,
            "message": "草稿创建成功",
            "draft_id": draft_id,
            "format_engine": format_engine,
            "image_rewrite": image_stats,
            "quality": quality_result,
            "compliance": compliance_result,
            "trace_id": trace_id,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error("微信草稿请求失败 type=%s", type(e).__name__)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "发布失败",
                "message": "微信草稿请求失败，请稍后重试",
                "guide": "请稍后重试，如问题持续请联系技术支持"
            }
        )


@router.post("/upload-image", response_model=dict)
async def upload_wechat_image(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    _require_wechat_draft_write()
    """
    上传图片到微信并返回media_id
    
    Args:
        file: 图片文件
    
    Returns:
        上传结果，包含media_id和图片URL
    """
    try:
        wechat_app_id, wechat_app_secret, _ = await _get_wechat_credentials(db)
        if not wechat_app_id or not wechat_app_secret:
            raise HTTPException(status_code=400, detail="未配置微信AppID和AppSecret")
        
        logger.info("上传图片到微信")
        
        # 验证文件类型
        if not (file.content_type or "").startswith("image/"):
            raise HTTPException(status_code=400, detail="只支持图片文件")
        
        # 保存到临时目录
        upload_dir = Path(settings.UPLOAD_DIR)
        upload_dir.mkdir(exist_ok=True)
        
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
            raise HTTPException(status_code=400, detail="不支持的图片扩展名")
        file_path = upload_dir / f"wechat_upload_{uuid.uuid4().hex}{suffix}"
        with open(file_path, 'wb') as f:
            shutil.copyfileobj(file.file, f)
        
        # 裁剪图片到微信封面尺寸
        cropped_path = await image_generation_service.crop_image(str(file_path))
        
        # 上传到微信
        access_token = await wechat_service.get_access_token(
            app_id=wechat_app_id,
            app_secret=wechat_app_secret,
        )
        
        media_id = await wechat_service.upload_media(
            access_token=access_token,
            media_type="image",
            file_path=cropped_path
        )
        
        logger.info("微信图片上传成功")
        
        return {
            "success": True,
            "message": "图片上传成功",
            "media_id": media_id,
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("上传图片失败 type=%s", type(e).__name__)
        raise HTTPException(status_code=500, detail="微信图片上传失败") from e

@router.post("/publish-draft/{article_id}", response_model=dict)
async def publish_article_to_wechat_draft(
    article_id: int,
    theme: str = "default",
    db: AsyncSession = Depends(get_db),
):
    _require_wechat_draft_write()
    """
    根据文章ID发布到微信草稿箱

    Args:
        article_id: 文章ID
        theme: 公众号排版主题 ID（query）
        db: 数据库会话

    Returns:
        发布结果
    """
    try:
        trace_id = f"wxpub-{uuid.uuid4().hex[:8]}"
        stage = "init"
        logger.info(f"[{trace_id}] 发布文章到微信草稿箱，文章ID: {article_id}")

        # 1. 从数据库查询文章
        stage = "load_article"
        from ..models.article import Article
        query = select(Article).where(Article.id == article_id)
        result = await db.execute(query)
        article = result.scalar_one_or_none()

        if not article:
            raise HTTPException(status_code=404, detail="文章不存在")

        quality_result = content_quality_service.evaluate(
            title=article.title,
            summary=article.summary or "",
            content=article.content or "",
            source_url=article.source_url,
        )
        article.quality_score = quality_result["score"]
        article.quality_check_status = quality_result["status"]
        article.set_quality_check_data(quality_result)
        article.quality_checked_at = datetime.utcnow()
        await db.commit()
        _raise_for_blocked_content_quality(quality_result)

        sensitive_words = _enforce_sensitive_content(
            "\n".join([
                article.title or "",
                article.summary or "",
                article.content or "",
            ])
        )

        compliance_result = _enforce_publish_compliance(
            title=article.title,
            content=article.content or "",
            summary=article.summary or "",
            declared_qualifications=list(settings.PUBLISH_DECLARED_QUALIFICATIONS or []),
            trace_id=trace_id,
        )

        # 幂等：已有远端草稿时直接复用，避免重复点击/超时重试创建多份草稿
        existing_draft_id = (article.wechat_draft_id or "").strip()
        if existing_draft_id:
            logger.info("[%s] 复用已有微信草稿 article_id=%s", trace_id, article_id)
            return {
                "success": True,
                "message": "已存在微信草稿，已复用现有草稿避免重复创建",
                "draft_id": existing_draft_id,
                "article_id": article_id,
                "reused": True,
                "cover_source": "existing_draft",
                "format_engine": "reused",
                "image_rewrite": {"total": 0, "replaced": 0, "failed": 0, "skipped": 0, "details": []},
                "quality": quality_result,
                "compliance": compliance_result,
                "sensitive_words": sensitive_words,
                "trace_id": trace_id,
                "stage": "reused_existing_draft",
            }

        # 2. 微信凭据只允许部署环境维护
        stage = "load_wechat_config"
        wechat_app_id, wechat_app_secret, _ = await _get_wechat_credentials(db)
        if not wechat_app_id or not wechat_app_secret:
            logger.warning("[%s] 微信部署机密未设置", trace_id)
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "未配置微信公众号",
                    "message": "请在部署环境变量中维护微信公众号凭据",
                    "guide": "请由部署管理员配置 WECHAT_APP_ID 与 WECHAT_APP_SECRET 后重试。",
                    "trace_id": trace_id,
                },
            )

        # 3. 获取access_token
        stage = "get_access_token"
        try:
            access_token = await wechat_service.get_access_token(
                app_id=wechat_app_id,
                app_secret=wechat_app_secret
            )
        except ValueError as ve:
            error_msg = str(ve)
            status_code, detail = _build_access_token_error_detail(error_msg)
            if isinstance(detail, dict):
                detail["trace_id"] = trace_id
            raise HTTPException(status_code=status_code, detail=detail)

        # 4. 处理封面图（优先使用文章原封面，避免发布后封面不一致）
        stage = "upload_cover"
        cover_media_id = ""
        cover_source = "none"
        if not article.cover_image_url:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "缺少封面图",
                    "message": "该文章未设置封面图，无法保证微信草稿封面一致性",
                    "guide": "请先在文章编辑页设置封面图后再发布到微信公众号草稿箱。",
                    "trace_id": trace_id,
                    "stage": stage,
                }
            )

        if article.cover_image_url:
            # 如果文章有封面图，上传到微信
            try:
                # 检查封面图路径
                cover_path = article.cover_image_url
                logger.info("[%s] 处理文章封面 source_kind=%s", trace_id, _reference_kind(cover_path))
                
                if cover_path.startswith('http://') or cover_path.startswith('https://'):
                    # 如果是URL，需要先下载
                    logger.info("[%s] 开始下载远程封面图", trace_id)
                    try:
                        import httpx
                        import hashlib
                        from pathlib import Path
                        
                        # 下载图片
                        async with httpx.AsyncClient() as client:
                            response = await client.get(cover_path, timeout=30.0)
                            response.raise_for_status()
                            
                            # 生成文件名
                            filename = f"cover_downloaded_{hashlib.md5(cover_path.encode()).hexdigest()[:8]}.jpg"
                            download_dir = Path(settings.UPLOAD_DIR)
                            download_dir.mkdir(parents=True, exist_ok=True)
                            cover_path = str(download_dir / filename)
                            
                            # 保存图片
                            with open(cover_path, 'wb') as f:
                                f.write(response.content)
                            
                            logger.info("[%s] 远程封面图下载成功", trace_id)
                    except Exception as download_error:
                        logger.warning("[%s] 下载封面图失败 error_code=%s", trace_id, _safe_error_code(download_error))
                        cover_path = None
                else:
                    # 本地文件路径处理
                    if not Path(cover_path).is_absolute():
                        # 相对路径，需要转换为绝对路径
                        # 如果路径已经包含 uploads/ 前缀，直接使用项目根目录作为基准
                        if cover_path.startswith('uploads/'):
                            # 从项目根目录开始
                            project_root = Path(__file__).parent.parent.parent.parent  # backend/app/api -> backend
                            cover_path = str(project_root / cover_path)
                        else:
                            # 其他相对路径，使用 UPLOAD_DIR 作为基准
                            cover_path = str(Path(settings.UPLOAD_DIR) / cover_path)
                    
                    logger.info("[%s] 本地封面图路径解析完成", trace_id)

                # 检查文件是否存在
                if cover_path and Path(cover_path).exists():
                    cover_media_id = await wechat_service.upload_permanent_material(
                        access_token=access_token,
                        media_type="thumb",
                        file_path=cover_path,
                        description={"introduction": article.summary or article.title}
                    )
                    logger.info("[%s] 封面图上传成功", trace_id)
                    cover_source = "article_cover"
                else:
                    logger.warning("[%s] 封面图文件不存在", trace_id)
            except Exception as img_error:
                logger.warning("[%s] 上传文章封面图失败 error_code=%s", trace_id, _safe_error_code(img_error))

        if not cover_media_id:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "封面图上传失败",
                    "message": "微信草稿封面上传失败，已阻止使用默认蓝底封面以避免与文章封面不一致。",
                    "guide": "请检查文章封面图路径/格式（建议 JPG/PNG）并重新发布。",
                    "trace_id": trace_id,
                }
            )
        
        # 验证 media_id 格式（微信 media_id 通常是较长的字符串）
        if not isinstance(cover_media_id, str) or len(cover_media_id) < 10:
            logger.error("[%s] 封面图 media_id 格式异常", trace_id)
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "封面图 media_id 无效",
                    "message": "上传封面图返回的 media_id 格式不正确",
                    "guide": "请重新上传封面图或检查图片格式（建议 JPG/PNG，大小不超过10MB）。",
                    "trace_id": trace_id,
                }
            )

        # 5. 创建草稿
        stage = "create_draft"
        try:
            # 转换 Markdown/HTML 为带主题的公众号 HTML
            # query theme 优先；否则用文章已保存的 gzh_theme
            resolved_theme = (theme or "").strip()
            if not resolved_theme or resolved_theme == "default":
                resolved_theme = getattr(article, "gzh_theme", None) or "moyu-green"
            html_content, format_engine = await _convert_markdown_to_wechat_html(
                article.content,
                theme=resolved_theme,
            )
            logger.info(f"[{trace_id}] 文章内容已转换为 HTML，转换器: {format_engine}，长度: {len(html_content)} 字符")

            # 重写正文图片为微信可访问URL
            stage = "rewrite_content_images"
            html_content, image_stats = await _rewrite_html_images_for_wechat(
                html_content=html_content,
                access_token=access_token,
                trace_id=trace_id,
            )
            logger.info(f"[{trace_id}] 正文图片重写完成: total={image_stats['total']}, replaced={image_stats['replaced']}, failed={image_stats['failed']}")

            stage = "create_draft"
            
            # 微信标题限制64字符
            title = article.title[:64] if len(article.title) > 64 else article.title
            
            draft_id = await wechat_service.create_draft(
                access_token=access_token,
                title=title,
                author="拾贝猫",
                digest=article.summary or "",
                content=html_content,
                cover_media_id=cover_media_id
            )
        except ValueError as ve:
            error_msg = str(ve)
            if "无法连接" in error_msg or "连接失败" in error_msg:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "error": "无法连接到微信API",
                        "message": "创建草稿时网络连接失败",
                        "guide": "请检查网络连接和代理设置",
                        "trace_id": trace_id,
                        "stage": stage,
                    }
                )
            else:
                raise HTTPException(
                    status_code=500,
                    detail={
                        "error": "创建草稿失败",
                        "message": "微信草稿创建失败，请检查文章内容与部署配置",
                        "guide": "请检查文章内容是否符合微信公众号规范",
                        "trace_id": trace_id,
                        "stage": stage,
                    }
                )

        # 6. 更新文章状态
        stage = "update_article_status"
        article.wechat_draft_id = draft_id
        await db.commit()

        logger.info(f"[{trace_id}] 微信草稿创建成功，文章ID: {article_id}")

        return {
            "success": True,
            "message": "微信草稿已创建，正式发布请前往微信公众平台完成",
            "draft_id": draft_id,
            "article_id": article_id,
            "cover_source": cover_source,
            "format_engine": format_engine,
            "image_rewrite": image_stats,
            "quality": quality_result,
            "compliance": compliance_result,
            "sensitive_words": sensitive_words,
            "reused": False,
            "trace_id": trace_id,
            "stage": "done",
        }

    except HTTPException as he:
        detail = he.detail
        if isinstance(detail, dict):
            detail.setdefault("trace_id", trace_id)
            detail.setdefault("stage", stage)
            raise HTTPException(status_code=he.status_code, detail=detail)
        raise HTTPException(
            status_code=he.status_code,
            detail={
                "error": "发布失败",
                "message": "微信草稿请求失败",
                "trace_id": trace_id,
                "stage": stage,
            },
        )
    except Exception as e:
        logger.error("[%s] 微信草稿请求失败 type=%s", trace_id, type(e).__name__)
        await db.rollback()
        raise HTTPException(
            status_code=500,
            detail={
                "error": "发布失败",
                "message": "微信草稿请求失败，请稍后重试",
                "guide": "请稍后重试，如问题持续请联系技术支持",
                "trace_id": trace_id,
                "stage": stage,
            }
        )
