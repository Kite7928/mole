"""
OpenAI 兼容提供商实现
支持 OpenAI、DeepSeek、Moonshot、Qwen 等
"""

from typing import List, Dict, Any, AsyncGenerator
from ...core.logger import logger
from ..ai_protocol import (
    is_auth_error,
    is_official_openai_endpoint,
    normalize_openai_compatible_base_url,
    post_openai_chat_completion,
    sanitize_api_key,
    sanitize_model_id,
    should_use_responses_api,
    uses_max_completion_tokens,
)
from . import AIProvider, AIResponse, TokenUsage
from .base import BaseAIProvider


class OpenAICompatibleProvider(BaseAIProvider):
    """OpenAI 兼容API提供商"""

    def __init__(
        self,
        provider_type: AIProvider,
        api_key: str | None,
        base_url: str,
        default_model: str = "gpt-3.5-turbo",
        api_protocol: str = "auto",
    ):
        super().__init__(
            provider_type,
            sanitize_api_key(api_key),
            normalize_openai_compatible_base_url(base_url) or base_url,
        )
        self.default_model = sanitize_model_id(default_model) or default_model
        self.api_protocol = api_protocol if api_protocol in {"auto", "chat_completions", "responses"} else "auto"
        self._http_client = None
        self._client = None
        self._client_initialized = False

    def _ensure_client(self) -> None:
        """首次调用时才创建 SDK/HTTP 客户端，避免拖慢应用导入与启动。"""
        if self._client_initialized:
            return
        self._client_initialized = True
        self._init_client()

    def _init_client(self):
        """初始化客户端"""
        if self.api_key:
            try:
                import httpx
                from openai import AsyncOpenAI

                # 设置更长的超时时间（连接30秒，读取10分钟），确保长内容生成不会中断
                timeout = httpx.Timeout(600.0, connect=30.0, read=600.0, write=60.0)
                http_client = httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False)
                self._http_client = http_client
                self._client = AsyncOpenAI(
                    api_key=self.api_key,
                    base_url=self.base_url,
                    organization=None,
                    project=None,
                    http_client=http_client,
                    max_retries=2
                )
                logger.info(f"{self.provider_type.value} 提供商初始化成功（超时: 600秒）")
            except Exception as e:
                logger.error(f"{self.provider_type.value} 提供商初始化失败: {e}")
                self._client = None

    @property
    def is_available(self) -> bool:
        """检查提供商是否可用（客户端延迟到首次调用时创建）"""
        return bool(self.api_key)

    async def generate(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 4000
    ) -> AIResponse:
        """生成AI响应"""
        self._ensure_client()
        model = sanitize_model_id(model) or model
        prefers_responses = should_use_responses_api(self.api_protocol, self.base_url, model)
        use_completion_tokens = uses_max_completion_tokens(self.base_url, model)
        if self.api_protocol != "responses" and not is_official_openai_endpoint(self.base_url):
            if self._http_client is None:
                raise RuntimeError(f"{self.provider_type.value} 客户端未初始化")
            content = await post_openai_chat_completion(
                self._http_client,
                api_key=self.api_key or "",
                base_url=self.base_url,
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return AIResponse(
                content=content,
                provider=self.provider_type,
                model=model,
                token_usage=TokenUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
            )
        if not self._client:
            raise RuntimeError(f"{self.provider_type.value} 客户端未初始化")
        if prefers_responses and self.api_protocol == "responses":
            response = await self._client.responses.create(
                model=model,
                input=messages,
                max_output_tokens=max_tokens,
            )
            usage = response.usage
            return AIResponse(
                content=response.output_text or "",
                provider=self.provider_type,
                model=model,
                token_usage=TokenUsage(
                    prompt_tokens=usage.input_tokens if usage else 0,
                    completion_tokens=usage.output_tokens if usage else 0,
                    total_tokens=usage.total_tokens if usage else 0,
                ),
            )

        completion_options = (
            {"max_completion_tokens": max_tokens}
            if use_completion_tokens
            else {"max_tokens": max_tokens}
        )
        try:
            response = await self._client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                **completion_options,
            )
        except Exception as chat_error:
            if self.api_protocol != "auto" or not prefers_responses or is_auth_error(chat_error):
                raise
            response = await self._client.responses.create(
                model=model,
                input=messages,
                max_output_tokens=max_tokens,
            )
            usage = response.usage
            return AIResponse(
                content=response.output_text or "",
                provider=self.provider_type,
                model=model,
                token_usage=TokenUsage(
                    prompt_tokens=usage.input_tokens if usage else 0,
                    completion_tokens=usage.output_tokens if usage else 0,
                    total_tokens=usage.total_tokens if usage else 0,
                ),
            )

        content = response.choices[0].message.content or ""
        token_usage = TokenUsage(
            prompt_tokens=response.usage.prompt_tokens if response.usage else 0,
            completion_tokens=response.usage.completion_tokens if response.usage else 0,
            total_tokens=response.usage.total_tokens if response.usage else 0,
        )

        return AIResponse(
            content=content,
            provider=self.provider_type,
            model=model,
            token_usage=token_usage,
            finish_reason=response.choices[0].finish_reason or "stop",
        )

    async def generate_stream(
        self,
        messages: List[Dict[str, str]],
        model: str,
        temperature: float = 0.7,
        max_tokens: int = 4000
    ) -> AsyncGenerator[str, None]:
        """流式生成AI响应"""
        self._ensure_client()
        if not self._client:
            raise RuntimeError(f"{self.provider_type.value} 客户端未初始化")

        model = sanitize_model_id(model) or model
        stream = await self._client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True
        )

        # 跨块缓冲：推理模型的思考走独立的 reasoning_content delta，本就不会取到；
        # 但部分兼容网关会把 <think>...</think> 内联进 content，需在块间累积后剥离，
        # 避免思维链逐块泄漏到正文流里。
        in_think = False
        pending = ""
        async for chunk in stream:
            if not getattr(chunk, "choices", None):
                continue
            delta = chunk.choices[0].delta
            piece = getattr(delta, "content", None)
            if not piece:
                continue
            pending += piece
            # 反复吞掉完整或进行中的 <think> 段，只把段外文本吐给前端
            while pending:
                if in_think:
                    close_idx = pending.lower().find("</think>")
                    if close_idx == -1:
                        # 思考尚未结束，丢弃思考正文，但保留尾部可能是半个闭合
                        # 标签的片段（如 "</thi"），等待后续块拼出 "</think>"
                        keep = len("</think>") - 1
                        pending = pending[-keep:] if len(pending) > keep else pending
                        # 若保留的尾部不含 "<"，说明不可能是半个闭合标签，丢弃
                        if "<" not in pending:
                            pending = ""
                        break
                    pending = pending[close_idx + len("</think>"):]
                    in_think = False
                    continue
                open_idx = pending.lower().find("<think")
                if open_idx == -1:
                    # 无起始标签：保留尾部可能是半个标签的片段，其余安全吐出
                    safe_len = len(pending) - len("<think")
                    if safe_len > 0:
                        emit = pending[:safe_len]
                        pending = pending[safe_len:]
                        if emit:
                            yield emit
                    break
                if open_idx > 0:
                    yield pending[:open_idx]
                pending = pending[open_idx:]
                in_think = True
        # 收尾：非思考态的残留片段补吐（正常结束时不会残留未闭合思考）
        if pending and not in_think:
            yield pending

    def get_default_model(self) -> str:
        """获取默认模型"""
        return self.default_model
