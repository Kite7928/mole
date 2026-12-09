"""OpenAI-compatible gateway helpers.

One Hub / 中转站走 Chat Completions，模型 ID 必须是纯 id。
渠道标注、Bearer 前缀、官方 Responses 自动切换都会把可用令牌打成 401。
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from ..core.config import settings


_REASONING_PREFIXES = ("gpt-5", "o1", "o3", "o4")
_OFFICIAL_OPENAI_HOSTS = {"api.openai.com", "api.openai.com:443"}
_NATIVE_HOST_MARKERS = ("generativelanguage.googleapis.com", "api.anthropic.com")
_COMPAT_ENDPOINT_SUFFIXES = (
    "/chat/completions",
    "/completions",
    "/responses",
    "/models",
)


def sanitize_model_id(model: str | None) -> str:
    value = (model or "").replace("\ufeff", "").strip().strip('"').strip("'")
    for separator in ("[", "［", "【", "(", "（"):
        if separator in value:
            value = value.split(separator, 1)[0].strip()
    return value


def sanitize_api_key(api_key: str | None) -> str:
    value = (api_key or "").replace("\ufeff", "").strip().strip('"').strip("'")
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    return "".join(value.split())


def is_placeholder_api_key(api_key: str | None) -> bool:
    value = sanitize_api_key(api_key)
    if len(value) < 24:
        return True
    lowered = value.lower()
    return any(token in lowered for token in ("placeholder", "changeme", "your-api-key", "sk-xxx"))


def describe_api_key(api_key: str | None) -> str:
    value = sanitize_api_key(api_key)
    if not value:
        return "missing"
    kind = "sk" if value.lower().startswith("sk-") else "other"
    return f"{kind}/len={len(value)}"


def normalize_openai_compatible_base_url(base_url: str | None) -> str:
    """Align gateway URLs with One Hub curl: https://host/v1 + /chat/completions."""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host not in {"localhost", "127.0.0.1"}:
        url = "https://" + url[len("http://"):]
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()

    lower = url.lower()
    for suffix in _COMPAT_ENDPOINT_SUFFIXES:
        if lower.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
            lower = url.lower()
            break

    while lower.endswith("/v1/v1"):
        url = url[:-3].rstrip("/")
        lower = url.lower()

    if any(marker in host for marker in _NATIVE_HOST_MARKERS):
        return url

    path = (urlparse(url).path or "").rstrip("/")
    if path in {"", "/"}:
        url = f"{url}/v1"
    return url


def openai_compat_headers(api_key: str | None, *, include_accept: bool = True) -> dict[str, str]:
    token = sanitize_api_key(api_key)
    headers = {"Content-Type": "application/json"}
    if include_accept:
        headers["Accept"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def chat_completions_url(base_url: str | None) -> str:
    return f"{normalize_openai_compatible_base_url(base_url).rstrip('/')}/chat/completions"


def chat_completions_payload(
    model: str | None,
    messages: list[dict[str, str]],
    *,
    temperature: float | None = 0.7,
    max_tokens: int | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": sanitize_model_id(model) or (model or ""),
        "messages": messages,
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if max_tokens is not None:
        cap = max(int(getattr(settings, "OPENAI_MAX_OUTPUT_TOKENS", 8000) or 8000), 256)
        payload["max_tokens"] = max(1, min(int(max_tokens), cap))
    if extra:
        payload.update(extra)
    return payload


def summarize_upstream_error(url: str, status_code: int, raw: str) -> str:
    text = (raw or "").strip()
    lowered = text.lower()
    if lowered.startswith("<!doctype html") or lowered.startswith("<html") or "<title>" in lowered:
        title = ""
        match = re.search(r"<title>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
        if match:
            title = re.sub(r"\s+", " ", match.group(1)).strip()
        suffix = f"：{title}" if title else ""
        return (
            f"上游返回 HTML 错误页（HTTP {status_code}）{suffix}。POST {url}。"
            "这不是模型协议问题：/v1/models 能通，只说明网关在线；"
            "chat/completions 这条上游当前不可达或超时。请换其他平台正在使用的 Base URL 后重新测试连接。"
        )
    if status_code in {401, 403} or "invalid_auth" in lowered or "无效的令牌" in text:
        return (
            f"{text[:240]} 当前请求 POST {url}。"
            "能拉 /v1/models 不代表该令牌有 chat 权限；"
            "请确认设置页 Base URL 与其他平台一致，并用完整 Key 点「测试 AI 连接」加密保存。"
        )
    return text[:400] or f"HTTP {status_code}"


def extract_chat_completion_text(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""

    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}

    content = message.get("content")

    text = ""
    if isinstance(content, str):
        text = content.strip()
    elif isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                value = item.get("text") or item.get("content")
                if value:
                    parts.append(str(value))
            elif isinstance(item, str):
                parts.append(item)
        text = "".join(parts).strip()

    reasoning_markers = (
        "Let me analyze",
        "Wait, I should",
        "Actually, let me",
        "Structure plan",
        "The task:",
        "Key constraints",
    )

    lowered = text.lower()
    if any(marker.lower() in lowered[:800] for marker in reasoning_markers):
        return ""

    text = re.sub(r"<think\\b[^>]*>.*?</think>", "", text, flags=re.I | re.S)

    return text.strip()


def _reasoning_exhausted(data: Any) -> bool:
    """判断是否为「推理模型思维链吃光预算」型空 content。

    特征（2026-10-19 hybgzs/glm-5.3-flash 实测日志）：
    content 为空字符串 + reasoning_content 非空 + finish_reason=length。
    """
    if not isinstance(data, dict):
        return False
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        return False
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    content = message.get("content")
    reasoning = message.get("reasoning_content") or message.get("reasoning")
    finish = str(first.get("finish_reason") or "").lower()
    content_empty = not content or (isinstance(content, str) and not content.strip())
    has_reasoning = bool(reasoning and str(reasoning).strip())
    if content_empty and has_reasoning:
        return True
    return content_empty and finish in {"length", "max_tokens"}


async def post_openai_chat_completion(
    http_client: Any,
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float | None = 0.7,
    max_tokens: int | None = None,
) -> str:
    """One Hub / 中转站走裸 POST，避免 OpenAI SDK 附加 Stainless 头导致 401。

    推理模型（glm-5.x 等）思维链会吃光输出预算导致 content 为空。
    梯级重试：
      1) 原样请求
      2) content 空 + 思维链耗尽 → 加 GLM 官方 thinking=disabled 再试
      3) thinking 参数被网关 400 或仍为空 → 预算翻倍（上限 16000）原样再试
    全部失败才抛错，错误信息带推理模型诊断。
    """
    url = chat_completions_url(base_url)
    headers = openai_compat_headers(api_key, include_accept=False)

    async def _post_once(budget: int | None, extra: dict[str, Any] | None):
        response = await http_client.post(
            url,
            headers=headers,
            json=chat_completions_payload(
                model,
                messages,
                temperature=temperature,
                max_tokens=budget,
                extra=extra,
            ),
        )
        raw = (response.text or "").strip()
        if response.status_code >= 400:
            return None, response.status_code, raw
        try:
            data = response.json()
        except Exception:
            raise RuntimeError(
                summarize_upstream_error(url, response.status_code, raw)
                or f"Chat Completions 返回非 JSON：{raw[:240]}"
            )
        return data, response.status_code, raw

    try:
        data, status, raw = await _post_once(max_tokens, None)
    except Exception as error:
        if "Timeout" in type(error).__name__ or "timeout" in str(error).lower():
            raise RuntimeError(
                f"上游 Chat Completions 超时。POST {url} model={sanitize_model_id(model) or model}。"
                "该网关 /v1/models 可能仍可用，但 chat 上游无响应。请更换其他平台正在使用的 Base URL 后重新测试连接。"
            ) from error
        raise

    if status >= 400:
        raise RuntimeError(summarize_upstream_error(url, status, raw))

    content = extract_chat_completion_text(data)
    if content:
        return content

    if not _reasoning_exhausted(data):
        raise RuntimeError(raw[:240] or "Chat Completions 返回空文本")

    # 梯级 2：GLM 系官方支持 thinking=disabled，经中转站透传即可关掉思维链
    try:
        data2, status2, raw2 = await _post_once(
            max_tokens, {"thinking": {"type": "disabled"}}
        )
    except Exception as retry_error:  # noqa: BLE001
        if "Timeout" in type(retry_error).__name__:
            raise
        data2, status2, raw2 = None, None, ""

    if data2 is not None and status2 == 200:
        content2 = extract_chat_completion_text(data2)
        if content2:
            return content2

    # 梯级 3：thinking 被拒(400) 或仍为空 → 预算翻倍原样重试
    doubled = max(int(max_tokens or 0) * 2, 4000) if max_tokens else max_tokens
    try:
        data3, status3, raw3 = await _post_once(doubled, None)
    except Exception:  # noqa: BLE001
        data3, status3, raw3 = None, None, ""

    if data3 is not None and status3 == 200:
        content3 = extract_chat_completion_text(data3)
        if content3:
            return content3

    raise RuntimeError(
        f"推理模型 {sanitize_model_id(model) or model} 思维链耗尽了输出预算，"
        f"三次尝试（原样/关闭思考/预算翻倍）后 content 仍为空。"
        f"POST {url}。建议在设置页换非推理模型，或联系网关开放更大输出额度。"
        f"最后响应片段：{(raw3 or raw2 or raw)[:200]}"
    )


def is_official_openai_endpoint(base_url: str | None) -> bool:
    host = (urlparse((base_url or "").strip()).hostname or "").lower()
    return host in _OFFICIAL_OPENAI_HOSTS


def is_reasoning_model(model: str | None) -> bool:
    normalized = sanitize_model_id(model).lower()
    return normalized.startswith(_REASONING_PREFIXES)


def uses_max_completion_tokens(base_url: str | None, model: str | None) -> bool:
    return is_official_openai_endpoint(base_url) and is_reasoning_model(model)


def should_use_responses_api(
    protocol: str | None,
    base_url: str | None = None,
    model: str | None = None,
) -> bool:
    if protocol == "responses":
        return True
    if protocol and protocol != "auto":
        return False
    return is_official_openai_endpoint(base_url) and is_reasoning_model(model)


def is_auth_error(error: Exception) -> bool:
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    if status in {401, 403}:
        return True
    name = type(error).__name__.lower()
    message = str(error).lower()
    return "auth" in name or "invalid_auth" in message or "无效的令牌" in str(error)
