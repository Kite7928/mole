"""
文章生成相关的 ARQ 任务。

任务函数签名:
    async def generate_article(ctx: dict, topic: str, title: Optional[str], style: str) -> dict

进度上报:
- ARQ 无内置的 progress 字段,通过 Redis 键 `arq:progress:{job_id}` 存储可选进度
- 前端轮询 /api/ai-stream/tasks/{task_id} 时通过 job.info() + progress key 合并读取
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ...core.logger import logger


async def _update_progress(ctx: Dict[str, Any], progress: int, message: str = "") -> None:
    """将进度写入 Redis,供前端查询时读取。

    键格式: arq:progress:<job_id>
    TTL: 与 keep_result 一致(1 小时),避免残留。
    """
    redis = ctx.get("redis")
    job_id = ctx.get("job_id")
    if not redis or not job_id:
        return
    try:
        await redis.hset(
            f"arq:progress:{job_id}",
            mapping={"progress": progress, "message": message},
        )
        await redis.expire(f"arq:progress:{job_id}", 3600)
    except Exception as e:  # noqa: BLE001
        logger.debug("写入任务进度失败 job_id=%s: %s", job_id, e)


async def generate_article(
    ctx: Dict[str, Any],
    topic: str,
    title: Optional[str] = None,
    style: str = "professional",
) -> Dict[str, Any]:
    """生成公众号文章。

    步骤:
    1. 若未提供标题,先生成标题
    2. 生成正文
    3. 后处理

    Returns:
        {topic, title, content, status, word_count}
    """
    from ..unified_ai_service import unified_ai_service
    from ..content_quality_service import content_quality_service
    from ..topic_article import (
        build_topic_article_messages,
        build_topic_refine_messages,
        should_refine_for_quality,
    )

    result: Dict[str, Any] = {
        "topic": topic,
        "title": title,
        "content": "",
        "status": "generating",
    }

    try:
        await _update_progress(ctx, 30, "正在撰写正文...")

        # 与"新闻一键成文"主链路统一：强提示词 + 结构化输出，避免 topic 路径低质
        messages = build_topic_article_messages(topic, title, style)
        response = await unified_ai_service.generate(messages, max_tokens=4000)
        generated_content = response.content

        # 未提供标题时，正文首行即标题；抽出后作为文章标题
        if not title:
            first_line = generated_content.strip().split("\n", 1)[0]
            title = first_line.replace("#", "").strip()[:50] or topic
            result["title"] = title

        await _update_progress(ctx, 70, "正在校验内容质量...")

        # 质量门禁：非流式路径可在输出后重写一次（含真人感不足）
        quality = content_quality_service.evaluate(
            title=title,
            summary=content_quality_service.build_summary(generated_content),
            content=generated_content,
        )
        if should_refine_for_quality(quality):
            await _update_progress(ctx, 85, "真人感/质量不足，正在重写...")
            refine_messages = build_topic_refine_messages(
                topic, title, style, generated_content,
                quality.get("blocking_issues") or [],
                quality.get("warnings") or [],
            )
            refine_response = await unified_ai_service.generate(refine_messages, max_tokens=4000)
            generated_content = refine_response.content
            quality = content_quality_service.evaluate(
                title=title,
                summary=content_quality_service.build_summary(generated_content),
                content=generated_content,
            )
            quality["refined_once"] = True
        else:
            quality["refined_once"] = False

        result["content"] = generated_content
        result["quality"] = quality

        await _update_progress(ctx, 90, "正在优化内容...")

        result["status"] = "completed"
        result["word_count"] = len(generated_content)

        await _update_progress(ctx, 100, "生成完成")
        return result

    except Exception as e:
        result["status"] = "failed"
        result["error"] = str(e)
        logger.exception("生成文章任务失败: topic=%s", topic)
        raise


# 任务名标记:供 task_queue.submit(func=...) 兼容路径识别注册名
generate_article._task_name_ = "generate_article"  # type: ignore[attr-defined]
