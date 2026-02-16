"""
微信集成API路由 - 简化版
支持配置管理、连接测试、发布草稿、图片上传
"""

from fastapi import APIRouter, HTTPException, UploadFile, File, Depends
from pydantic import BaseModel, Field
from typing import Optional
from pathlib import Path
import asyncio
import shutil
import re
import socket
import uuid
import tempfile
import os
import httpx
from ..services.wechat_service import wechat_service
from ..services.image_generation_service import image_generation_service
from ..services.markdown_converter import markdown_converter
from ..services.commercial_growth_service import commercial_growth_service
from ..core.config import settings
from ..core.logger import logger
from ..core.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..models.config import AppConfig

router = APIRouter()


WECHAT_INLINE_IMAGE_MAX_BYTES = 8 * 1024 * 1024
WECHAT_INLINE_IMAGE_UPLOAD_RETRIES = 3


def _build_access_token_error_detail(error_msg: str) -> tuple[int, dict]:
    """统一解析 access_token 获取失败错误，返回 (status_code, detail)。"""
    if "无法连接" in error_msg or "连接失败" in error_msg:
        return 503, {
            "error": "无法连接到微信API",
            "message": "网络连接失败，请检查网络设置",
            "guide": "可能的原因：\n1. 网络连接问题\n2. 需要配置代理\n3. 防火墙阻止了连接\n\n建议：\n- 检查网络连接\n- 如在国内，可能需要配置代理\n- 检查防火墙设置",
        }

    if "40164" in error_msg or "invalid ip" in error_msg.lower():
        ip_match = re.search(r"invalid ip\s+([0-9\.]+)", error_msg, re.IGNORECASE)
        detected_ip = ip_match.group(1) if ip_match else "未知"
        return 400, {
            "error": "微信IP白名单校验失败（errcode: 40164）",
            "message": f"当前服务出口IP {detected_ip} 不在微信公众号后台IP白名单中",
            "guide": "请登录 mp.weixin.qq.com → 开发 → 基本配置 → IP白名单，添加该出口IP后重试。\n若本地公网IP经常变化，建议使用固定出口IP的云服务器或代理。",
            "detected_ip": detected_ip,
            "errcode": 40164,
        }

    return 400, {
        "error": "获取微信access_token失败",
        "message": error_msg,
        "guide": "请检查AppID和AppSecret是否正确",
    }


class WeChatConfig(BaseModel):
    """微信配置模型"""
    app_id: str = Field(..., description="公众号AppID")
    app_secret: str = Field(..., description="公众号AppSecret")


class PublishRequest(BaseModel):
    """发布请求模型"""
    title: str = Field(..., description="文章标题")
    content: str = Field(..., description="文章内容（HTML格式）")
    digest: str = Field(default="", description="摘要")
    cover_media_id: str = Field(default="", description="封面图media_id（优先使用）")
    cover_image_url: str = Field(default="", description="封面图URL（当media_id为空时自动上传）")
    author: str = Field(default="拾贝猫", description="作者")
    declared_qualifications: list[str] = Field(default_factory=list, description="已具备的合规资质标识")
    skip_compliance_gate: bool = Field(default=False, description="是否跳过发布前资质闸门（仅调试）")


def _mask_app_id(app_id: str) -> str:
    if not app_id:
        return ""
    if len(app_id) <= 8:
        return app_id[:2] + "***"
    return f"{app_id[:4]}***{app_id[-4:]}"


async def _get_wechat_credentials(db: AsyncSession) -> tuple[str, str, str]:
    """返回 (app_id, app_secret, source)。"""
    result = await db.execute(select(AppConfig).order_by(AppConfig.id.desc()))
    config = result.scalar_one_or_none()
    if config and config.wechat_app_id and config.wechat_app_secret:
        return config.wechat_app_id, config.wechat_app_secret, "database"
    return settings.WECHAT_APP_ID or "", settings.WECHAT_APP_SECRET or "", "env"


def _detect_local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "unknown"


async def _convert_markdown_to_wechat_html(markdown_text: str) -> tuple[str, str]:
    """优先使用高级转换器，失败时回退简单转换。返回 (html, engine)。"""
    try:
        html = await markdown_converter.convert_to_wechat_html(markdown_text, inline_css=True)
        return html, "advanced"
    except Exception as e:
        logger.warning(f"高级转换器失败，回退简单转换: {e}")
        return wechat_service._simple_markdown_to_html(markdown_text), "simple"


def _prepare_image_for_wechat_upload(
    file_path: str,
    trace_id: str,
    index: int,
) -> tuple[str, list[str], dict]:
    """发布前图片预检：格式/大小检查，必要时转码压缩。"""
    source_path = Path(file_path)
    if not source_path.exists():
        raise ValueError(f"图片文件不存在: {file_path}")

    original_size = source_path.stat().st_size
    if original_size <= 0:
        raise ValueError(f"图片文件为空: {file_path}")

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
            raise ValueError(f"图片格式不支持且无法转码: {pil_error}")
        logger.warning(f"[{trace_id}] PIL 不可用，跳过图片压缩(index={index}): {pil_error}")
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
        raise ValueError(
            f"图片过大，压缩后仍超限: {prepared_size} bytes > {WECHAT_INLINE_IMAGE_MAX_BYTES} bytes"
        )

    report["prepared_size"] = prepared_size
    report["target_suffix"] = ".jpg"
    report["transcoded"] = need_transcode or source_path.suffix.lower() != ".jpg"

    logger.info(
        f"[{trace_id}] 正文图片预检完成(index={index}): "
        f"{source_path.name} {original_size} -> {prepared_size} bytes"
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
                f"[{trace_id}] 正文图片上传失败(index={index}, attempt={attempt}/{retries}): {upload_error}"
            )
            if attempt < retries:
                await asyncio.sleep(0.6 * attempt)

    raise ValueError(f"正文图片上传重试失败: {last_error}")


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
            stats["details"].append({"index": index, "status": "skipped", "src": src[:32], "reason": "data_uri"})
            logger.info(f"[{trace_id}] 正文图片跳过(index={index}): data URI 不支持上传")
            continue

        logger.info(f"[{trace_id}] 正文图片处理(index={index}): src={src}")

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

            logger.info(f"[{trace_id}] 正文图片解析(index={index}): resolved_path={temp_path}")

            if not temp_path or not Path(temp_path).exists():
                raise ValueError(f"图片文件不存在: {src}")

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
                "src": src,
                "wechat_url": wechat_url,
                "attempts": used_attempts,
                "prepared": precheck_report,
            })
            logger.info(f"[{trace_id}] 正文图片已替换(index={index}): {src} -> {wechat_url}")
        except Exception as image_error:
            stats["failed"] += 1
            stats["details"].append({
                "index": index,
                "status": "failed",
                "src": src,
                "error": str(image_error),
            })
            logger.warning(f"[{trace_id}] 正文图片替换失败(index={index}): src={src}, error={image_error}")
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
async def get_wechat_config():
    """
    获取微信配置（隐藏密钥）
    
    Returns:
        微信配置信息（密钥已隐藏）
    """
    try:
        return {
            "app_id": settings.WECHAT_APP_ID,
            "app_secret": "***隐藏***" if settings.WECHAT_APP_SECRET else None,
            "configured": bool(settings.WECHAT_APP_ID and settings.WECHAT_APP_SECRET)
        }
    except Exception as e:
        logger.error(f"获取微信配置失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取配置失败: {str(e)}")


@router.post("/test", response_model=dict)
async def test_wechat_connection():
    """
    测试微信连接
    
    Returns:
        测试结果
    """
    try:
        if not settings.WECHAT_APP_ID or not settings.WECHAT_APP_SECRET:
            raise HTTPException(status_code=400, detail="未配置微信AppID和AppSecret")
        
        logger.info("测试微信连接")
        
        # 尝试获取access_token
        access_token = await wechat_service.get_access_token(
            app_id=settings.WECHAT_APP_ID,
            app_secret=settings.WECHAT_APP_SECRET
        )
        
        return {
            "success": True,
            "message": "微信连接测试成功",
            "access_token": access_token[:20] + "..."  # 只显示部分token
        }
        
    except ValueError as ve:
        error_msg = str(ve)
        status_code, detail = _build_access_token_error_detail(error_msg)
        raise HTTPException(status_code=status_code, detail=detail)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"测试微信连接失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"连接测试失败: {str(e)}")


@router.get("/diagnose", response_model=dict)
async def diagnose_wechat_connection(db: AsyncSession = Depends(get_db)):
    """微信诊断：配置、连通性、白名单错误识别。"""
    app_id, app_secret, source = await _get_wechat_credentials(db)

    diagnose_result = {
        "configured": bool(app_id and app_secret),
        "config_source": source,
        "app_id_masked": _mask_app_id(app_id),
        "local_ip": _detect_local_ip(),
        "access_token": {
            "ok": False,
            "detail": None,
        },
    }

    if not app_id or not app_secret:
        diagnose_result["access_token"]["detail"] = {
            "error": "未配置微信公众号",
            "message": "缺少 AppID 或 AppSecret",
            "guide": "请先在系统设置中配置微信公众号参数。",
        }
        return diagnose_result

    try:
        token = await wechat_service.get_access_token(app_id=app_id, app_secret=app_secret)
        diagnose_result["access_token"] = {
            "ok": True,
            "token_preview": token[:20] + "...",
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
                "message": str(e),
            },
        }
        return diagnose_result


@router.post("/test-cover-upload/{article_id}", response_model=dict)
async def test_cover_upload(
    article_id: int,
    db: AsyncSession = Depends(get_db)
):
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
        
        # 2. 获取微信配置
        query_config = select(AppConfig).order_by(AppConfig.id.desc())
        result_config = await db.execute(query_config)
        config = result_config.scalar_one_or_none()
        
        if not config or not config.wechat_app_id or not config.wechat_app_secret:
            raise HTTPException(status_code=400, detail="未配置微信公众号")
        
        # 3. 获取access_token
        try:
            access_token = await wechat_service.get_access_token(
                app_id=config.wechat_app_id,
                app_secret=config.wechat_app_secret
            )
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=f"获取access_token失败: {ve}")
        
        # 4. 准备封面图路径
        cover_path = article.cover_image_url
        logger.info(f"[{trace_id}] 原始封面图路径: {cover_path}")
        
        # 处理URL或本地路径
        if cover_path.startswith('http://') or cover_path.startswith('https://'):
            import httpx
            import hashlib
            from pathlib import Path
            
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
                    
                    logger.info(f"[{trace_id}] 封面图下载成功: {cover_path}")
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"下载封面图失败: {e}")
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
            raise HTTPException(status_code=400, detail=f"封面图文件不存在: {cover_path}")
        
        file_size = path_obj.stat().st_size
        file_ext = path_obj.suffix.lower()
        
        # 6. 尝试上传
        logger.info(f"[{trace_id}] 开始上传封面图: {cover_path}, 大小: {file_size}字节")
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
                "cover_path": str(cover_path),
                "file_size": file_size,
                "file_extension": file_ext,
                "media_id": media_id,
                "media_id_length": len(media_id),
            }
        except ValueError as ve:
            return {
                "success": False,
                "message": f"上传失败: {ve}",
                "trace_id": trace_id,
                "cover_path": str(cover_path),
                "file_size": file_size,
                "file_extension": file_ext,
                "error": str(ve),
            }
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"测试封面图上传失败: {e}")
        raise HTTPException(status_code=500, detail=f"测试失败: {e}")


@router.post("/publish", response_model=dict)
async def publish_to_wechat(request: PublishRequest, db: AsyncSession = Depends(get_db)):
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
        # 从数据库读取微信配置
        result = await db.execute(select(AppConfig))
        config = result.scalar_one_or_none()
        
        if config and config.wechat_app_id and config.wechat_app_secret:
            wechat_app_id = config.wechat_app_id
            wechat_app_secret = config.wechat_app_secret
        else:
            logger.warning("数据库未找到微信配置，回退到环境变量")
            wechat_app_id = settings.WECHAT_APP_ID or ""
            wechat_app_secret = settings.WECHAT_APP_SECRET or ""

        logger.info(f"发布文章到微信，标题: {request.title}")

        compliance_result = commercial_growth_service.check_publish_compliance(
            title=request.title,
            content=request.content,
            summary=request.digest,
            declared_qualifications=request.declared_qualifications,
        )

        if settings.PUBLISH_COMPLIANCE_GATE_ENABLED and not request.skip_compliance_gate:
            if compliance_result["block_publish"]:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": "发布前资质闸门拦截",
                        "message": "检测到可能需要专项资质的内容，已阻止发布以降低限流/处罚风险。",
                        "compliance": compliance_result,
                    }
                )

            if compliance_result["warnings"]:
                logger.warning(
                    f"[{trace_id}] 发布前资质闸门预警: {compliance_result['warnings']}"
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
                logger.info(f"[{trace_id}] 从封面图URL自动上传: {request.cover_image_url}")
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
                            
                            logger.info(f"[{trace_id}] 封面图下载成功: {cover_path}")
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
                        logger.info(f"[{trace_id}] 封面图自动上传成功: {cover_media_id}")
                    else:
                        logger.warning(f"[{trace_id}] 封面图文件不存在: {cover_path}")
                except Exception as cover_error:
                    logger.warning(f"[{trace_id}] 封面图自动上传失败: {cover_error}")
                    # 封面上传失败不阻断主流程，继续发布（微信会使用默认封面）
                    cover_media_id = ""
            
            # 转换 Markdown 为 HTML（优先高级转换）
            html_content, format_engine = await _convert_markdown_to_wechat_html(request.content)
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
            logger.error(f"创建草稿时发生错误: {error_msg}")
            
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
                        "message": error_msg,
                        "guide": "请检查：\n1. 封面图是否上传成功\n2. 文章标题、摘要长度是否符合规范\n3. 文章内容格式是否正确"
                    }
                )

        logger.info(f"草稿创建成功: {draft_id}")

        return {
            "success": True,
            "message": "草稿创建成功",
            "draft_id": draft_id,
            "format_engine": format_engine,
            "image_rewrite": image_stats,
            "compliance": compliance_result,
            "trace_id": trace_id,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"发布到微信失败: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "发布失败",
                "message": str(e),
                "guide": "请稍后重试，如问题持续请联系技术支持"
            }
        )


@router.post("/upload-image", response_model=dict)
async def upload_wechat_image(file: UploadFile = File(...)):
    """
    上传图片到微信并返回media_id
    
    Args:
        file: 图片文件
    
    Returns:
        上传结果，包含media_id和图片URL
    """
    try:
        if not settings.WECHAT_APP_ID or not settings.WECHAT_APP_SECRET:
            raise HTTPException(status_code=400, detail="未配置微信AppID和AppSecret")
        
        logger.info(f"上传图片到微信，文件名: {file.filename}")
        
        # 验证文件类型
        if not file.content_type.startswith('image/'):
            raise HTTPException(status_code=400, detail="只支持图片文件")
        
        # 保存到临时目录
        upload_dir = Path(settings.UPLOAD_DIR)
        upload_dir.mkdir(exist_ok=True)
        
        file_path = upload_dir / file.filename
        with open(file_path, 'wb') as f:
            shutil.copyfileobj(file.file, f)
        
        # 裁剪图片到微信封面尺寸
        cropped_path = await image_generation_service.crop_image(str(file_path))
        
        # 上传到微信
        access_token = await wechat_service.get_access_token(
            app_id=settings.WECHAT_APP_ID,
            app_secret=settings.WECHAT_APP_SECRET
        )
        
        media_id = await wechat_service.upload_media(
            access_token=access_token,
            media_type="image",
            file_path=cropped_path
        )
        
        logger.info(f"图片上传成功，media_id: {media_id}")
        
        return {
            "success": True,
            "message": "图片上传成功",
            "media_id": media_id,
            "image_path": cropped_path
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"上传图片失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"上传失败: {str(e)}")

@router.post("/publish-draft/{article_id}", response_model=dict)
async def publish_article_to_wechat_draft(
    article_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    根据文章ID发布到微信草稿箱

    Args:
        article_id: 文章ID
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

        # 2. 从数据库读取微信配置
        stage = "load_wechat_config"
        query_config = select(AppConfig).order_by(AppConfig.id.desc())
        result_config = await db.execute(query_config)
        config = result_config.scalar_one_or_none()

        if not config or not config.wechat_app_id or not config.wechat_app_secret:
            logger.warning(f"[{trace_id}] 微信配置未设置")
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "未配置微信公众号",
                    "message": "请先在系统设置中配置微信公众号的AppID和AppSecret",
                    "guide": "1. 访问 http://localhost:3000/settings\n2. 配置微信公众号的AppID和AppSecret\n3. 保存配置",
                    "trace_id": trace_id,
                }
            )

        wechat_app_id = config.wechat_app_id
        wechat_app_secret = config.wechat_app_secret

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
                logger.info(f"[{trace_id}] 文章封面图路径: {cover_path}")
                
                if cover_path.startswith('http://') or cover_path.startswith('https://'):
                    # 如果是URL，需要先下载
                    logger.info(f"封面图是URL，开始下载: {cover_path}")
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
                            
                            logger.info(f"封面图下载成功: {cover_path}")
                    except Exception as download_error:
                        logger.error(f"下载封面图失败: {download_error}")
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
                    
                    logger.info(f"转换后的封面图绝对路径: {cover_path}")

                # 检查文件是否存在
                if cover_path and Path(cover_path).exists():
                    cover_media_id = await wechat_service.upload_permanent_material(
                        access_token=access_token,
                        media_type="thumb",
                        file_path=cover_path,
                        description={"introduction": article.summary or article.title}
                    )
                    logger.info(f"封面图上传成功: {cover_media_id}")
                    cover_source = "article_cover"
                else:
                    logger.warning(f"[{trace_id}] 封面图文件不存在: {cover_path}")
            except Exception as img_error:
                logger.warning(f"[{trace_id}] 上传文章封面图失败: {str(img_error)}")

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
            logger.error(f"[{trace_id}] 封面图 media_id 格式异常: {cover_media_id}")
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "封面图 media_id 无效",
                    "message": f"上传封面图返回的 media_id 格式不正确: {cover_media_id}",
                    "guide": "请重新上传封面图或检查图片格式（建议 JPG/PNG，大小不超过10MB）。",
                    "trace_id": trace_id,
                }
            )

        # 5. 创建草稿
        stage = "create_draft"
        try:
            # 转换 Markdown 为 HTML（优先高级转换）
            html_content, format_engine = await _convert_markdown_to_wechat_html(article.content)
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
                        "message": error_msg,
                        "guide": "请检查文章内容是否符合微信公众号规范",
                        "trace_id": trace_id,
                        "stage": stage,
                    }
                )

        # 6. 更新文章状态
        stage = "update_article_status"
        from ..models.article import ArticleStatus
        article.wechat_draft_id = draft_id
        article.status = ArticleStatus.PUBLISHED
        await db.commit()

        logger.info(f"[{trace_id}] 文章发布成功，草稿ID: {draft_id}")

        return {
            "success": True,
            "message": "发布到微信草稿箱成功",
            "draft_id": draft_id,
            "article_id": article_id,
            "cover_source": cover_source,
            "format_engine": format_engine,
            "image_rewrite": image_stats,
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
                "message": str(detail),
                "trace_id": trace_id,
                "stage": stage,
            },
        )
    except Exception as e:
        logger.error(f"[{trace_id}] 发布到微信失败: {str(e)}")
        await db.rollback()
        raise HTTPException(
            status_code=500,
            detail={
                "error": "发布失败",
                "message": str(e),
                "guide": "请稍后重试，如问题持续请联系技术支持",
                "trace_id": trace_id,
                "stage": stage,
            }
        )
