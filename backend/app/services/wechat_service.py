"""
微信发布服务（增强版）
支持自动发布到微信公众号，包括图文消息、草稿、定时发布等
"""

from typing import Any, Dict, Optional

import httpx

from ..core.config import settings
from ..core.logger import logger
from ..core.lazy_http import LazyAsyncClient


class WeChatPublishService:
    """微信发布服务 - 增强版"""

    @staticmethod
    def _require_draft_write_enabled() -> None:
        if not settings.WECHAT_DRAFT_WRITES_ENABLED:
            raise RuntimeError("wechat_draft_write_disabled")

    @staticmethod
    def _reject_formal_publish() -> None:
        raise RuntimeError("formal_wechat_publish_disabled")

    def __init__(self):
        # 增强HTTP客户端配置
        # 明确禁用代理，避免代理配置问题
        self.http_client = LazyAsyncClient(lambda: httpx.AsyncClient(
            verify=True,  # 启用SSL证书验证（安全）
            timeout=httpx.Timeout(120.0, connect=10.0, read=60.0, write=60.0),
            follow_redirects=True,
            limits=httpx.Limits(
                max_keepalive_connections=5, max_connections=10, keepalive_expiry=30.0
            ),
            # 明确禁用代理
            trust_env=False,
        ))

    async def get_access_token(self, app_id: str, app_secret: str) -> str:
        """Fetch a token for connection checks without logging credentials or payloads."""
        try:
            response = await self.http_client.get(
                "https://api.weixin.qq.com/cgi-bin/token",
                params={
                    "grant_type": "client_credential",
                    "appid": app_id,
                    "secret": app_secret,
                },
            )
            response.raise_for_status()
            data = response.json()
            token = data.get("access_token")
            if not isinstance(token, str) or not token:
                errcode = data.get("errcode", "unknown")
                logger.warning(
                    "微信 access_token 请求被拒绝 errcode=%s",
                    errcode,
                )
                raise ValueError(f"wechat_access_token_rejected:{errcode}")
            logger.info("微信 access_token 获取成功")
            return token
        except ValueError as error:
            if str(error).startswith("wechat_"):
                raise
            logger.warning("微信 access_token 响应格式无效")
            raise ValueError("wechat_access_token_invalid_response") from None
        except (httpx.ConnectError, httpx.TimeoutException):
            logger.warning("微信 access_token 请求网络失败")
            raise ValueError("wechat_access_token_unavailable") from None
        except Exception as error:
            logger.warning("微信 access_token 请求失败 type=%s", type(error).__name__)
            raise ValueError("wechat_access_token_failed") from None

    async def upload_media(
        self,
        access_token: str,
        media_type: str,
        file_path: str,
    ) -> str:
        """Upload temporary media when the draft-write capability is enabled."""
        self._require_draft_write_enabled()
        try:
            with open(file_path, "rb") as file_obj:
                response = await self.http_client.post(
                    "https://api.weixin.qq.com/cgi-bin/media/upload",
                    params={"access_token": access_token, "type": media_type},
                    files={"media": file_obj},
                )
            response.raise_for_status()
            data = response.json()
            media_id = data.get("media_id")
            if not isinstance(media_id, str) or not media_id:
                logger.warning("微信临时素材上传失败 errcode=%s", data.get("errcode", "unknown"))
                raise ValueError("wechat_media_upload_rejected")
            return media_id
        except ValueError as error:
            if str(error).startswith("wechat_"):
                raise
            raise ValueError("wechat_media_upload_invalid_response") from None
        except (OSError, httpx.HTTPError):
            logger.warning("微信临时素材上传失败")
            raise ValueError("wechat_media_upload_failed") from None

    async def upload_article_image(self, access_token: str, file_path: str) -> str:
        """Upload an inline article image when draft writes are enabled."""
        self._require_draft_write_enabled()
        try:
            with open(file_path, "rb") as file_obj:
                response = await self.http_client.post(
                    "https://api.weixin.qq.com/cgi-bin/media/uploadimg",
                    params={"access_token": access_token},
                    files={"media": file_obj},
                )
            response.raise_for_status()
            data = response.json()
            image_url = data.get("url")
            if not isinstance(image_url, str) or not image_url:
                logger.warning("微信正文图片上传失败 errcode=%s", data.get("errcode", "unknown"))
                raise ValueError("wechat_article_image_upload_rejected")
            return image_url
        except ValueError as error:
            if str(error).startswith("wechat_"):
                raise
            raise ValueError("wechat_article_image_invalid_response") from None
        except (OSError, httpx.HTTPError):
            logger.warning("微信正文图片上传失败")
            raise ValueError("wechat_article_image_upload_failed") from None

    async def upload_permanent_material(
        self,
        access_token: str,
        media_type: str,
        file_path: str,
        description: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Upload permanent media when the draft-write capability is enabled."""
        self._require_draft_write_enabled()
        import json
        import os

        if not os.path.exists(file_path):
            raise ValueError("wechat_material_file_missing")
        if os.path.getsize(file_path) > 10 * 1024 * 1024:
            raise ValueError("wechat_material_file_too_large")

        try:
            with open(file_path, "rb") as file_obj:
                files: Dict[str, Any] = {"media": file_obj}
                if description:
                    files["description"] = (
                        None,
                        json.dumps(description, ensure_ascii=False),
                        "application/json",
                    )
                response = await self.http_client.post(
                    "https://api.weixin.qq.com/cgi-bin/material/add_material",
                    params={"access_token": access_token, "type": media_type},
                    files=files,
                )
            response.raise_for_status()
            data = response.json()
            media_id = data.get("media_id")
            if not isinstance(media_id, str) or not media_id:
                logger.warning("微信永久素材上传失败 errcode=%s", data.get("errcode", "unknown"))
                raise ValueError("wechat_material_upload_rejected")
            return media_id
        except ValueError as error:
            if str(error).startswith("wechat_"):
                raise
            raise ValueError("wechat_material_invalid_response") from None
        except (OSError, httpx.HTTPError):
            logger.warning("微信永久素材上传失败")
            raise ValueError("wechat_material_upload_failed") from None

    async def create_draft(
        self,
        access_token: str,
        title: str,
        author: str,
        digest: str,
        content: str,
        cover_media_id: str,
        content_source_url: str = "",
        need_open_comment: int = 0,
        only_fans_can_comment: int = 0,
    ) -> str:
        """Create a WeChat draft behind the draft-write capability gate."""
        self._require_draft_write_enabled()
        if not cover_media_id:
            raise ValueError("wechat_cover_media_required")

        article = {
            "title": title[:64],
            "author": author[:8],
            "digest": digest[:120],
            "content": content,
            "content_source_url": content_source_url,
            "thumb_media_id": cover_media_id,
            "show_cover_pic": 1,
            "need_open_comment": need_open_comment,
            "only_fans_can_comment": only_fans_can_comment,
        }
        try:
            response = await self.http_client.post(
                "https://api.weixin.qq.com/cgi-bin/draft/add",
                params={"access_token": access_token},
                json={"articles": [article]},
            )
            response.raise_for_status()
            data = response.json()
            draft_id = data.get("media_id")
            if not isinstance(draft_id, str) or not draft_id:
                logger.warning("微信草稿创建失败 errcode=%s", data.get("errcode", "unknown"))
                raise ValueError("wechat_draft_create_rejected")
            logger.info("微信草稿创建成功")
            return draft_id
        except ValueError as error:
            if str(error).startswith("wechat_"):
                raise
            raise ValueError("wechat_draft_invalid_response") from None
        except httpx.HTTPError:
            logger.warning("微信草稿创建请求失败")
            raise ValueError("wechat_draft_create_failed") from None

    async def publish_article(
        self,
        access_token: str,
        draft_id: str,
        is_to_all: bool = False,
        tag_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Formal WeChat publishing is intentionally unsupported."""
        del access_token, draft_id, is_to_all, tag_id
        self._reject_formal_publish()

    async def get_publish_status(
        self,
        access_token: str,
        publish_id: str,
    ) -> Dict[str, Any]:
        """Formal publish status is unavailable because formal publishing is unsupported."""
        del access_token, publish_id
        self._reject_formal_publish()

    async def delete_draft(self, access_token: str, draft_id: str) -> bool:
        """Delete a WeChat draft behind the draft-write capability gate."""
        self._require_draft_write_enabled()
        try:
            response = await self.http_client.post(
                "https://api.weixin.qq.com/cgi-bin/draft/delete",
                params={"access_token": access_token},
                json={"media_id": draft_id},
            )
            response.raise_for_status()
            data = response.json()
            return data.get("errcode") == 0
        except (ValueError, httpx.HTTPError):
            logger.warning("微信草稿删除请求失败")
            raise ValueError("wechat_draft_delete_failed") from None

    async def auto_publish(
        self,
        app_id: str,
        app_secret: str,
        title: str,
        author: str,
        digest: str,
        content: str,
        cover_image_path: str,
        is_to_all: bool = False,
        tag_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Automatic formal publishing is intentionally unsupported."""
        del app_id, app_secret, title, author, digest, content, cover_image_path, is_to_all, tag_id
        self._reject_formal_publish()

    async def auto_publish_from_markdown(
        self,
        app_id: str,
        app_secret: str,
        title: str,
        author: str,
        markdown_content: str,
        cover_image_path: str,
        is_to_all: bool = False,
        tag_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Automatic formal publishing is intentionally unsupported."""
        del app_id, app_secret, title, author, markdown_content, cover_image_path, is_to_all, tag_id
        self._reject_formal_publish()

    def _simple_markdown_to_html(self, markdown_content: str) -> str:
        """简单的 Markdown 转 HTML（基于成功脚本的逻辑）"""
        import re

        html = markdown_content

        # 转换标题
        html = re.sub(r"^### (.*?)$", r"<h3>\1</h3>", html, flags=re.MULTILINE)
        html = re.sub(r"^## (.*?)$", r"<h2>\1</h2>", html, flags=re.MULTILINE)
        html = re.sub(r"^# (.*?)$", r"<h1>\1</h1>", html, flags=re.MULTILINE)

        # 转换粗体
        html = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", html)

        # 转换列表
        html = re.sub(r"^\* (.*?)$", r"<p>\1</p>", html, flags=re.MULTILINE)
        html = re.sub(r"^- (.*?)$", r"<p>\1</p>", html, flags=re.MULTILINE)

        # 转换段落
        html = re.sub(r"\n\n", "</p><p>", html)

        # 包装在 section 标签中
        html = f"<section><p>{html}</p></section>"

        return html

    async def publish_from_markdown_simple(
        self,
        app_id: str,
        app_secret: str,
        title: str,
        author: str,
        markdown_content: str,
        summary: str = "",
        cover_image_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Legacy Markdown publishing is intentionally unsupported."""
        del app_id, app_secret, title, author, markdown_content, summary, cover_image_path
        self._reject_formal_publish()

    async def close(self):
        """关闭HTTP客户端"""
        await self.http_client.aclose()


# 全局实例
wechat_service = WeChatPublishService()
