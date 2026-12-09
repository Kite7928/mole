"""
AI服务API路由 - 简化版
支持生成标题、生成正文、一键全自动生成
"""

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, ConfigDict, Field, field_validator
import httpx
import json
import re
from ..services.news_fetcher import news_fetcher_service
from ..services.wechat_service import wechat_service
from ..services.content_quality_service import content_quality_service
from ..services.image_generation_service import image_generation_service
from ..services.topic_article import (
    ENDING_DIRECTIVE,
    build_content_refine_messages,
    should_refine_for_quality,
)
from ..models.news import NewsSource
from ..models.config import AppConfig
from ..core.database import get_db
from ..core.config import settings, get_ai_provider_api_key
from ..core.logger import logger
from ..models.ai_provider_config import AIProviderConfig, DEFAULT_AI_PROVIDERS
from ..services.ai_protocol import (
    describe_api_key,
    is_auth_error,
    is_official_openai_endpoint,
    is_placeholder_api_key,
    normalize_openai_compatible_base_url,
    post_openai_chat_completion,
    sanitize_api_key,
    sanitize_model_id,
    should_use_responses_api,
    uses_max_completion_tokens,
)
from ..services.runtime_credentials import runtime_credential_service

router = APIRouter()


class _DefaultAIWriterService:
    """兼容旧测试注入的轻量 AI 写作服务"""

    async def generate_titles(self, topic: str, count: int = 5, model: Optional[str] = None):
        return [
            {"title": f"{topic}：你应该知道的3件事", "click_rate": 80.0},
            {"title": f"{topic}趋势观察：机会与挑战", "click_rate": 78.0},
        ][: max(1, min(count, 10))]

    async def generate_content(
        self,
        topic: str,
        title: str,
        style: str = "professional",
        length: str = "medium",
        model: Optional[str] = None,
    ):
        content = (
            f"# {title}\n\n"
            f"本文围绕“{topic}”进行分析，风格：{style}，篇幅：{length}。\n\n"
            "## 核心观点\n- 观点一\n- 观点二\n\n"
            "## 行动建议\n建议先小范围验证，再逐步放大。"
        )
        return {
            "content": content,
            "summary": f"围绕{topic}的内容草稿",
            "quality_score": 75.0,
        }


ai_writer_service = _DefaultAIWriterService()
image_service = image_generation_service


async def get_config_from_db(db: AsyncSession) -> Optional[AppConfig]:
    """
    从数据库获取配置，如果数据库配置不完整则自动填充默认值
    """
    query = select(AppConfig).order_by(AppConfig.id.desc())
    result = await db.execute(query)
    config = result.scalar_one_or_none()

    if not config:
        return None

    if not config.api_key:
        logger.warning("数据库中未配置 API Key")
        return None

    # 补充默认配置值
    provider = config.ai_provider or "deepseek"

    # 根据提供商设置默认值
    if provider == "deepseek":
        if not config.base_url:
            config.base_url = "https://api.deepseek.com/v1"
        if not config.model:
            config.model = "deepseek-chat"
    elif provider == "openai":
        if not config.base_url:
            config.base_url = settings.OPENAI_BASE_URL
        if not config.model:
            config.model = settings.OPENAI_MODEL
    elif provider == "gemini":
        if not config.base_url:
            config.base_url = "https://generativelanguage.googleapis.com/v1beta"
        if not config.model:
            config.model = "gemini-pro"
    elif provider == "zhipu":
        if not config.base_url:
            config.base_url = "https://open.bigmodel.cn/api/paas/v4"
        if not config.model:
            config.model = "glm-4-flash"
    else:
        # 未知提供商，使用通用默认值
        if not config.base_url:
            config.base_url = "https://api.deepseek.com/v1"
        if not config.model:
            config.model = "deepseek-chat"

    logger.info(f"使用数据库配置: 提供商={provider}, 模型={config.model}")
    return config


async def resolve_ai_runtime_config(
    db: AsyncSession,
    requested_model: Optional[str] = None,
    requested_base_url: Optional[str] = None,
    requested_api_key: Optional[str] = None,
    requested_provider: Optional[str] = None,
) -> tuple[str, str, str]:
    custom_base_url = (requested_base_url or "").strip().rstrip("/")
    custom_api_key = (requested_api_key or "").strip()

    if custom_base_url or custom_api_key:
        if not custom_base_url or not custom_api_key:
            raise HTTPException(status_code=422, detail="自定义 AI 服务时请同时填写 Base URL 和 API Key")
        if not custom_base_url.startswith(("http://", "https://")):
            raise HTTPException(status_code=422, detail="Base URL 必须以 http:// 或 https:// 开头")
        return (
            sanitize_api_key(custom_api_key),
            normalize_openai_compatible_base_url(custom_base_url),
            sanitize_model_id(requested_model or "deepseek-chat") or "deepseek-chat",
        )

    provider_id = (requested_provider or "").strip().lower()
    if provider_id:
        api_key, base_url, provider_model = await resolve_provider_runtime_config(db, provider_id)
        model = sanitize_model_id(requested_model or provider_model or "deepseek-chat") or "deepseek-chat"
        return sanitize_api_key(api_key), base_url, model

    config = await get_config_from_db(db)
    if not config:
        raise HTTPException(status_code=400, detail="请先在系统设置中配置AI参数")
    provider_id = (config.ai_provider or "").strip().lower()
    api_key = await runtime_credential_service.resolve_ai_provider_api_key(db, provider_id)
    if not api_key:
        api_key = sanitize_api_key(config.api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="请先在系统设置中配置AI API Key")

    base_url = normalize_openai_compatible_base_url(config.base_url or "https://api.deepseek.com/v1")
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="系统配置的 Base URL 无效")

    model = sanitize_model_id(requested_model or config.model or "deepseek-chat") or "deepseek-chat"
    return api_key, base_url, model


async def resolve_provider_runtime_config(
    db: AsyncSession,
    provider: str,
) -> tuple[str, str, str]:
    """按提供商解析运行配置：base_url/model 取数据库覆盖或默认值，密钥取环境变量。

    用于多提供商横向对比标题生成。密钥缺失时抛 422，由调用方决定跳过该提供商。
    """
    provider_id = (provider or "").strip().lower()
    defaults = DEFAULT_AI_PROVIDERS.get(provider_id)
    if defaults is None:
        raise HTTPException(status_code=422, detail=f"不支持的 AI 提供商：{provider}")

    api_key = await runtime_credential_service.resolve_ai_provider_api_key(db, provider_id)
    if not api_key:
        raise HTTPException(
            status_code=422,
            detail=f"提供商 {provider_id} 没有可用的完整 API Key。请到设置页粘贴密钥并点「测试 AI 连接」加密保存，不要只用环境变量占位值。",
        )

    result = await db.execute(
        select(AIProviderConfig).where(AIProviderConfig.provider == provider_id)
    )
    db_config = result.scalar_one_or_none()
    base_url = normalize_openai_compatible_base_url(
        (db_config.base_url if db_config else None) or defaults["base_url"]
    )
    model = sanitize_model_id((db_config.model if db_config else None) or defaults["model"]) or defaults["model"]
    return api_key, base_url, model


def _build_title_prompt(topic: str, count: int) -> str:
    """构建标题生成提示词（自媒体爆款公式）。"""
    return f"""你是一位资深的自媒体标题创作专家，擅长创作微信公众号爆款标题。

请为主题「{topic}」生成 {count} 个高点击率的标题。

## 爆款标题创作技巧（请灵活运用）：
1. **清单法**：仅在正文确实提供对应条目时使用「3个方法」「5个步骤」
2. **问题法**：指出读者正在面对的具体问题，不制造虚假焦虑
3. **对比法**：用可在正文中兑现的前后差异表达核心判断
4. **结果法**：明确读者读完能得到的认知、方法或决策帮助
5. **反常识法**：只使用正文能够充分论证的反常识观点

## 标题要求：
- 长度控制在18-28字之间（最适合微信生态）
- 标题承诺必须能被正文逐项兑现
- 未提供来源时，禁止使用百分比、具体人群规模、研究结论、媒体或专家背书
- 禁止「人民日报推荐」「专家揭秘」「90%的人不知道」等无法核验的权威或数字话术
- 适合手机端展示，前18字说明主题和读者价值

请以JSON格式返回，格式如下：
[
  {{"title": "标题1", "click_rate": 85}},
  {{"title": "标题2", "click_rate": 80}}
]
click_rate为预测点击率（0-100），根据标题的吸引力和转化潜力评分"""


def _parse_titles_json(content: str) -> list[dict[str, Any]]:
    """从模型返回文本中提取标题 JSON 数组。"""
    import re

    text = (content or "").strip()
    if not text:
        raise ValueError("模型返回空内容，无法解析标题 JSON")

    json_match = re.search(r'\[.*\]', text, re.DOTALL)
    if json_match:
        text = json_match.group(0)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"模型返回内容不是有效 JSON：{text[:180]}") from error
    if not isinstance(parsed, list):
        raise ValueError("模型返回的 JSON 不是标题数组")
    return parsed


def _looks_like_gemini_endpoint(base_url: str, model: str) -> bool:
    value = f"{base_url} {model}".lower()
    return (
        "gemini" in value
        or "generativelanguage.googleapis.com" in value
        or model.strip().startswith("models/")
    )


def _gemini_model_path(model: str) -> str:
    normalized = model.strip().lstrip("/")
    return normalized if normalized.startswith("models/") else f"models/{normalized}"


def _prefers_responses_api(model: str, base_url: str = "", protocol: str = "auto") -> bool:
    return should_use_responses_api(protocol, base_url, model)


def _messages_to_gemini_contents(messages: list[dict[str, str]]) -> list[dict[str, Any]]:
    contents: list[dict[str, Any]] = []
    for message in messages:
        role = (message.get("role") or "user").strip().lower()
        text = message.get("content") or ""
        if role == "system":
            contents.append({"role": "user", "parts": [{"text": f"[系统指令]\n{text}"}]})
        elif role == "assistant":
            contents.append({"role": "model", "parts": [{"text": text}]})
        else:
            contents.append({"role": "user", "parts": [{"text": text}]})
    return contents


def _is_empty_json_response_error(error: Exception) -> bool:
    if isinstance(error, json.JSONDecodeError):
        return True
    message = str(error or "")
    return "Expecting value" in message or "JSONDecodeError" in type(error).__name__


# 匹配推理模型内联在正文里的思维链块，如 <think>...</think>
_THINK_BLOCK_PATTERN = re.compile(r"<think\b[^>]*>.*?</think>", re.IGNORECASE | re.DOTALL)


def _strip_reasoning_markup(text: str) -> str:
    """剥离内联在正文中的思维链标记。

    部分兼容网关会把模型的思考过程以 <think>...</think> 内联进 content，
    这类内容属于推理痕迹而非成品正文，必须移除，避免污染文章。
    """
    if not text:
        return text
    cleaned = _THINK_BLOCK_PATTERN.sub("", text)
    # 处理只有起始标签、缺失闭合标签的截断情况：丢弃残留的 <think> 之后内容
    lower = cleaned.lower()
    open_idx = lower.rfind("<think")
    if open_idx != -1 and "</think>" not in lower[open_idx:]:
        cleaned = cleaned[:open_idx]
    return cleaned.strip()


def _extract_chat_message_text(message: Any) -> str:
    """从 OpenAI 兼容 message 中提取成品正文文本。

    只从真正的输出字段（content / output_text / text）取值，并剥离内联思维链。
    绝不回退到 reasoning_content / reasoning：那是推理模型的思考过程，不是成品正文，
    一旦当作正文返回会污染文章（表现为整篇"审题式"第一人称叙述）。
    reasoning 字段仅由 _describe_chat_choice 用于诊断日志。
    """
    if message is None:
        return ""

    def _from_value(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, list):
            parts: list[str] = []
            for item in value:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    text = item.get("text") or item.get("content") or item.get("value")
                    if text:
                        parts.append(str(text))
                else:
                    text = getattr(item, "text", None) or getattr(item, "content", None)
                    if text:
                        parts.append(str(text))
            return "".join(parts).strip()
        if isinstance(value, dict):
            text = value.get("text") or value.get("content") or value.get("value")
            return str(text).strip() if text is not None else ""
        return str(value).strip()

    # 仅从真正的正文输出字段取值，reasoning 字段不参与
    for attr in ("content", "output_text", "text"):
        text = _strip_reasoning_markup(_from_value(getattr(message, attr, None)))
        if text:
            return text

    extra = getattr(message, "model_extra", None)
    if isinstance(extra, dict):
        for key in ("output_text", "text", "content"):
            text = _strip_reasoning_markup(_from_value(extra.get(key)))
            if text:
                return text

    try:
        if hasattr(message, "model_dump"):
            payload = message.model_dump()
        elif hasattr(message, "dict"):
            payload = message.dict()
        elif isinstance(message, dict):
            payload = message
        else:
            payload = {}
        if isinstance(payload, dict):
            for key in ("content", "output_text", "text"):
                text = _strip_reasoning_markup(_from_value(payload.get(key)))
                if text:
                    return text
    except Exception:
        pass

    refusal = _from_value(getattr(message, "refusal", None))
    if refusal:
        return refusal
    return ""


def _describe_chat_choice(choice: Any) -> str:
    finish_reason = getattr(choice, "finish_reason", None) or "unknown"
    message = getattr(choice, "message", None)
    keys: list[str] = []
    if message is not None:
        for attr in ("content", "reasoning_content", "reasoning", "refusal", "tool_calls"):
            value = getattr(message, attr, None)
            if value not in (None, "", [], {}):
                keys.append(attr)
        extra = getattr(message, "model_extra", None)
        if isinstance(extra, dict) and extra:
            keys.extend(sorted(str(key) for key in extra.keys()))
    key_text = ",".join(dict.fromkeys(keys)) if keys else "none"
    return f"finish_reason={finish_reason}, message_fields={key_text}"


async def _gemini_generate_text(
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    timeout: float,
) -> str:
    async with httpx.AsyncClient(
        verify=True,
        timeout=httpx.Timeout(timeout, connect=10.0, read=timeout, write=60.0),
        follow_redirects=True,
        trust_env=False,
    ) as http_client:
        response = await http_client.post(
            f"{base_url.rstrip('/')}/{_gemini_model_path(model)}:generateContent",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "x-goog-api-key": api_key,
            },
            json={
                "contents": _messages_to_gemini_contents(messages),
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_tokens,
                },
            },
        )
        raw = (response.text or "").strip()
        if not raw:
            raise RuntimeError(
                f"Gemini 返回空响应（HTTP {response.status_code}）。请检查 Base URL、模型 ID 与 API Key。"
            )
        if response.status_code >= 400:
            raise RuntimeError(
                f"Gemini 调用失败（HTTP {response.status_code}）：{raw[:240]}"
            )
        try:
            data = response.json()
        except json.JSONDecodeError as error:
            raise RuntimeError(
                f"Gemini 返回非 JSON（HTTP {response.status_code}）：{raw[:240]}"
            ) from error

    candidates = data.get("candidates") if isinstance(data, dict) else None
    if not candidates:
        raise RuntimeError("Gemini 未返回 candidates，请检查模型权限与内容安全策略")
    parts = (((candidates[0] or {}).get("content") or {}).get("parts") or [])
    texts = [str(part.get("text") or "") for part in parts if isinstance(part, dict)]
    content = "".join(texts).strip()
    if not content:
        raise RuntimeError("Gemini 返回空文本")
    return content


async def _chat_completion_text(
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.7,
    max_tokens: int = 1000,
    timeout: float = 120.0,
    api_protocol: str = "auto",
) -> str:
    """统一文本补全：支持 chat.completions / responses / gemini 原生，避免空响应 JSONDecodeError。"""
    protocol = api_protocol if api_protocol in {"auto", "chat_completions", "responses", "gemini"} else "auto"
    api_key = sanitize_api_key(api_key)
    model = sanitize_model_id(model) or model
    looks_gemini = _looks_like_gemini_endpoint(base_url, model)
    prefers_responses = _prefers_responses_api(model, base_url, protocol)
    use_completion_tokens = uses_max_completion_tokens(base_url, model) or "step-3" in (model or "").lower()

    if protocol == "gemini" or (protocol == "auto" and looks_gemini):
        try:
            return await _gemini_generate_text(
                api_key=api_key,
                base_url=base_url,
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
            )
        except Exception as gemini_error:
            if protocol == "gemini":
                raise
            logger.info(
                "Gemini 原生调用失败，回退 OpenAI 兼容协议: %s",
                type(gemini_error).__name__,
            )

    base_url = normalize_openai_compatible_base_url(base_url) or base_url
    async with httpx.AsyncClient(
        verify=True,
        timeout=httpx.Timeout(timeout, connect=10.0, read=timeout, write=60.0),
        follow_redirects=False,
        limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        trust_env=False,
    ) as http_client:
        if (
            protocol != "responses"
            and not is_official_openai_endpoint(base_url)
            and not looks_gemini
        ):
            token_budget = max(int(max_tokens or 0), 256)
            return await post_openai_chat_completion(
                http_client,
                api_key=api_key,
                base_url=base_url,
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=token_budget,
            )

        from openai import AsyncOpenAI

        async with AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            organization=None,
            project=None,
            http_client=http_client,
        ) as client:
            if protocol == "responses":
                response = await client.responses.create(
                    model=model,
                    input=messages,
                    max_output_tokens=max_tokens,
                )
                content = (getattr(response, "output_text", None) or "").strip()
                if not content:
                    raise RuntimeError("Responses API 返回空文本")
                return content

            token_budget = max(int(max_tokens or 0), 256)
            # 推理型模型（如 step-3.x / o 系列）会先吃思考 token，正文预算要留足
            if use_completion_tokens:
                token_budget = max(token_budget, 2500)

            last_chat_error: Exception | None = None
            for attempt in range(2):
                attempt_budget = token_budget if attempt == 0 else min(token_budget * 2, 8000)
                completion_options = (
                    {"max_completion_tokens": attempt_budget}
                    if use_completion_tokens
                    else {"max_tokens": attempt_budget}
                )
                try:
                    response = await client.chat.completions.create(
                        model=model,
                        messages=messages,
                        temperature=temperature,
                        **completion_options,
                    )
                except Exception as chat_error:
                    last_chat_error = chat_error
                    # 部分兼容网关不认 max_completion_tokens，降级 max_tokens 再试一次
                    if "max_completion_tokens" in completion_options and attempt == 0:
                        try:
                            response = await client.chat.completions.create(
                                model=model,
                                messages=messages,
                                temperature=temperature,
                                max_tokens=attempt_budget,
                            )
                        except Exception as fallback_error:
                            last_chat_error = fallback_error
                            break
                    else:
                        break

                if not getattr(response, "choices", None):
                    last_chat_error = RuntimeError("Chat Completions 未返回 choices")
                    continue

                choice = response.choices[0]
                content = _extract_chat_message_text(getattr(choice, "message", None))
                if content:
                    return content

                detail = _describe_chat_choice(choice)
                logger.warning(
                    "Chat Completions 空文本 attempt=%s model=%s budget=%s %s",
                    attempt + 1,
                    model,
                    attempt_budget,
                    detail,
                )
                finish_reason = (getattr(choice, "finish_reason", None) or "").lower()
                # 预算耗尽时放大 token 再试；其它情况不再盲重试
                if finish_reason in {"length", "max_tokens", "max_completion_tokens"} and attempt == 0:
                    continue
                last_chat_error = RuntimeError(
                    f"Chat Completions 返回空文本（{detail}）。"
                    f"模型={model}，base_url={base_url}。"
                    "若为 step-3 / 推理模型，请增大输出额度或换 step-2-mini 等非推理模型。"
                )
                break
            else:
                last_chat_error = RuntimeError("Chat Completions 返回空文本")

            chat_error = last_chat_error or RuntimeError("Chat Completions 调用失败")
            if protocol == "auto" and prefers_responses and not is_auth_error(chat_error):
                logger.info(
                    "Chat Completions 失败，尝试 Responses API: %s",
                    type(chat_error).__name__,
                )
                try:
                    response = await client.responses.create(
                        model=model,
                        input=messages,
                        max_output_tokens=max(token_budget, 2500),
                    )
                    content = (getattr(response, "output_text", None) or "").strip()
                    if content:
                        return content
                except Exception as responses_error:
                    logger.info("Responses API 回退失败: %s", type(responses_error).__name__)
                raise RuntimeError("Responses API 返回空文本") from chat_error

            if protocol == "auto" and looks_gemini:
                logger.info(
                    "OpenAI 兼容调用失败，回退 Gemini 原生: %s",
                    type(chat_error).__name__,
                )
                return await _gemini_generate_text(
                    api_key=api_key,
                    base_url=base_url,
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                )

            if _is_empty_json_response_error(chat_error):
                raise RuntimeError(
                    "上游 AI 返回空响应或非 JSON。"
                    "常见原因：1) 选用了 Gemini 却走了 OpenAI 协议；"
                    "2) Base URL/模型不匹配；3) 代理/网关返回空 body。"
                    f"当前 base_url={base_url}, model={model}"
                ) from chat_error
            raise chat_error


async def _generate_titles_once(
    topic: str,
    count: int,
    api_key: str,
    base_url: str,
    model: str,
) -> list[dict[str, Any]]:
    """向单个模型请求一批标题，返回解析后的原始字典列表。"""
    content = await _chat_completion_text(
        api_key=api_key,
        base_url=base_url,
        model=model,
        messages=[
            {"role": "system", "content": "你是一个专业的公众号标题创作专家。只返回 JSON 数组，不要附加说明。"},
            {"role": "user", "content": _build_title_prompt(topic, count)},
        ],
        temperature=0.7,
        # step-3 等推理模型需要更大输出预算，避免思考占满后 content 为空
        max_tokens=2500,
        timeout=120.0,
    )
    return _parse_titles_json(content)


class GenerateTitlesRequest(BaseModel):
    """生成标题请求"""
    topic: str = Field(..., description="文章主题")
    count: int = Field(default=5, ge=1, le=10, description="每个模型生成的标题数量")
    model: Optional[str] = Field(None, description="使用的模型（openai/deepseek）")
    ai_provider: Optional[str] = Field(None, description="使用设置页已配置的 AI 提供商")
    providers: Optional[List[str]] = Field(
        None,
        description="多提供商横向对比：为列表中每个提供商各生成 count 个标题，"
        "分别使用各自配置的 base_url/api_key/model。留空则沿用单模型行为。",
    )
    base_url: Optional[str] = Field(None, description="自定义 AI 服务 Base URL")
    api_key: Optional[str] = Field(None, description="自定义 AI 服务 API Key")


class GenerateContentRequest(BaseModel):
    """生成正文请求"""
    topic: str = Field(..., description="文章主题")
    title: str = Field(..., description="文章标题")
    style: str = Field(
        default="professional",
        description="写作风格：professional(专业)/casual(轻松)/humor(幽默)/story(故事)/emotion(情感)/dry_goods(干货)/opinion(观点)/trend(热点)"
    )
    length: str = Field(default="medium", description="长度：short(800-1000字)/medium(1200-1800字)/long(2500-3000字)")
    audience: Optional[str] = Field(None, description="目标读者及其具体问题")
    goal: Optional[str] = Field(None, description="文章希望读者获得的结果")
    source_material: Optional[str] = Field(None, max_length=12000, description="人工确认的事实材料或证据摘录")
    source_url: Optional[str] = Field(None, max_length=1000, description="可追溯来源链接")
    model: Optional[str] = Field(None, description="使用的模型")
    ai_provider: Optional[str] = Field(None, description="使用设置页已配置的 AI 提供商")
    base_url: Optional[str] = Field(None, description="自定义 AI 服务 Base URL")
    api_key: Optional[str] = Field(None, description="自定义 AI 服务 API Key")


class AutoGenerateRequest(BaseModel):
    """一键生成只产生本地内容，不得触发外部写入。"""

    model_config = ConfigDict(extra="forbid")
    topic: str = Field(..., description="文章主题")
    source_url: Optional[str] = Field(None, description="来源链接")
    enable_wechat_publish: bool = Field(default=False, description="兼容字段；必须为 false")
    model: Optional[str] = Field(None, description="使用的模型")
    base_url: Optional[str] = Field(None, description="自定义 AI 服务 Base URL")
    api_key: Optional[str] = Field(None, description="自定义 AI 服务 API Key")

    @field_validator("enable_wechat_publish")
    @classmethod
    def reject_external_write(cls, value: bool) -> bool:
        if value:
            raise ValueError("一键生成不得自动创建微信草稿")
        return False


class TitleResponse(BaseModel):
    """标题响应"""
    title: str
    click_rate: float
    provider: Optional[str] = Field(None, description="生成该标题的提供商（多提供商模式下标注来源）")
    model: Optional[str] = Field(None, description="生成该标题的模型")


class TitleScoreRequest(BaseModel):
    """标题评分请求"""
    title: str = Field(..., description="待评分的标题")
    topic: Optional[str] = Field(None, description="文章主题（可选，用于更准确评分）")
    model: Optional[str] = Field(None, description="使用的模型")
    ai_provider: Optional[str] = Field(None, description="使用设置页已配置的 AI 提供商")
    base_url: Optional[str] = Field(None, description="自定义 AI 服务 Base URL")
    api_key: Optional[str] = Field(None, description="自定义 AI 服务 API Key")


class TitleScoreResponse(BaseModel):
    """标题评分响应"""
    score: int = Field(..., description="总分(0-100)")
    click_rate: float = Field(..., description="预估点击率(0-100%)")
    analysis: str = Field(..., description="综合评价")
    dimensions: Dict[str, Any] = Field(..., description="各维度评分")
    suggestions: List[str] = Field(..., description="优化建议")
    demand_signal: Optional[Dict[str, Any]] = Field(
        None,
        description="搜索需求命中信号（透明权重）：命中词、加分数、数据来源与信任等级",
    )


class ContentResponse(BaseModel):
    """正文响应"""
    content: str
    summary: str
    quality_score: float
    quality_report: Optional[Dict[str, Any]] = None
    seo_data: Optional[Dict[str, Any]] = None


@router.post("/generate-titles", response_model=List[TitleResponse])
async def generate_titles(request: GenerateTitlesRequest, db: AsyncSession = Depends(get_db)):
    """
    生成文章标题

    Args:
        request: 生成标题请求
        db: 数据库会话

    Returns:
        标题列表
    """
    try:
        if not isinstance(ai_writer_service, _DefaultAIWriterService):
            try:
                return await ai_writer_service.generate_titles(
                    topic=request.topic,
                    count=request.count,
                    model=request.model,
                )
            except Exception as service_error:
                raise RuntimeError("AI writer service failed") from service_error

        # 多提供商横向对比：为每个提供商各生成 count 个标题，标注来源，供人工挑选
        providers = [p.strip().lower() for p in (request.providers or []) if p and p.strip()]
        if providers:
            results: list[TitleResponse] = []
            errors: list[str] = []
            for provider_id in dict.fromkeys(providers):  # 去重且保序
                try:
                    api_key, base_url, model = await resolve_provider_runtime_config(db, provider_id)
                    logger.info(f"生成标题[{provider_id}]，主题: {request.topic}, 模型: {model}")
                    titles = await _generate_titles_once(
                        request.topic, request.count, api_key, base_url, model
                    )
                    for item in titles:
                        results.append(TitleResponse(
                            title=item.get("title", ""),
                            click_rate=float(item.get("click_rate", 80)),
                            provider=provider_id,
                            model=model,
                        ))
                except HTTPException as provider_error:
                    # 单个提供商未配置或调用失败时跳过，不影响其他提供商
                    errors.append(f"{provider_id}: {provider_error.detail}")
                    logger.warning(f"提供商 {provider_id} 标题生成跳过: {provider_error.detail}")
                except Exception as provider_error:
                    errors.append(f"{provider_id}: {type(provider_error).__name__}")
                    logger.warning(f"提供商 {provider_id} 标题生成失败: {type(provider_error).__name__}")

            if not results:
                raise HTTPException(
                    status_code=502,
                    detail={
                        "message": "所有指定提供商均未能生成标题，请检查密钥与模型配置",
                        "error_type": "ai_generate_titles_all_failed",
                        "provider_errors": errors,
                    },
                )
            # 按预估点击率降序，方便人工快速对比各模型网感
            results.sort(key=lambda r: r.click_rate, reverse=True)
            return results

        # 单模型路径（向后兼容原行为）
        api_key, base_url, model = await resolve_ai_runtime_config(
            db,
            request.model,
            request.base_url,
            request.api_key,
            request.ai_provider,
        )

        logger.info(f"生成标题，主题: {request.topic}, 数量: {request.count}")
        logger.info(
            "使用AI模型: %s, API地址: %s, key=%s, provider=%s",
            model,
            base_url,
            describe_api_key(api_key),
            (request.ai_provider or "").strip() or "default",
        )

        titles = await _generate_titles_once(
            request.topic, request.count, api_key, base_url, model
        )
        logger.info(
            "标题生成成功 model=%s count=%s topic=%s",
            model,
            len(titles),
            (request.topic or "")[:40],
        )
        return [
            TitleResponse(title=t["title"], click_rate=t.get("click_rate", 80))
            for t in titles
        ]

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        logger.error(f"生成标题失败: {type(e).__name__}: {str(e)}")
        logger.error(f"错误详情: {traceback.format_exc()}")

        friendly = str(e) if str(e) else "AI 标题生成失败，请检查模型配置或稍后重试"
        if _is_empty_json_response_error(e):
            friendly = (
                "上游 AI 返回空响应或非 JSON，常见于 Gemini 误走 OpenAI 协议、"
                "Base URL/模型不匹配或网关空 body。请到设置页核对提供商与模型后重试。"
            )
        raise HTTPException(
            status_code=502,
            detail={
                "message": friendly,
                "error_type": "ai_generate_titles_failed",
                "debug_error": str(e) if settings.DEBUG else None,
            }
        )


@router.post("/generate-content", response_model=ContentResponse)
async def generate_content(request: GenerateContentRequest, db: AsyncSession = Depends(get_db)):
    """
    生成文章正文
    
    Args:
        request: 生成正文请求
        db: 数据库会话
    
    Returns:
        正文内容
    """
    try:
        if not isinstance(ai_writer_service, _DefaultAIWriterService):
            try:
                generated = await ai_writer_service.generate_content(
                    topic=request.topic,
                    title=request.title,
                    style=request.style,
                    length=request.length,
                    model=request.model,
                )
                if generated:
                    return generated
            except Exception as service_error:
                raise RuntimeError("AI writer service failed") from service_error

        api_key, base_url, model = await resolve_ai_runtime_config(
            db,
            request.model,
            request.base_url,
            request.api_key,
            request.ai_provider,
        )

        logger.info(f"生成正文，标题: {request.title}")
        logger.info(
            "使用AI模型: %s, API地址: %s, key=%s, provider=%s",
            model,
            base_url,
            describe_api_key(api_key),
            (request.ai_provider or "").strip() or "default",
        )
        content_timeout = 90.0 if not is_official_openai_endpoint(base_url) else 180.0

        # 长度映射
        length_map = {
            "short": "800-1000字",
            "medium": "1200-1800字",
            "long": "2500-3000字"
        }
        
        # 风格映射 - 自媒体创作风格
        style_map = {
            "professional": "专业严谨，深度分析，适合行业洞察和技术解读",
            "casual": "轻松活泼，通俗易懂，像朋友聊天一样自然",
            "humor": "幽默风趣，生动有趣，用段子和梗让内容更生动",
            "story": "故事叙述型，用真实案例和故事打动读者",
            "emotion": "情感共鸣型，直击内心，引发读者情绪共振",
            "dry_goods": "干货分享型，实用至上，步骤清晰可操作",
            "opinion": "观点评论型，犀利独到，敢于表达立场",
            "trend": "热点解读型，紧跟时事，快速分析热点事件"
        }
        
        source_material = (request.source_material or "").strip()
        evidence_context = source_material if source_material else "未提供外部核验材料，本稿只能写分析、经验与方法，不能补造事实。"

        prompt = f"""你是一位资深的公众号编辑，任务是写出可信、具体、对读者有信息增量的文章，而不是套用爆款模板。

## 文章任务
- 标题：{request.title}
- 主题：{request.topic}
- 目标读者：{request.audience or '根据主题识别最需要解决该问题的成年人'}
- 读者收获：{request.goal or '获得一个清晰判断和可执行的方法'}
- 字数：{length_map.get(request.length, '1200-1800字')}
- 表达风格：{style_map.get(request.style, '专业严谨，深度分析')}
- 来源链接：{request.source_url or '无'}

## 已确认材料
{evidence_context}

## 事实边界（硬约束）
1. 只能把“已确认材料”中的信息写成外部事实；材料未提供时，明确以作者分析、经验或假设来表达。
2. 禁止编造具体数字、年份、引语、研究结论、人物经历、媒体报道和专家背书。
3. 不得使用“人民日报推荐”“专家指出”“数据显示”“90%的人”等无法由材料核验的表述。
4. 标题中的每个承诺都必须在正文中找到对应解释、步骤或证据。

## 真人感硬约束
1. 至少两处第一人称经历（我之前/我后来/我自己/我合作时…）。
2. 至少一个具体场景（人物+动作+结果），不要只有抽象道理。
3. 禁止模板标签：可截图金句、读者可执行步骤、第一要点、结论先行、核心看点、深度解读。
4. 小标题用人话；结尾像聊天收束，不要口号升华。

## 内容结构
1. 开头在120字内说明读者的具体问题和本文结论，禁止万能时代背景。
2. 用3-5个有信息含量的小标题展开，每节包含“判断 + 具体场景/例子 + 为什么 + 读者怎么做”。
3. 对方法类内容给出可执行步骤、适用场景和失败条件；对观点类内容给出反例或边界。
4. 删除“值得关注、未来可期、抓住机遇、让我们一起努力”等不提供信息的句子。
5. {ENDING_DIRECTIVE}

## 排版
- 使用 Markdown 二级标题、短段落和必要列表。
- 重点句可以加粗，但不要堆金句、Emoji 和营销口号。
- 直接输出正文，不解释创作过程。
"""

        content = await _chat_completion_text(
            api_key=api_key,
            base_url=base_url,
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你是严谨且有个人声线的中文公众号编辑。"
                        "优先保证事实边界、信息增量、标题兑现、可执行性和真人讲述感。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=4000,
            timeout=content_timeout,
        )

        summary = content_quality_service.build_summary(content)
        quality_report = content_quality_service.evaluate(
            title=request.title,
            summary=summary,
            content=content,
            source_url=request.source_url,
        )

        refined_once = False
        if should_refine_for_quality(quality_report):
            logger.info(
                "正文真人感/质量不足，触发自动重写一次: status=%s human_voice=%s",
                quality_report.get("status"),
                (quality_report.get("dimensions") or {}).get("human_voice"),
            )
            refine_messages = build_content_refine_messages(
                title=request.title,
                topic=request.topic,
                draft=content,
                style=style_map.get(request.style, request.style),
                length_hint=length_map.get(request.length, request.length),
                audience=request.audience or "根据主题识别最需要解决该问题的成年人",
                goal=request.goal or "获得一个清晰判断和可执行的方法",
                evidence_context=evidence_context,
                quality=quality_report,
            )
            try:
                refined_content = await _chat_completion_text(
                    api_key=api_key,
                    base_url=base_url,
                    model=model,
                    messages=refine_messages,
                    temperature=0.55,
                    max_tokens=4000,
                    timeout=content_timeout,
                )
                refined_summary = content_quality_service.build_summary(refined_content)
                refined_report = content_quality_service.evaluate(
                    title=request.title,
                    summary=refined_summary,
                    content=refined_content,
                    source_url=request.source_url,
                )
                # 仅当重写后不更差时采用（优先更高分；同分则接受以纳入 refined 标记）
                if refined_report.get("score", 0) >= quality_report.get("score", 0):
                    content = refined_content
                    summary = refined_summary
                    quality_report = refined_report
                    refined_once = True
                else:
                    logger.info(
                        "自动重写未提升分数（%s -> %s），保留原文",
                        quality_report.get("score"),
                        refined_report.get("score"),
                    )
            except Exception as refine_error:  # noqa: BLE001
                logger.warning("正文自动重写失败，保留首稿: %s", type(refine_error).__name__)

        quality_report["refined_once"] = refined_once
        quality_score = quality_report["score"]

        logger.info(
            "内容生成完成，质量评分: %s，状态: %s，refined_once=%s",
            quality_score,
            quality_report["status"],
            refined_once,
        )

        return ContentResponse(
            content=content,
            summary=summary,
            quality_score=quality_score,
            quality_report=quality_report,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        logger.error(f"生成正文失败: {type(e).__name__}: {str(e)}")
        logger.error(f"错误详情: {traceback.format_exc()}")

        friendly = str(e).strip()
        if "Timeout" in type(e).__name__:
            current_url = locals().get("base_url") or ""
            current_model = locals().get("model") or ""
            friendly = (
                f"上游 Chat Completions 超时。当前 API 地址 {current_url}，模型 {current_model}。"
                "该网关模型列表可能仍可用，但正文生成上游无响应。请更换其他平台正在使用的 Base URL。"
            )
        elif not friendly:
            friendly = "AI 正文生成失败，请检查模型配置或稍后重试"
        raise HTTPException(
            status_code=502,
            detail={
                "message": friendly,
                "error_type": "ai_generate_content_failed",
                "debug_error": str(e) if settings.DEBUG else None,
            }
        )


class BatchArticleRequest(BaseModel):
    """批量生成文章请求"""
    articles: List[Dict[str, str]] = Field(..., description="文章列表，每项包含title、topic、style、length")
    model: Optional[str] = Field(None, description="使用的AI模型")


class BatchArticleResponse(BaseModel):
    """批量生成文章响应"""
    results: List[Dict[str, Any]]
    success_count: int
    failed_count: int


@router.post("/generate-batch", response_model=BatchArticleResponse)
async def generate_batch_articles(request: BatchArticleRequest, db: AsyncSession = Depends(get_db)):
    """
    批量生成文章（解决自媒体创作者痛点：批量生产效率低）
    
    一次性生成多篇不同主题的文章，提高内容生产效率
    
    Args:
        request: 批量生成请求
        db: 数据库会话
    
    Returns:
        批量生成结果
    """
    try:
        config = await get_config_from_db(db)
        if not config or not config.api_key:
            raise HTTPException(status_code=400, detail="请先在设置中配置AI API Key")
        
        logger.info(f"批量生成文章，共 {len(request.articles)} 篇")
        
        # 创建自定义 httpx 客户端
        http_client = httpx.AsyncClient(
            verify=True,
            timeout=httpx.Timeout(120.0, connect=10.0, read=60.0, write=60.0),
            follow_redirects=True,
            trust_env=False,
        )
        
        model = request.model or config.model or "deepseek-chat"
        base_url = config.base_url or "https://api.deepseek.com/v1"
        
        from openai import AsyncOpenAI

        async with AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            http_client=http_client
        ) as client:
            results = []
            
            for article_req in request.articles:
                try:
                    # 构建提示词
                    prompt = f"""请撰写一篇微信公众号文章：

标题：{article_req.get('title')}
主题：{article_req.get('topic')}
字数要求：{article_req.get('length', 'medium')}
风格：{article_req.get('style', 'professional')}

要求：
1. 开篇吸引人，有悬念或痛点
2. 内容有深度，提供实用价值
3. 结构清晰，有明确的小标题
4. 结尾有总结和行动号召

请以Markdown格式输出。"""
                    
                    response = await client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": "你是一位资深的自媒体内容创作者。"},
                            {"role": "user", "content": prompt}
                        ],
                        temperature=0.7,
                        max_tokens=4000
                    )
                    
                    content = response.choices[0].message.content
                    summary = content[:150] + "..." if len(content) > 150 else content
                    quality_score = _assess_quality(content)
                    
                    results.append({
                        "title": article_req.get('title'),
                        "topic": article_req.get('topic'),
                        "success": True,
                        "content": content,
                        "summary": summary,
                        "quality_score": quality_score
                    })
                    
                except Exception as e:
                    logger.error(f"生成文章失败: {e}")
                    results.append({
                        "title": article_req.get('title'),
                        "topic": article_req.get('topic'),
                        "success": False,
                        "error": str(e)
                    })
            
            success_count = sum(1 for r in results if r.get('success'))
            failed_count = len(results) - success_count
            
            logger.info(f"批量生成完成: 成功 {success_count} 篇, 失败 {failed_count} 篇")
            
            return BatchArticleResponse(
                results=results,
                success_count=success_count,
                failed_count=failed_count
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"批量生成文章失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"批量生成文章失败: {str(e)}")


def _assess_quality(content: str) -> float:
    """兼容旧调用：使用统一的确定性内容价值评估。"""
    import re

    heading = re.search(r"^#{1,3}\s+(.+)$", content or "", flags=re.MULTILINE)
    title = heading.group(1).strip() if heading else content_quality_service.build_summary(content, limit=30)
    summary = content_quality_service.build_summary(content)
    return float(
        content_quality_service.evaluate(
            title=title or "未命名文章",
            summary=summary,
            content=content,
        )["score"]
    )


@router.post("/auto-generate", response_model=dict)
async def auto_generate(request: AutoGenerateRequest, db: AsyncSession = Depends(get_db)):
    """
    一键全自动生成文章
    
    执行流程：
    1. 生成标题
    2. 生成正文
    3. 处理封面图
    4. 发布到微信（可选）
    
    Args:
        request: 全自动生成请求
        db: 数据库会话
    
    Returns:
        生成结果
    """
    try:
        if not isinstance(ai_writer_service, _DefaultAIWriterService):
            titles = await ai_writer_service.generate_titles(topic=request.topic, count=1, model=request.model)
            selected_title = titles[0]["title"] if titles else f"{request.topic}观察"
            generated = await ai_writer_service.generate_content(
                topic=request.topic,
                title=selected_title,
                style="professional",
                length="medium",
                model=request.model,
            )

            result = {
                "steps": [
                    {"step": 1, "status": "completed", "title": selected_title},
                    {"step": 2, "status": "completed", "summary": generated.get("summary", "")},
                ],
                "success": True,
                "article_id": None,
                "wechat_draft_id": None,
                "article": {
                    "title": selected_title,
                    "content": generated.get("content", ""),
                    "summary": generated.get("summary", ""),
                    "quality_score": generated.get("quality_score", 0),
                },
            }

            return result

        # 从数据库获取配置
        config = await get_config_from_db(db)
        if not config or not config.api_key:
            raise HTTPException(status_code=400, detail="请先在设置中配置AI API Key")
        
        logger.info(f"一键全自动生成，主题: {request.topic}")
        
        result = {
            "steps": [],
            "success": False,
            "article_id": None,
            "wechat_draft_id": None
        }
        
        # 步骤1: 生成标题
        result["steps"].append({"step": 1, "status": "running", "message": "正在生成标题..."})

        # 选择模型和基础URL，使用默认值确保配置完整
        model = request.model or config.model or "deepseek-chat"
        base_url = config.base_url or "https://api.deepseek.com/v1"

        logger.info(f"使用AI模型: {model}, API地址: {base_url}")

        # 创建自定义 httpx 客户端（修复 Windows SSL 问题）
        http_client = httpx.AsyncClient(
            verify=True,  # 始终启用 TLS 证书验证
            timeout=httpx.Timeout(300.0, connect=10.0),  # 增加到300秒，生成正文需要更长时间
            follow_redirects=True,
            trust_env=False,
        )
        
        # 创建OpenAI客户端（使用async with自动管理连接）
        from openai import AsyncOpenAI

        async with AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            http_client=http_client
        ) as client:
            prompt = f"""请为以下主题生成 1 个吸引人的文章标题，要求：
1. 标题简洁有力，能吸引点击
2. 标题长度在15-25字之间
3. 体现科技感和前沿性
4. 适合微信公众号发布

主题：{request.topic}

请以JSON格式返回，格式如下：
[
  {{"title": "标题1", "click_rate": 85}}
]
click_rate为预测点击率（0-100）"""

            response = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "你是一个专业的公众号标题创作专家。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=1000
            )

            content = response.choices[0].message.content
            import json, re
            json_match = re.search(r'\[.*\]', content, re.DOTALL)
            if json_match:
                content = json_match.group(0)
            titles = json.loads(content)

            if not titles:
                raise HTTPException(status_code=500, detail="生成标题失败")

            selected_title = titles[0]["title"]
            result["steps"][0]["status"] = "completed"
            result["steps"][0]["title"] = selected_title
            logger.info(f"生成标题完成: {selected_title}")

            # 步骤2: 生成正文
            result["steps"].append({"step": 2, "status": "running", "message": "正在生成正文..."})

            length_map = {
                "short": "800-1000字",
                "medium": "1200-1800字",
                "long": "2500-3000字"
            }

            prompt = f"""请根据以下信息撰写一篇微信公众号文章：

标题：{selected_title}
主题：{request.topic}
字数要求：{length_map['medium']}
风格要求：专业严谨，深度分析

文章要求：
1. 开头要有吸引人的引言
2. 正文结构清晰，有小标题
3. 内容要有深度和见解
4. 结尾要有总结和展望
5. 适合手机阅读，段落不宜过长

请直接输出文章内容，不要包含其他说明。"""

            response = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "你是一个专业的科技内容创作者，擅长撰写深度科技文章。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=4000
            )

            article_content = response.choices[0].message.content
            summary = article_content[:100] + "..." if len(article_content) > 100 else article_content
            quality_score = _assess_quality(article_content)

            result["steps"][1]["status"] = "completed"
            result["steps"][1]["summary"] = summary
            logger.info("生成正文完成")
        
        # 步骤3: 处理封面图
        result["steps"].append({"step": 3, "status": "running", "message": "正在处理封面图..."})
        image_path = await image_generation_service.generate_article_cover(selected_title[:20])
        
        result["steps"][2]["status"] = "completed"
        result["steps"][2]["image_path"] = image_path
        logger.info(f"封面图处理完成: {image_path}")
        
        result["success"] = True
        result["article"] = {
            "title": selected_title,
            "content": article_content,
            "summary": summary,
            "quality_score": quality_score
        }
        
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"一键生成失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"一键生成失败: {str(e)}")


@router.get("/providers", response_model=List[Dict[str, Any]])
async def get_ai_providers(db: AsyncSession = Depends(get_db)):
    """
    获取AI提供商列表

    返回所有可用的AI提供商及其配置状态

    Returns:
        AI提供商列表
    """
    try:
        # 从数据库获取配置
        config = await get_config_from_db(db)

        # 定义所有支持的AI提供商
        providers = [
            {
                "id": "deepseek",
                "name": "DeepSeek",
                "display_name": "DeepSeek (深度求索)",
                "description": "国产大语言模型，性价比高，适合中文创作",
                "configured": False,
                "model": "deepseek-chat",
                "base_url": "https://api.deepseek.com/v1"
            },
            {
                "id": "openai",
                "name": "OpenAI",
                "display_name": "OpenAI 兼容（含中转站）",
                "description": "Chat Completions / Responses 兼容协议；填中转 Base URL 与渠道模型名（如 gpt-5-nano）",
                "configured": False,
                "model": "gpt-5-nano",
                "base_url": "https://api.openai.com/v1"
            },
            {
                "id": "gemini",
                "name": "Gemini",
                "display_name": "Google Gemini",
                "description": "Google最新AI模型，支持多模态",
                "configured": False,
                "model": "gemini-pro",
                "base_url": "https://generativelanguage.googleapis.com/v1beta"
            },
            {
                "id": "claude",
                "name": "Claude",
                "display_name": "Anthropic Claude",
                "description": "安全性高，适合长文本创作",
                "configured": False,
                "model": "claude-3-opus",
                "base_url": "https://api.anthropic.com/v1"
            }
        ]

        # 检查哪些提供商已配置
        if config and config.api_key:
            current_provider = config.ai_provider or "deepseek"

            # 更新当前提供商的配置状态
            for provider in providers:
                if provider["id"] == current_provider:
                    provider["configured"] = True
                    provider["model"] = config.model or provider["model"]
                    provider["base_url"] = config.base_url or provider["base_url"]
                    break

        logger.info(f"返回AI提供商列表，共 {len(providers)} 个提供商，{sum(p['configured'] for p in providers)} 个已配置")

        return providers

    except Exception as e:
        logger.error(f"获取AI提供商列表失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取AI提供商列表失败: {str(e)}")


# ========== 兼容性路由 ==========

async def _title_demand_signal(db: AsyncSession, title: str) -> Dict[str, Any]:
    """计算标题的搜索需求命中信号（透明权重，未命中不扣分）。

    需求词来自 hotspots 表中 source='search_suggest' 的 active 词
    （360/Bing 联想长尾词）。命中 = 标题包含需求词；+4 分/词，上限 +8。
    绝不因词池查询失败阻断评分：任何异常都返回零 bonus。
    """
    empty: Dict[str, Any] = {
        "hit_words": [],
        "bonus": 0,
        "ai_raw_score": None,
        "source": "360/Bing 搜索联想",
        "trust_level": "proxy",
    }
    try:
        from ..models.hotspot import Hotspot as _Hotspot
        rows = await db.execute(
            select(_Hotspot.title).where(
                _Hotspot.source == "search_suggest",
                _Hotspot.is_active == True,  # noqa: E712
            ).limit(200)
        )
        demand_words = [r[0] for r in rows.all() if r[0]]
    except Exception as e:  # noqa: BLE001
        logger.info("需求词池查询失败，跳过需求维度: %s", type(e).__name__)
        return dict(empty)

    hits = sorted(
        {w for w in demand_words if w and w in (title or "")},
        key=lambda x: -len(x),
    )
    signal = dict(empty)
    signal["hit_words"] = hits
    signal["bonus"] = min(len(hits) * 4, 8)
    return signal


@router.post("/score-title", response_model=TitleScoreResponse)
async def score_title(request: TitleScoreRequest, db: AsyncSession = Depends(get_db)):
    """
    评分标题质量和预估点击率
    
    使用AI模型从多个维度评估标题质量，包括：
    - 吸引力（好奇心缺口、情感触发）
    - 清晰度（是否明确传达主题）
    - 长度优化（是否适中）
    - 关键词使用
    - 数字化程度
    
    Args:
        request: 标题评分请求
        db: 数据库会话
        
    Returns:
        评分结果和建议
    """
    try:
        api_key, base_url, model = await resolve_ai_runtime_config(
            db,
            request.model,
            request.base_url,
            request.api_key,
            request.ai_provider,
        )

        logger.info(f"评分标题: {request.title}")
        logger.info(f"使用AI模型: {model}, API地址: {base_url}")

        # 构建评分提示词
        topic_context = f"文章主题：{request.topic}\n" if request.topic else ""
        prompt = f"""请作为资深自媒体运营专家，对以下标题进行专业评分。

{topic_context}待评分标题："{request.title}"

请从以下5个维度进行评分（每项0-20分，总分100分）：
1. 吸引力：是否能激发读者点击欲望（好奇心、情感触发、悬念设置）
2. 清晰度：是否明确传达文章核心内容（避免标题党，真实反映内容）
3. 长度：字数是否适中（中文标题15-25字最佳）
4. 关键词：是否包含热门关键词或行业术语
5. 数字化：是否有效使用数字、数据增强说服力

请以JSON格式返回：
{{
    "score": 总分(0-100),
    "click_rate": 预估点击率(0-100),
    "analysis": "综合评价（50字以内）",
    "dimensions": {{
        "吸引力": 分数,
        "清晰度": 分数,
        "长度": 分数,
        "关键词": 分数,
        "数字化": 分数
    }},
    "suggestions": ["优化建议1", "优化建议2", "优化建议3"]
}}

注意：click_rate是基于标题质量的预估点击率，优秀标题可达15-25%，普通标题5-10%，较差标题<5%"""

        content = await _chat_completion_text(
            api_key=api_key,
            base_url=base_url,
            model=model,
            messages=[
                {"role": "system", "content": "你是资深自媒体运营专家，擅长标题优化和流量分析。只返回JSON格式数据，不要任何额外说明。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=800,
            timeout=60.0,
        )

        # 提取JSON
        try:
            # 尝试直接解析
            result = json.loads(content)
        except json.JSONDecodeError:
            # 尝试从文本中提取JSON
            import re
            json_match = re.search(r'\{[\s\S]*\}', content)
            if json_match:
                result = json.loads(json_match.group())
            else:
                raise ValueError("无法解析AI响应")
        
        # 验证必需字段
        required_fields = ['score', 'click_rate', 'analysis', 'dimensions', 'suggestions']
        for field in required_fields:
            if field not in result:
                result[field] = [] if field == 'suggestions' else {} if field == 'dimensions' else 0

        # ── 搜索需求命中维度（透明加分，未命中不扣分）──
        # 需求词池 = search_suggest 热点的 active 词（360/Bing 联想长尾词）。
        # 命中 = 标题包含需求词；+4 分/词，上限 +8。AI 原始分保留在
        # demand_signal.ai_raw_score，总分为 ai_raw_score + bonus 封顶 100。
        demand_signal = await _title_demand_signal(db, request.title)
        if demand_signal["bonus"] > 0:
            ai_raw = int(result['score'] or 0)
            result['score'] = min(100, ai_raw + demand_signal["bonus"])
            result['suggestions'] = list(result.get('suggestions') or [])
            result['suggestions'].insert(
                0,
                f"标题命中搜索需求词 {('、'.join(demand_signal['hit_words']))}，"
                f"需求维度 +{demand_signal['bonus']} 分（AI 原始分 {ai_raw}）。",
            )

        logger.info(f"标题评分完成: {request.title[:20]}... 得分: {result['score']}")

        return TitleScoreResponse(
            score=result['score'],
            click_rate=result['click_rate'],
            analysis=result['analysis'],
            dimensions=result['dimensions'],
            suggestions=result['suggestions'],
            demand_signal=demand_signal,
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"标题评分失败: {str(e)}")
        raise HTTPException(
            status_code=502,
            detail={
                "message": "AI 标题评分失败，请检查模型配置或稍后重试",
                "error_type": "ai_score_title_failed",
                "debug_error": str(e) if settings.DEBUG else None,
            },
        )
