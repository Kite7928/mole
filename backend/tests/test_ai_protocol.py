from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.ai_protocol import (
    chat_completions_payload,
    chat_completions_url,
    describe_api_key,
    extract_chat_completion_text,
    is_auth_error,
    is_official_openai_endpoint,
    is_placeholder_api_key,
    normalize_openai_compatible_base_url,
    openai_compat_headers,
    post_openai_chat_completion,
    sanitize_api_key,
    sanitize_model_id,
    should_use_responses_api,
    summarize_upstream_error,
    uses_max_completion_tokens,
)


@pytest.fixture(autouse=True)
def _fixed_output_cap(monkeypatch):
    """固定输出上限，避免本地 .env 的渠道配置改变协议断言。"""
    monkeypatch.setattr(settings, "OPENAI_MAX_OUTPUT_TOKENS", 8000)


def test_sanitize_model_id_strips_one_hub_channel_suffix():
    assert sanitize_model_id("gpt-5-nano [渠道id:33][輸出3k上限]") == "gpt-5-nano"
    assert sanitize_model_id("  gpt-5-nano［渠道id:33］") == "gpt-5-nano"
    assert sanitize_model_id("deepseek-chat") == "deepseek-chat"


def test_sanitize_api_key_strips_bearer_and_quotes():
    assert sanitize_api_key("Bearer sk-test") == "sk-test"
    assert sanitize_api_key('  "sk-test"  ') == "sk-test"
    assert sanitize_api_key("sk-test\n") == "sk-test"
    assert is_placeholder_api_key("sk-test") is True
    assert is_placeholder_api_key("sk-" + ("a" * 40)) is False
    assert describe_api_key("sk-" + ("a" * 40)).startswith("sk/len=")


def test_normalize_one_hub_base_url_matches_curl_protocol():
    assert normalize_openai_compatible_base_url("https://ai.hybgzs.com") == "https://ai.hybgzs.com/v1"
    assert normalize_openai_compatible_base_url("https://ai.hybgzs.com/v1/") == "https://ai.hybgzs.com/v1"
    assert normalize_openai_compatible_base_url("http://ai.hybgzs.com/v1/chat/completions") == "https://ai.hybgzs.com/v1"
    assert normalize_openai_compatible_base_url("https://ai.hybgzs.com/v1/v1") == "https://ai.hybgzs.com/v1"
    assert openai_compat_headers("sk-test")["Authorization"] == "Bearer sk-test"
    assert chat_completions_url("https://new.12ai.cn") == "https://new.12ai.cn/v1/chat/completions"
    payload = chat_completions_payload(
        "gpt-5-nano [渠道id:33][輸出3k上限]",
        [{"role": "user", "content": "Hello"}],
        max_tokens=10,
    )
    assert payload["model"] == "gpt-5-nano"
    assert payload["max_tokens"] == 10
    # 上限 8000：正文请求 4000 不再被砍（推理模型思维链需要头部空间）
    assert chat_completions_payload("gpt-5-nano", [{"role": "user", "content": "Hi"}], max_tokens=4000)["max_tokens"] == 4000
    assert chat_completions_payload("gpt-5-nano", [{"role": "user", "content": "Hi"}], max_tokens=99999)["max_tokens"] <= 8000
    # extra 参数透传（GLM thinking 开关走这里）
    payload_with_extra = chat_completions_payload(
        "glm-5.3-flash", [{"role": "user", "content": "Hi"}],
        max_tokens=100, extra={"thinking": {"type": "disabled"}},
    )
    assert payload_with_extra["thinking"] == {"type": "disabled"}


def test_one_hub_stays_on_chat_completions():
    base_url = "https://one-hub.example/v1"
    model = "gpt-5-nano [渠道id:33][輸出3k上限]"
    assert is_official_openai_endpoint(base_url) is False
    assert uses_max_completion_tokens(base_url, model) is False
    assert should_use_responses_api("auto", base_url, model) is False
    assert should_use_responses_api("chat_completions", base_url, model) is False
    assert should_use_responses_api("responses", base_url, model) is True


def test_official_openai_reasoning_models_can_use_responses():
    base_url = "https://api.openai.com/v1"
    assert uses_max_completion_tokens(base_url, "gpt-5-nano") is True
    assert should_use_responses_api("auto", base_url, "gpt-5-nano") is True


def test_summarize_upstream_error_extracts_html_title():
    html = '<html lang="en"><head><title>无法连接到服务器</title></head><body>cloudflare</body></html>'
    message = summarize_upstream_error("https://ai.hybgzs.com/v1/chat/completions", 502, html)
    assert "HTML 错误页" in message
    assert "无法连接到服务器" in message
    assert "POST https://ai.hybgzs.com/v1/chat/completions" in message
    assert "cloudflare" not in message


def test_is_auth_error_detects_one_hub_invalid_token():
    class GatewayError(Exception):
        status_code = 401

    assert is_auth_error(GatewayError("无效的令牌 (request id: abc) invalid_auth")) is True
    assert is_auth_error(RuntimeError("model not found")) is False


# ── 推理模型思维链耗尽：梯级重试（2026-10-19 hybgzs/glm-5.3-flash 实测形状）──

def _resp(payload, status=200):
    resp = SimpleNamespace()
    resp.status_code = status
    import json as _json
    resp.text = _json.dumps(payload, ensure_ascii=False)
    resp.json = lambda: payload
    return resp


def _reasoning_only_body():
    """glm-5.3-flash 思维链吃光预算的实测响应形状。"""
    return {
        "id": "chatcmpl-x",
        "object": "chat.completion",
        "choices": [{
            "index": 0,
            "finish_reason": "length",
            "message": {
                "role": "assistant",
                "content": "",
                "reasoning_content": "Let me think carefully about this task...",
            },
        }],
    }


def _ok_body(text="这是正文内容"):
    return {
        "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
    }


class FakeClient:
    """按脚本回放响应的假 httpx 客户端，并记录每次请求 payload。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    async def post(self, url, headers=None, json=None):
        self.calls.append({"url": url, "json": json})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.mark.asyncio
async def test_reasoning_exhaustion_retries_with_thinking_disabled():
    """梯级 2 生效：第一次 content 空思维链，加 thinking=disabled 后拿到正文。"""
    client = FakeClient([_resp(_reasoning_only_body()), _resp(_ok_body("星宿正文"))])
    text = await post_openai_chat_completion(
        client,
        api_key="sk-test",
        base_url="https://ai.hybgzs.com/v1",
        model="glm-5.3-flash",
        messages=[{"role": "user", "content": "写文章"}],
        max_tokens=4000,
    )
    assert text == "星宿正文"
    assert len(client.calls) == 2
    assert "thinking" not in client.calls[0]["json"]
    assert client.calls[1]["json"]["thinking"] == {"type": "disabled"}


@pytest.mark.asyncio
async def test_reasoning_exhaustion_falls_back_to_doubled_budget():
    """梯级 3 生效：thinking 被 400 拒后，预算翻倍原样重试拿到正文。"""
    client = FakeClient([
        _resp(_reasoning_only_body()),               # 梯级1：思维链吃光
        _resp({"error": "unknown field thinking"}, status=400),  # 梯级2：参数被拒
        _resp(_ok_body("翻倍后的正文")),              # 梯级3：×2 预算成功
    ])
    text = await post_openai_chat_completion(
        client,
        api_key="sk-test",
        base_url="https://ai.hybgzs.com/v1",
        model="glm-5.3-flash",
        messages=[{"role": "user", "content": "写文章"}],
        max_tokens=4000,
    )
    assert text == "翻倍后的正文"
    assert len(client.calls) == 3
    assert client.calls[2]["json"]["max_tokens"] == 8000
    assert "thinking" not in client.calls[2]["json"]


@pytest.mark.asyncio
async def test_reasoning_exhaustion_raises_clear_diagnostic_after_all_ladder():
    """三级全失败 → 抛出推理模型诊断错误，不再是无信息裸响应。"""
    client = FakeClient([
        _resp(_reasoning_only_body()),
        _resp(_reasoning_only_body()),
        _resp(_reasoning_only_body()),
    ])
    with pytest.raises(RuntimeError) as exc:
        await post_openai_chat_completion(
            client,
            api_key="sk-test",
            base_url="https://ai.hybgzs.com/v1",
            model="glm-5.3-flash",
            messages=[{"role": "user", "content": "写文章"}],
            max_tokens=4000,
        )
    assert "思维链" in str(exc.value)
    assert "glm-5.3-flash" in str(exc.value)


@pytest.mark.asyncio
async def test_plain_empty_content_without_reasoning_raises_immediately():
    """非思维链原因的空 content（如网关空 body）不进梯级，直接抛错。"""
    empty_body = {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": ""}}]}
    client = FakeClient([_resp(empty_body)])
    with pytest.raises(RuntimeError):
        await post_openai_chat_completion(
            client,
            api_key="sk-test",
            base_url="https://ai.hybgzs.com/v1",
            model="glm-5.3-flash",
            messages=[{"role": "user", "content": "写文章"}],
            max_tokens=1000,
        )
    assert len(client.calls) == 1


def test_extract_rejects_reasoning_leak_in_content():
    """content 里混入思维链标记时拒绝（防 CoT 泄漏为正文）。"""
    leaked = {
        "choices": [{
            "message": {
                "content": "Let me analyze this task carefully. Wait, I should reconsider...",
            },
        }],
    }
    assert extract_chat_completion_text(leaked) == ""
    assert extract_chat_completion_text(_ok_body("正常正文")) == "正常正文"
