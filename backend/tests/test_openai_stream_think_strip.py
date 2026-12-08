# -*- coding: utf-8 -*-
"""流式生成中剥离内联思维链（<think>...</think>）的回归测试。

背景：推理模型的思考过程本应走独立的 reasoning_content delta，不会被 content 取到；
但部分兼容网关会把 <think>...</think> 内联进 content 逐块下发，若不剥离会导致
"审题式"思维链泄漏进正文流。此处覆盖跨块拆分、异常截断、正文含裸 < 符号等边界。
"""

from unittest.mock import MagicMock

import pytest

from app.services.providers.openai_provider import OpenAICompatibleProvider


def _make_chunk(text):
    """构造一个仅含 delta.content 的流式分块。"""
    chunk = MagicMock()
    delta = MagicMock()
    delta.content = text
    chunk.choices = [MagicMock(delta=delta)]
    return chunk


class _FakeStream:
    """模拟 OpenAI 异步流式响应。"""

    def __init__(self, pieces):
        self._pieces = pieces

    def __aiter__(self):
        self._it = iter(self._pieces)
        return self

    async def __anext__(self):
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration


async def _collect_stream(pieces):
    """驱动 generate_stream，收集最终吐给前端的正文。"""
    provider = OpenAICompatibleProvider.__new__(OpenAICompatibleProvider)
    provider._client = MagicMock()
    # 跳过懒初始化，直接使用测试注入的假客户端
    provider._client_initialized = True

    async def _create(**_kwargs):
        return _FakeStream([_make_chunk(text) for text in pieces])

    provider._client.chat.completions.create = _create

    out = []
    async for chunk in provider.generate_stream(messages=[], model="m"):
        out.append(chunk)
    return "".join(out)


@pytest.mark.parametrize(
    "pieces,expected",
    [
        # 无思维链，正常逐块正文
        (["正文", "内容"], "正文内容"),
        # 单块内完整 think 块，仅保留段外正文
        (["<think>思考</think>正文"], "正文"),
        # think 块跨多块拆分（起始与闭合标签都被切开）
        (["<thi", "nk>思考过", "程</thi", "nk>真正的正文"], "真正的正文"),
        # 只有思考、没有正文
        (["<think>只有思考</think>"], ""),
        # 正文含裸 < 符号，不能被误判为 think 起始
        (["a < b 是数学", "表达式"], "a < b 是数学表达式"),
        # 异常截断：出现 <think 但流提前结束，思考内容不应泄漏
        (["正常正文", "<think>被截断的思考"], "正常正文"),
    ],
)
async def test_generate_stream_strips_inline_think(pieces, expected):
    assert await _collect_stream(pieces) == expected
