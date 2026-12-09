"""
图片生成服务提供商实现
支持多种AI图片生成平台
"""
from typing import Dict, List, Optional, Any
import asyncio
import httpx
import json
import re
import time
import urllib.parse
from abc import ABC, abstractmethod
from pathlib import Path
import uuid

from ..core.logger import logger
from ..core.config import settings


class BaseImageProvider(ABC):
    """图片生成提供商基类"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(120.0, connect=30.0, read=120.0),
            follow_redirects=True,
            trust_env=False,
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
        )
        self.last_error: Optional[str] = None
    
    @abstractmethod
    async def generate(
        self,
        prompt: str,
        width: int = 900,
        height: int = 500,
        **kwargs
    ) -> Optional[str]:
        """生成图片，返回本地文件路径"""
        pass
    
    @abstractmethod
    def validate_config(self) -> bool:
        """验证配置是否有效"""
        pass
    
    async def close(self):
        """关闭HTTP客户端"""
        await self.http_client.aclose()
    
    def _generate_temp_path(self, suffix: str = ".jpg") -> str:
        """生成临时文件路径"""
        upload_dir = Path(settings.UPLOAD_DIR)
        upload_dir.mkdir(parents=True, exist_ok=True)
        return str(upload_dir / f"cover_{uuid.uuid4().hex[:16]}{suffix}")

    @staticmethod
    def compact_prompt(prompt: str, max_length: int = 280, positive_only: bool = False) -> str:
        """压缩长提示词：主体/场景可截断，强制约束永远追加在尾部。

        positive_only=True 时用于扩散模型（Pollinations/flux）：改用纯正向的强制约束，
        并剔除内容中的否定短句。扩散模型不理解「无文字/no text」，正向串里出现这些
        名词反而会诱导模型画出文字、水印，因此只描述期望画面，不写禁止项。
        """
        text = (prompt or "").strip()
        mandatory = "微信公众号编辑配图，单一主体，细节准确，无文字，无字母，无Logo，无水印，无二维码"
        positive_mandatory = "微信公众号编辑配图，单一主体，构图干净，自然光线，画面真实，细节丰富"
        fallback = "editorial WeChat illustration, one clear subject, natural light, clean composition"
        if not text:
            return fallback
        if positive_only:
            mandatory = positive_mandatory

        def extract(label: str) -> str:
            match = re.search(rf"【{label}】\s*([^\n【]+)", text)
            return re.sub(r"\s+", " ", match.group(1)).strip(" ，,") if match else ""

        paragraph_match = re.search(r"(?:段落|章节)《([^》]{2,50})》", text)
        title_match = re.search(r"《([^》]{2,60})》", text)
        theme_match = re.search(r"文章主题[：:]\s*([^\n【]+)", text)
        subject = extract("画面主体")
        if not subject and paragraph_match and not re.fullmatch(r"核心段落\d+", paragraph_match.group(1).strip()):
            subject = paragraph_match.group(1).strip()
        if not subject and title_match:
            subject = title_match.group(1).strip()
        if not subject and theme_match:
            subject = theme_match.group(1).strip()

        scene = extract("段落内容") or extract("具体场景") or extract("文章语义") or extract("场景动作")
        medium = extract("视觉媒介") or extract("风格要求")
        composition = extract("构图") or extract("构图要求")
        prototype = extract("视觉原型")

        content_parts: list[str] = []
        for part in [subject, scene, prototype, medium, composition]:
            if not part:
                continue
            if content_parts:
                prev = content_parts[-1]
                if part == prev or part in prev:
                    continue
                if prev in part:
                    content_parts[-1] = part
                    continue
            content_parts.append(part)
        content = "，".join(content_parts)
        content = re.sub(r"[\n\t]+", "，", content)
        content = re.sub(r"\s+", " ", content).strip(" ，,")
        content = re.sub(r"[，,]{2,}", "，", content)

        # 已经是干净的短提示（如 LLM 改写好的英文串），没有中文模板标记时直接沿用，
        # 避免模板抽取落空后只剩强制约束、丢掉真正的画面描述。
        if not content:
            plain = re.sub(r"[\n\t]+", " ", text)
            plain = re.sub(r"\s+", " ", plain).strip(" ，,")
            if plain and "【" not in plain and "《" not in plain:
                content = plain

        # 纯英文/ASCII 内容改用英文强制约束与英文分隔符，避免中英混排干扰扩散模型
        is_english = bool(content) and not re.search(r"[一-鿿]", content)
        if is_english:
            mandatory = (
                "editorial illustration, one clear subject, clean composition, natural light, realistic, highly detailed"
                if positive_only
                else "editorial WeChat illustration, one clear subject, natural light, no text, no watermark, no logo"
            )
            separator = ", "
        else:
            separator = "，"

        if positive_only:
            # 剔除否定短句，避免把「无文字/避免水印/no logo」送进正向提示误导扩散模型
            clauses = re.split(r"[，,]", content)
            negation = re.compile(r"(无|不要|避免|禁止|杜绝|不含|no\s|avoid|without|deformed|duplicated)", re.IGNORECASE)
            content = separator.join(clause.strip() for clause in clauses if clause.strip() and not negation.search(clause))
            content = content.strip(" ，,")

        content = BaseImageProvider._collapse_repeated_clauses(content, separator)

        # 为强制约束预留预算，截断只发生在内容段
        reserved = len(mandatory) + len(separator)
        budget = max(48, max_length - reserved)
        if len(content) > budget:
            content = content[: budget - 1].rstrip("，,;； ") + "…"
        cleaned = separator.join([part for part in [content, mandatory] if part])
        if len(cleaned) > max_length:
            # 极端情况下仍保证 mandatory 完整
            head_budget = max(24, max_length - reserved)
            content = (content[: head_budget - 1].rstrip("，,;； ") + "…") if content else ""
            cleaned = separator.join([part for part in [content, mandatory] if part])
        return cleaned if cleaned else mandatory

    @staticmethod
    def _collapse_repeated_clauses(text: str, separator: str = "，") -> str:
        """去掉「保持期待，保持期待」这类相邻重复/互相包含的短句。"""
        if not text:
            return text
        split_pat = r"[，,]" if separator == "，" else r",\s*"
        collapsed: list[str] = []
        for clause in re.split(split_pat, text):
            clause = clause.strip()
            if not clause:
                continue
            if collapsed:
                prev = collapsed[-1]
                if clause == prev:
                    continue
                if clause.startswith(prev) or prev.endswith(clause):
                    if len(clause) > len(prev):
                        collapsed[-1] = clause
                    continue
                if prev.startswith(clause) or clause.endswith(prev):
                    if len(clause) > len(prev):
                        collapsed[-1] = clause
                    continue
            collapsed.append(clause)
        return separator.join(collapsed)


TONGYI_SYNTHESIS_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis"
TONGYI_TASK_URL = "https://dashscope.aliyuncs.com/api/v1/tasks"
TONGYI_DEFAULT_MODEL = "wanx2.1-t2i-turbo"
TONGYI_ALLOWED_MODELS = (
    "wanx2.1-t2i-turbo",
    "wanx2.1-t2i-plus",
    "wanx-v1",
)


class TongyiWanxiangProvider(BaseImageProvider):
    """通义万相（阿里 DashScope 文生图）"""

    def __init__(self, config: Dict[str, Any]):
        super().__init__(config)
        # 异步任务串行提交，避免批量配图打满 DashScope 并发额度。
        self._generation_semaphore = asyncio.Semaphore(1)
    
    def validate_config(self) -> bool:
        """验证配置"""
        return bool(self.config.get("api_key"))
    
    async def generate(
        self,
        prompt: str,
        width: int = 900,
        height: int = 500,
        **kwargs
    ) -> Optional[str]:
        """使用通义万相生成图片"""
        self.last_error = None
        try:
            api_key = (self.config.get("api_key") or "").strip()
            if not api_key:
                self.last_error = "通义万相 API Key 未配置"
                logger.error(self.last_error)
                return None
            if api_key.lower().startswith("bearer "):
                api_key = api_key[7:].strip()

            base_url = TONGYI_SYNTHESIS_URL
            model = str(self.config.get("model") or TONGYI_DEFAULT_MODEL).strip() or TONGYI_DEFAULT_MODEL
            if model not in TONGYI_ALLOWED_MODELS:
                model = TONGYI_DEFAULT_MODEL

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "X-DashScope-Async": "enable"
            }
            
            # 计算合适的尺寸（通义万相支持的尺寸）
            size = self._get_best_size(width, height)
            
            # 将英文提示词转换为中文提示词（提取文章标题）
            cn_prompt = self._convert_to_chinese_prompt(prompt)
            logger.info("通义万相提交: POST %s model=%s size=%s prompt=%s", base_url, model, size, cn_prompt[:80])
            
            payload = {
                "model": model,
                "input": {
                    "prompt": cn_prompt
                },
                "parameters": {
                    "size": size,
                    "n": 1,
                    "prompt_extend": kwargs.get("prompt_extend", True)
                }
            }
            # wanx-v1 才认旧 style 枚举；2.1 系列靠提示词，带 style 可能直接报错
            if model == "wanx-v1":
                style_map = {
                    "professional": "<photography>",
                    "creative": "<anime>",
                    "minimal": "<flat illustration>",
                    "vibrant": "<3d cartoon>",
                    "tech": "<3d cartoon>",
                    "business": "<photography>",
                    "nature": "<watercolor>",
                    "abstract": "<sketch>",
                    "realistic": "<photography>",
                    "chinese": "<chinese painting>",
                    "cartoon": "<3d cartoon>",
                }
                raw_style = str(kwargs.get("style", "<auto>") or "<auto>").strip()
                payload["parameters"]["style"] = raw_style if raw_style.startswith("<") and raw_style.endswith(">") else style_map.get(raw_style, "<auto>")
            
            # 提交、轮询和下载作为一个串行任务，避免批量请求超过模型并发额度。
            async with self._generation_semaphore:
                response = await self.http_client.post(base_url, headers=headers, json=payload)
                if response.status_code == 401:
                    self.last_error = "通义万相 API Key 无效或已过期。请填写 DashScope API Key，不要填文档 URL。"
                    logger.error(self.last_error)
                    return None
                if response.status_code == 403:
                    self.last_error = "通义万相拒绝访问（HTTP 403）。请确认 Key 已开通万相文生图权限。"
                    logger.warning(self.last_error)
                    return None
                if response.status_code == 429:
                    self.last_error = "通义万相速率限制（HTTP 429），请稍后重试。"
                    logger.warning(self.last_error)
                    return None
                response.raise_for_status()
                data = response.json()

                task_id = data.get("output", {}).get("task_id")
                if not task_id:
                    self.last_error = "通义万相未返回 task_id"
                    logger.error(self.last_error)
                    return None

                image_url = await self._poll_result(task_id, api_key)
                if not image_url:
                    self.last_error = self.last_error or "通义万相任务未返回图片"
                    return None

                return await self._download_image(image_url)
            
        except Exception as e:
            self.last_error = f"通义万相生成失败: {type(e).__name__}"
            logger.error(f"通义万相生成失败: {e!r}")
            return None
    
    def _convert_to_chinese_prompt(self, prompt: str) -> str:
        """将提示词压缩为适合通义万相的中文描述。"""
        import re

        compact = self.compact_prompt(prompt, max_length=220)
        # 已是中文主题描述时直接使用，避免二次「为文章《整段模板》创作」
        if re.search(r"[\u4e00-\u9fff]", compact):
            if "封面" in compact or "配图" in compact or "插图" in compact:
                return compact
            return f"{compact}，微信公众号配图，高质量，无文字"

        # 尝试提取单引号中的文章标题
        match = re.search(r"about ['\"]([^'\"]+)['\"]", prompt)
        if match:
            title = match.group(1)
            return f"为文章《{title}》创作一张精美的封面插图，高质量，适合微信公众号，无文字"

        return f"{compact}，professional WeChat cover illustration, high quality, no text"
    
    def _get_best_size(self, width: int, height: int) -> str:
        """获取最接近的支持尺寸"""
        # 通义万相支持的尺寸
        supported_sizes = ["1024*1024", "1280*720", "720*1280", "1280*768", "768*1280"]
        
        # 计算宽高比
        ratio = width / height
        
        # 根据比例选择最合适的尺寸
        if 0.9 <= ratio <= 1.1:
            return "1024*1024"
        elif ratio > 1:
            return "1280*720" if ratio > 1.5 else "1280*768"
        else:
            return "720*1280" if ratio < 0.67 else "768*1280"
    
    async def _poll_result(self, task_id: str, api_key: str, max_attempts: int = 30) -> Optional[str]:
        """轮询获取任务结果"""
        import asyncio
        
        url = f"{TONGYI_TASK_URL}/{task_id}"
        headers = {"Authorization": f"Bearer {api_key}"}
        
        for _ in range(max_attempts):
            try:
                response = await self.http_client.get(url, headers=headers)
                response.raise_for_status()
                data = response.json()
                
                output = data.get("output", {})
                status = output.get("task_status")
                
                if status == "SUCCEEDED":
                    results = output.get("results", [])
                    if results and results[0].get("url"):
                        return results[0]["url"]
                    self.last_error = "通义万相任务成功但未返回图片地址"
                    return None
                elif status in ["FAILED", "ERROR", "CANCELED", "UNKNOWN"]:
                    code = output.get("code") or data.get("code")
                    message = output.get("message") or data.get("message") or "任务执行失败"
                    code_suffix = f" ({code})" if code else ""
                    self.last_error = f"通义万相任务失败{code_suffix}: {message}"
                    logger.error("%s", self.last_error)
                    return None
                
                # 等待2秒再查询
                await asyncio.sleep(2)
                
            except Exception as e:
                logger.error(f"查询任务状态失败: {e!r}")
                await asyncio.sleep(2)
        
        logger.error("通义万相任务超时")
        return None
    
    async def _download_image(self, url: str) -> Optional[str]:
        """下载图片到本地"""
        try:
            response = await self.http_client.get(url)
            response.raise_for_status()
            
            temp_path = self._generate_temp_path()
            with open(temp_path, "wb") as f:
                f.write(response.content)
            
            return temp_path
            
        except Exception as e:
            logger.error(f"下载图片失败: {e!r}")
            return None


class PexelsProvider(BaseImageProvider):
    """Pexels免费图库"""
    
    def validate_config(self) -> bool:
        """验证配置"""
        return bool(self.config.get("api_key"))
    
    async def generate(
        self,
        prompt: str,
        width: int = 900,
        height: int = 500,
        **kwargs
    ) -> Optional[str]:
        """搜索Pexels图片"""
        self.last_error = None
        try:
            api_key = (self.config.get("api_key") or "").strip()
            if not api_key:
                self.last_error = "Pexels API Key 未配置"
                logger.error(self.last_error)
                return None

            base_url = "https://api.pexels.com/v1/search"
            
            headers = {
                "Authorization": api_key
            }
            
            # 提取关键词（简化提示词）
            keywords = self._extract_keywords(prompt)
            
            params = {
                "query": keywords,
                "per_page": 5,
                "orientation": self._get_orientation(width, height)
            }
            
            logger.info("Pexels 搜索: GET %s query=%s", base_url, keywords)
            response = await self.http_client.get(base_url, headers=headers, params=params)
            if response.status_code == 401:
                self.last_error = "Pexels API Key 无效（HTTP 401）。请填写控制台里的 API Key，不要填文档 URL 或 Bearer。"
                logger.warning(self.last_error)
                return None
            if response.status_code == 403:
                self.last_error = "Pexels 拒绝访问（HTTP 403）。Key 可能未开通 Search API 或额度受限。"
                logger.warning(self.last_error)
                return None
            if response.status_code == 429:
                self.last_error = "Pexels 速率限制（HTTP 429），请稍后重试。"
                logger.warning(self.last_error)
                return None
            response.raise_for_status()
            data = response.json()
            
            photos = data.get("photos", [])
            if not photos:
                self.last_error = f"Pexels 未找到相关图片: {keywords}"
                logger.warning(self.last_error)
                return None
            
            # 选择最合适的尺寸
            photo = photos[0]
            image_url = self._select_best_size(photo["src"], width, height)
            
            # 下载图片
            return await self._download_image(image_url)
            
        except Exception as e:
            self.last_error = f"Pexels搜索失败: {type(e).__name__}"
            logger.error(f"Pexels搜索失败: {e}")
            return None
    
    def _extract_keywords(self, prompt: str) -> str:
        """从提示词中提取关键词（Pexels 搜索更吃短 query）。"""
        compact = self.compact_prompt(prompt, max_length=60)
        stop_words = ["美丽的", "精美的", "高质量的", "专业的", "创建", "生成", "一张", "图片", "封面", "微信公众号配图", "无文字"]
        keywords = compact
        for word in stop_words:
            keywords = keywords.replace(word, "")
        keywords = re.sub(r"[，,。！？、]+", " ", keywords).strip()
        keywords = re.sub(r"\s+", " ", keywords)
        # 纯中文时补一个通用英文词，提升库存图命中率
        if keywords and not re.search(r"[A-Za-z]", keywords):
            keywords = f"{keywords} editorial photography"
        return keywords[:80] or "editorial photography lifestyle"
    
    def _get_orientation(self, width: int, height: int) -> str:
        """获取方向参数"""
        ratio = width / height
        if ratio > 1.2:
            return "landscape"
        elif ratio < 0.8:
            return "portrait"
        return "square"
    
    def _select_best_size(self, src: Dict, target_width: int, target_height: int) -> str:
        """选择最接近目标尺寸的图片"""
        # Pexels提供的尺寸
        sizes = ["original", "large2x", "large", "medium", "small", "portrait", "landscape", "tiny"]
        
        # 根据目标尺寸选择
        if target_width >= 1920:
            return src.get("large2x") or src.get("large") or src.get("original")
        elif target_width >= 1280:
            return src.get("large") or src.get("medium") or src.get("original")
        else:
            return src.get("medium") or src.get("small") or src.get("large")
    
    async def _download_image(self, url: str) -> Optional[str]:
        """下载图片"""
        try:
            response = await self.http_client.get(url)
            response.raise_for_status()
            
            temp_path = self._generate_temp_path()
            with open(temp_path, "wb") as f:
                f.write(response.content)
            
            return temp_path
            
        except Exception as e:
            logger.error(f"下载图片失败: {e}")
            return None


class LeonardoProvider(BaseImageProvider):
    """Leonardo.ai图片生成"""
    
    def validate_config(self) -> bool:
        """验证配置"""
        return bool(
            self.config.get("api_key") and
            self.config.get("base_url", "https://cloud.leonardo.ai/api/rest/v1")
        )
    
    async def generate(
        self,
        prompt: str,
        width: int = 900,
        height: int = 500,
        **kwargs
    ) -> Optional[str]:
        """使用Leonardo生成图片"""
        try:
            api_key = self.config.get("api_key")
            base_url = self.config.get("base_url", "https://cloud.leonardo.ai/api/rest/v1")
            
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            
            # 生成图片
            payload = {
                "prompt": prompt,
                "width": width,
                "height": height,
                "modelId": self.config.get("model_id", "6bef9f1b-29cb-40c7-b9df-32b51c1f67d3"),  # Leonardo Diffusion XL
                "num_images": 1,
                "guidance_scale": kwargs.get("guidance_scale", 7),
                "alchemy": kwargs.get("alchemy", True),
                "photoReal": kwargs.get("photoReal", False)
            }
            
            url = f"{base_url}/generations"
            response = await self.http_client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
            
            generation_id = data.get("sdGenerationJob", {}).get("generationId")
            if not generation_id:
                logger.error("Leonardo未返回generationId")
                return None
            
            # 等待生成完成
            return await self._wait_for_generation(generation_id, api_key, base_url)
            
        except Exception as e:
            logger.error(f"Leonardo生成失败: {e}")
            return None
    
    async def _wait_for_generation(self, generation_id: str, api_key: str, base_url: str, max_attempts: int = 30) -> Optional[str]:
        """等待生成完成"""
        import asyncio
        
        headers = {"Authorization": f"Bearer {api_key}"}
        url = f"{base_url}/generations/{generation_id}"
        
        for _ in range(max_attempts):
            try:
                response = await self.http_client.get(url, headers=headers)
                response.raise_for_status()
                data = response.json()
                
                generations = data.get("generations_by_pk", {})
                status = generations.get("status")
                
                if status == "COMPLETE":
                    images = generations.get("generated_images", [])
                    if images:
                        return await self._download_image(images[0]["url"])
                    return None
                elif status == "FAILED":
                    logger.error(f"Leonardo生成失败: {generations}")
                    return None
                
                await asyncio.sleep(2)
                
            except Exception as e:
                logger.error(f"查询生成状态失败: {e}")
                await asyncio.sleep(2)
        
        logger.error("Leonardo生成超时")
        return None
    
    async def _download_image(self, url: str) -> Optional[str]:
        """下载图片"""
        try:
            response = await self.http_client.get(url)
            response.raise_for_status()
            
            temp_path = self._generate_temp_path()
            with open(temp_path, "wb") as f:
                f.write(response.content)
            
            return temp_path
            
        except Exception as e:
            logger.error(f"下载图片失败: {e}")
            return None


class PollinationsProvider(BaseImageProvider):
    """Pollinations.ai免费图片生成（无需API Key）"""

    _rate_limited_until: float = 0.0
    _RATE_LIMIT_COOLDOWN_SECONDS = 90.0

    def validate_config(self) -> bool:
        """Pollinations不需要配置"""
        return True

    @classmethod
    def is_rate_limited(cls) -> bool:
        return time.monotonic() < cls._rate_limited_until

    @classmethod
    def rate_limit_remaining(cls) -> float:
        return max(0.0, cls._rate_limited_until - time.monotonic())

    @classmethod
    def mark_rate_limited(cls, seconds: Optional[float] = None) -> None:
        cooldown = cls._RATE_LIMIT_COOLDOWN_SECONDS if seconds is None else max(float(seconds), 15.0)
        cls._rate_limited_until = time.monotonic() + cooldown

    @classmethod
    def clear_rate_limit(cls) -> None:
        cls._rate_limited_until = 0.0

    @staticmethod
    def _retry_after_seconds(response: Optional[httpx.Response]) -> Optional[float]:
        if response is None:
            return None
        raw = response.headers.get("Retry-After")
        if not raw:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    async def generate(
        self,
        prompt: str,
        width: int = 900,
        height: int = 500,
        **kwargs
    ) -> Optional[str]:
        """使用Pollinations生成图片（带重试机制）"""
        self.last_error = None
        if self.is_rate_limited():
            remaining = self.rate_limit_remaining()
            self.last_error = f"Pollinations 速率限制冷却中（约 {remaining:.0f}s）"
            logger.info(self.last_error)
            return None

        max_retries = kwargs.get("max_retries", 3)

        for attempt in range(max_retries):
            url = ""
            try:
                # 路径式 API 对超长/多行 prompt 极易 404，必须压缩。
                # positive_only：扩散模型不理解否定词，只送纯正向画面描述。
                compact = self.compact_prompt(prompt, max_length=220, positive_only=True)
                encoded_prompt = urllib.parse.quote(compact, safe="")

                # 构建URL
                seed = kwargs.get("seed", uuid.uuid4().int % 10000)
                model = kwargs.get("model", "flux")  # flux, turbo, sdxl
                safe_width = max(256, min(int(width or 900), 1280))
                safe_height = max(256, min(int(height or 500), 1280))
                # enhance=true：Pollinations 服务端用 LLM 自动扩写提示词，显著提升出图质量
                enhance = "true" if kwargs.get("enhance", True) else "false"

                url = (
                    f"https://image.pollinations.ai/prompt/{encoded_prompt}"
                    f"?width={safe_width}&height={safe_height}&seed={seed}"
                    f"&nologo=true&model={model}&enhance={enhance}"
                )

                if attempt == 0:
                    logger.info(f"Pollinations生成URL: {url[:120]}... (prompt_len={len(compact)}, url_len={len(url)})")
                else:
                    logger.info(f"Pollinations重试第 {attempt + 1}/{max_retries} 次")

                # 下载图片，使用更长的超时时间
                response = await self.http_client.get(url, timeout=90.0)

                if response.status_code == 404:
                    self.last_error = "Pollinations 返回 404（提示词过长或端点不可用）"
                    logger.warning("%s url_len=%s", self.last_error, len(url))
                    # 404 通常不是暂时性错误，不重试
                    return None

                response.raise_for_status()

                content_type = (response.headers.get("content-type") or "").lower()
                if "image" not in content_type and not response.content.startswith(b"\xff\xd8") and not response.content.startswith(b"\x89PNG"):
                    self.last_error = f"Pollinations 未返回图片内容 (content-type={content_type or 'unknown'})"
                    logger.warning(self.last_error)
                    if attempt < max_retries - 1:
                        await asyncio.sleep(2 ** attempt)  # 指数退避
                        continue
                    return None

                temp_path = self._generate_temp_path()
                with open(temp_path, "wb") as f:
                    f.write(response.content)

                logger.info(f"Pollinations图片已保存: {temp_path}")
                return temp_path

            except httpx.ReadTimeout as e:
                self.last_error = f"Pollinations 读取超时 (90秒)"
                logger.warning(f"Pollinations 读取超时 (尝试 {attempt + 1}/{max_retries}): {e!r}")
                if attempt < max_retries - 1:
                    # 超时可能是暂时性问题，等待后重试
                    await asyncio.sleep(2 ** attempt)
                    continue
                return None

            except httpx.HTTPStatusError as e:
                status_code = e.response.status_code
                self.last_error = f"Pollinations HTTP错误: {status_code}"
                logger.warning(f"Pollinations HTTP错误 (尝试 {attempt + 1}/{max_retries}): {e!r}")

                # 429：同请求不再重试，进入冷却，让 manager 立刻走 Pexels
                if status_code == 429:
                    retry_after = self._retry_after_seconds(e.response)
                    self.mark_rate_limited(retry_after)
                    remaining = self.rate_limit_remaining()
                    self.last_error = f"Pollinations HTTP错误: 429（已跳过重试，冷却 {remaining:.0f}s）"
                    logger.warning("Pollinations 触发速率限制，停止重试并改走次级图源")
                    return None

                # 5xx 服务器错误：标准重试
                if attempt < max_retries - 1 and status_code >= 500:
                    await asyncio.sleep(2 ** attempt)
                    continue

                return None

            except Exception as e:
                self.last_error = f"Pollinations生成失败: {type(e).__name__}"
                logger.warning(f"Pollinations生成失败 (尝试 {attempt + 1}/{max_retries}): {e!r}")
                if url:
                    logger.debug(f"Pollinations请求URL: {url[:150]}...")
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                    continue
                return None

        # 所有重试都失败
        logger.error(f"Pollinations生成失败，已重试 {max_retries} 次")
        return None


class StableDiffusionProvider(BaseImageProvider):
    """Stable Diffusion本地或远程部署"""
    
    def validate_config(self) -> bool:
        """验证配置"""
        return bool(self.config.get("base_url"))
    
    async def generate(
        self,
        prompt: str,
        width: int = 900,
        height: int = 500,
        **kwargs
    ) -> Optional[str]:
        """使用Stable Diffusion生成图片"""
        try:
            base_url = self.config.get("base_url")  # 例如: http://localhost:7860
            
            payload = {
                "prompt": prompt,
                "negative_prompt": kwargs.get("negative_prompt", "blur, low quality, distorted"),
                "width": width,
                "height": height,
                "steps": kwargs.get("steps", 30),
                "cfg_scale": kwargs.get("cfg_scale", 7.0),
                "sampler_index": kwargs.get("sampler", "DPM++ 2M Karras"),
                "batch_size": 1,
                "n_iter": 1
            }
            
            url = f"{base_url}/sdapi/v1/txt2img"
            response = await self.http_client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
            
            images = data.get("images", [])
            if not images:
                logger.error("Stable Diffusion未返回图片")
                return None
            
            # 保存base64图片
            import base64
            temp_path = self._generate_temp_path()
            with open(temp_path, "wb") as f:
                f.write(base64.b64decode(images[0]))
            
            return temp_path
            
        except Exception as e:
            logger.error(f"Stable Diffusion生成失败: {e}")
            return None


# 提供商工厂
PROVIDER_MAP = {
    "tongyi_wanxiang": TongyiWanxiangProvider,
    "pexels": PexelsProvider,
    "leonardo": LeonardoProvider,
    "pollinations": PollinationsProvider,
    "stable_diffusion": StableDiffusionProvider,
}


def create_provider(provider_type: str, config: Dict[str, Any]) -> Optional[BaseImageProvider]:
    """创建提供商实例"""
    provider_class = PROVIDER_MAP.get(provider_type)
    if not provider_class:
        logger.error(f"未知的图片提供商类型: {provider_type}")
        return None
    
    return provider_class(config)


def get_available_providers() -> List[Dict[str, Any]]:
    """获取所有可用的提供商列表"""
    return [
        {
            "type": "pollinations",
            "name": "Pollinations.ai",
            "description": "默认主图源：免费 AI 配图，无需 API Key",
            "requires_config": False,
            "recommended": True
        },
        {
            "type": "pexels",
            "name": "Pexels",
            "description": "次级图源：免费高质量图库，需 API Key",
            "requires_config": True,
            "config_fields": ["api_key"],
            "recommended": True
        },
        {
            "type": "tongyi_wanxiang",
            "name": "通义万相（阿里）",
            "description": "第三图源：DashScope 文生图，配 API Key 后启用",
            "requires_config": True,
            "config_fields": ["api_key"],
            "recommended": True,
            "endpoint": TONGYI_SYNTHESIS_URL,
            "default_model": TONGYI_DEFAULT_MODEL,
            "models": list(TONGYI_ALLOWED_MODELS),
        },
        {
            "type": "leonardo",
            "name": "Leonardo.ai",
            "description": "每日150 tokens免费额度",
            "requires_config": True,
            "config_fields": ["api_key"],
            "recommended": False
        },
        {
            "type": "stable_diffusion",
            "name": "Stable Diffusion",
            "description": "本地或远程部署的开源模型",
            "requires_config": True,
            "config_fields": ["base_url"],
            "recommended": False
        }
    ]
