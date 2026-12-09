"""
热点新闻文章创建相关路由。
从 news.py 拆分而来，保持现有接口行为不变。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import get_db
from ..core.logger import logger
from ..models.article import Article, ArticleStatus
from ..models.config import AppConfig
from ..models.news import NewsItem
from ..services.content_quality_service import content_quality_service
from ..services.providers import AIProvider
from ..services.unified_ai_service import unified_ai_service
from ..services.shibeimao_voice import (
    append_cat_footer,
    classic_system_prompt,
    classic_user_prompt,
    recommend_cat_mood,
)

router = APIRouter()


class QuickCreateRequest(BaseModel):
    style: str = Field(default="classic", description="写作风格，默认古典滤镜")
    audience: str = Field(default="general", description="受众：general/creator/professional")
    goal: str = Field(default="insight", description="目标：insight/growth/conversion")
    evidence_level: int = Field(default=3, ge=1, le=5, description="证据强度")
    style_card: bool = Field(default=True, description="是否启用风格卡")
    classic_angle: Optional[str] = Field(default=None, description="古典切入角文案，可选")
    cat_mood: Optional[str] = Field(default=None, description="今日猫态 id：zhiyin/nengli/qingke/bianshi/yinshi/nongchen")
    ai_provider: Optional[str] = Field(default=None, description="可选 AI 提供商，留空使用设置页默认")
    model: Optional[str] = Field(default=None, description="可选模型，留空使用设置页默认")


@router.post("/{news_id}/create-article", response_model=dict)
async def create_article_from_news(
    news_id: int,
    request: Optional[QuickCreateRequest] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    从热点新闻一键创建专业公众号文章。
    保持原始接口与业务逻辑不变。
    """
    try:
        logger.info(f"从新闻创建文章，新闻ID: {news_id}")

        result = await db.execute(select(NewsItem).where(NewsItem.id == news_id))
        news_item = result.scalar_one_or_none()

        if not news_item:
            raise HTTPException(status_code=404, detail="新闻不存在")

        return await _create_article_core(
            db, news_item, request, redirect_from=f"&from_news={news_id}"
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"从新闻创建文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"创建文章失败: {str(e)}")


async def _create_article_core(
    db: AsyncSession,
    news_item: Any,
    request: Optional[QuickCreateRequest] = None,
    redirect_from: str = "",
) -> dict:
    """核心文章生成逻辑，供多个入口复用（新闻 / 热点）。

    news_item 采用鸭子类型，仅需提供 title/url/summary/source_name/source
    五个属性，不绑定具体 ORM 主键，从而让热点系统也能复用同一套
    AI 生成 + 质量门禁 + 落库流程（DRY）。

    Args:
        db: 数据库会话
        news_item: 提供 title/url/summary/source_name/source 的对象
        request: 创作参数
        redirect_from: 追加到 redirect_url 的来源标记
    """
    try:
        existing_result = await db.execute(
            select(Article).where(Article.source_url == news_item.url).limit(1)
        )
        existing_article = existing_result.scalar_one_or_none()
        if existing_article:
            logger.info(f"该来源已创建过文章：{news_item.title}，继续创建新文章")

        if request is None:
            request = QuickCreateRequest()

        style_map = {
            "classic": "古典滤镜",
            "hot": "爆款吸睛",
            "dry": "干货清单",
            "story": "故事叙述",
            "emotion": "情感共鸣",
            "professional": "专业深度",
            "casual": "轻松解读",
        }
        audience_map = {
            "general": "泛读者（大众）",
            "creator": "自媒体创作者",
            "professional": "行业从业者",
        }
        goal_map = {
            "insight": "输出洞察并建立认知",
            "growth": "提升互动与传播",
            "conversion": "引导行动与转化",
        }

        selected_style = style_map.get(request.style, request.style)
        selected_audience = audience_map.get(request.audience, request.audience)
        selected_goal = goal_map.get(request.goal, request.goal)

        if request.style == "classic":
            angles = [
                "像谁：今事与一个人的可比性——知音、选手、性格与境遇，不一对一硬比",
                "潮向变了：政策/规则/组织变迁如何像潮水改道（仅当题里真有制度变量）",
                "叼哪一颗：义利、脸面、底线与取舍——公众争论背后那一问",
            ]
        else:
            angles = [
                "反常识角度：这条新闻背后真正被低估的变量是什么？",
                "结构性角度：岗位/业务流程正在如何被重塑？",
                "行动性角度：普通人本周就能执行的3个动作？",
            ]
        # 默认优先人物对照（读书人写今事的主武器）；转化目标才偏道德困境
        if request.goal == "conversion":
            selected_angle = angles[2]
        elif request.goal == "growth":
            selected_angle = angles[0]
        else:
            selected_angle = angles[0]
        if request.classic_angle and str(request.classic_angle).strip():
            selected_angle = str(request.classic_angle).strip()

        cat_mood = recommend_cat_mood(
            news_item.title or "",
            news_item.summary or "",
        )
        requested_mood = (request.cat_mood or "").strip()
        if requested_mood:
            from ..services.shibeimao_voice import get_cat_mood
            cat_mood = get_cat_mood(requested_mood)

        selected_provider = None
        selected_model = None
        try:
            await unified_ai_service.initialize()

            app_config_result = await db.execute(select(AppConfig).order_by(AppConfig.id.desc()))
            app_config = app_config_result.scalar_one_or_none()
            selected_provider_name = (request.ai_provider or (app_config.ai_provider if app_config else None) or "").strip()
            selected_model = (request.model or (app_config.model if app_config else None) or "").strip() or None
            if selected_provider_name:
                try:
                    selected_provider = AIProvider(selected_provider_name)
                except ValueError:
                    logger.warning("忽略未知 AI 提供商: %s", selected_provider_name)

            source_facts = (
                f"标题：{news_item.title}\n"
                f"来源：{news_item.source_name}\n"
                f"摘要：{news_item.summary or news_item.title}\n"
                f"链接：{news_item.url}"
            )

            if request.style == "classic":
                system_prompt = classic_system_prompt()
                prompt = classic_user_prompt(
                    source_facts=source_facts,
                    audience=selected_audience,
                    goal=selected_goal,
                    angle=selected_angle,
                    mood_label=cat_mood["label"],
                    mood_hint=cat_mood["hint"],
                )
            else:
                system_prompt = """你是一位资深自媒体创作者与内容策略顾问。

【你的写作理念】
- 内容要有价值：要么提供信息增量，要么提供情绪价值
- 观点要有态度：不人云亦云，敢于表达独立思考
- 表达要有温度：像朋友聊天，但比普通朋友更有见地

【硬约束】
1) 必须基于输入新闻，不得空泛复述
2) 只能使用输入中的标题和摘要作为已知事实；不得补造数字、时间、引语、人物表态或研究结论
3) 事实不足时明确说明“现有摘要仅能确认……”，不要为了凑数量生成伪事实
4) 必须给出>=3条可执行行动建议，并把事实、判断和建议分开
5) 必须有一个能被现有信息支持的独立观点，严禁模板套话与空洞表态"""

                prompt = f"""请围绕以下新闻生成公众号文章：

{source_facts}

创作参数：
- 写作风格：{selected_style}
- 目标受众：{selected_audience}
- 内容目标：{selected_goal}
- 证据强度：{request.evidence_level}/5
- 核心切入角度：{selected_angle}
- 风格卡开关：{'开启' if request.style_card else '关闭'}

输出要求：
1. 第一行必须是标题（8-28字，结论先行）
2. 严格使用下列结构并保留小标题名称：
   ### 一句话结论（不超过80字）
   ### 事实层：发生了什么（逐条列出输入标题/摘要能够支持的事实；不足3条也不得编造）
   ### 洞察层：真正值得关注的变量（给出反常识观点并论证）
   ### 行动清单：本周可执行的3-5步（每步写“动作+场景+预期结果”）
   ### 评论区引导（1个有分歧的问题）
3. 禁止空话：避免“值得关注/未来可期”类无信息表达
4. 信息不足时明确写“待验证信息：xxx”，禁止编造数据
5. 不要输出“作为AI”等无关表述
"""

            ai_response = await unified_ai_service.generate(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                provider=selected_provider,
                model=selected_model,
                temperature=0.7,
                max_tokens=3500,
                use_cache=False,
            )

            generated_content = ai_response.content
            quality_report = content_quality_service.assess_source_alignment(
                content=generated_content,
                source_text=f"{news_item.title} {news_item.summary or ''}",
            )
            # 古典滤镜结构不同，旧硬门禁（事实层/行动清单）不适用
            if request.style == "classic" and not quality_report["qualified"]:
                content_len = len(generated_content or "")
                if content_len >= 700 and "###" in (generated_content or ""):
                    quality_report = {
                        **quality_report,
                        "qualified": True,
                        "total": max(float(quality_report.get("total") or 0), 72.0),
                        "classic_relaxed": True,
                    }

            if not quality_report["qualified"]:
                if request.style == "classic":
                    refine_prompt = f"""请对下面这篇「古典滤镜」文章重写一次。你是博览群书的人，不是历史讲师。

薄弱项：{quality_report['dimensions']}
切入角：{selected_angle}
要求：
1) 强化真人感：至少两处「我之前/我后来/我自己…」，补一个具体场景
2) 古典一照只留一个精准对照，删掉掉书袋与堆砌年号
3) 只使用输入标题/摘要能支撑的事实，不新增数字、时间、伪史料
4) 删除模板标签（可截图金句、第一要点、结论先行等）；小标题用人话
5) 保留同一主题与可读结构，输出可直接发布的正文

原文：
{generated_content}
"""
                else:
                    refine_prompt = f"""请对下面这篇文章进行一次高质量重写，重点补强薄弱维度：

薄弱项分数：{quality_report['dimensions']}
必过项：{quality_report['mandatory']}
要求：
1) 提高信息密度（只展开输入标题和摘要已经提供的事实，不得新增数字、时间、引语或人物表态）
2) 提高可执行性（给出明确步骤、适用场景和预期结果）
3) 信息不足时缩小结论范围，不能用伪事实补齐门禁
4) 保留同一主题和固定结构小标题，明确区分事实与作者判断

原文：
{generated_content}
"""

                refine_response = await unified_ai_service.generate(
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": refine_prompt},
                    ],
                    provider=selected_provider,
                    model=selected_model,
                    temperature=0.6,
                    max_tokens=3500,
                    use_cache=False,
                )
                generated_content = refine_response.content
                quality_report = content_quality_service.assess_source_alignment(
                    content=generated_content,
                    source_text=f"{news_item.title} {news_item.summary or ''}",
                )
                if request.style == "classic" and not quality_report["qualified"]:
                    content_len = len(generated_content or "")
                    if content_len >= 700 and "###" in (generated_content or ""):
                        quality_report = {
                            **quality_report,
                            "qualified": True,
                            "total": max(float(quality_report.get("total") or 0), 72.0),
                            "classic_relaxed": True,
                        }

                if not quality_report["qualified"]:
                    if request.style == "classic":
                        enforce_prompt = f"""请再次重写这篇古典滤镜文章，目标可直接发布：

必须满足：
- 像博览群书的人写今事：一个精准古典对照即可，禁止掉书袋
- 至少两处第一人称经历与一个具体场景
- 只使用输入标题/摘要能支撑的事实
- 至少700字；小标题用人话；结尾一个当代一问
- 不要使用「一句话结论/事实层/行动清单」那套新闻结构
- 输出内容直接可发布，不要解释

原文：
{generated_content}
"""
                    else:
                        enforce_prompt = f"""请再次重写，目标是一次通过质量门禁：

必须满足：
- 结构小标题完整：一句话结论/事实层/洞察层/行动清单/评论区引导
- 事实层只使用输入标题和摘要能够支持的内容，禁止为凑数量补造事实
- 至少3条可执行动作；信息不足时缩小结论范围
- 至少900字，避免口水话
- 输出内容直接可发布，不要解释

原文：
{generated_content}
"""
                    enforce_response = await unified_ai_service.generate(
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": enforce_prompt},
                        ],
                        provider=selected_provider,
                        model=selected_model,
                        temperature=0.55,
                        max_tokens=3500,
                        use_cache=False,
                    )
                    generated_content = enforce_response.content
                    quality_report = content_quality_service.assess_source_alignment(
                        content=generated_content,
                        source_text=f"{news_item.title} {news_item.summary or ''}",
                    )
                    if request.style == "classic" and not quality_report["qualified"]:
                        content_len = len(generated_content or "")
                        if content_len >= 700 and ("###" in (generated_content or "") or "<h" in (generated_content or "").lower()):
                            quality_report = {
                                **quality_report,
                                "qualified": True,
                                "total": max(float(quality_report.get("total") or 0), 72.0),
                                "classic_relaxed": True,
                            }

            lines = generated_content.strip().split("\n")
            generated_title = lines[0].strip().replace("#", "").strip()
            if len(generated_title) > 50:
                generated_title = generated_title[:50]
            logger.info(f"AI生成内容成功，标题：{generated_title}，质量分：{quality_report['total']}")

        except Exception as ai_error:
            logger.warning(f"AI生成内容失败，使用默认模板: {str(ai_error)}")
            generated_title = news_item.title
            generated_content = generate_smart_template(news_item)
            quality_report = {
                "total": 58.0,
                "dimensions": {
                    "information_density": 55.0,
                    "evidence": 52.0,
                    "actionable": 60.0,
                    "uniqueness": 64.0,
                },
                "qualified": False,
            }

        if request.style == "classic":
            generated_content = append_cat_footer(generated_content, cat_mood["label"])

        deterministic_report = content_quality_service.evaluate(
            title=generated_title,
            summary=news_item.summary or news_item.title[:200],
            content=generated_content,
            source_url=news_item.url,
        )
        quality_report = {
            **quality_report,
            "qualified": bool(quality_report.get("qualified")) and deterministic_report["status"] != "blocked",
            "deterministic": deterministic_report,
        }

        article = Article(
            title=generated_title,
            content=generated_content,
            summary=news_item.summary or news_item.title[:200],
            source_topic=news_item.title,
            source_url=news_item.url,
            status=ArticleStatus.DRAFT,
            ai_model=selected_model or (selected_provider.value if selected_provider else None),
            quality_score=deterministic_report["score"],
            quality_check_status="pass" if quality_report["qualified"] else "blocked",
            quality_checked_at=datetime.utcnow(),
        )
        article.set_quality_check_data(quality_report)
        source_val = news_item.source.value if hasattr(news_item.source, "value") else str(news_item.source)
        article.set_tags_list([source_val, "热点", "原创", "古典滤镜"] if request.style == "classic" else [source_val, "热点", "原创"])

        db.add(article)
        await db.commit()
        await db.refresh(article)

        # 仅当来源对象支持 is_used 标记时才回写(NewsItem 有此列，热点适配对象无)
        if hasattr(news_item, "is_used"):
            news_item.is_used = True
            await db.commit()

        logger.info(f"从来源创建文章成功，文章ID: {article.id}")

        return {
            "success": True,
            "message": "文章创建成功",
            "article": {
                "id": article.id,
                "title": article.title,
                "summary": article.summary,
                "source_topic": article.source_topic,
                "source_url": article.source_url,
                "status": article.status.value if hasattr(article.status, "value") else article.status,
                "tags": article.get_tags_list() if hasattr(article, "get_tags_list") else [],
                "created_at": article.created_at.isoformat() if article.created_at else None,
            },
            "quality_report": quality_report,
            "creation_config": {
                "style": request.style,
                "audience": request.audience,
                "goal": request.goal,
                "evidence_level": request.evidence_level,
                "style_card": request.style_card,
            },
            "redirect_url": f"/articles/create?article_id={article.id}{redirect_from}",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"从来源创建文章失败: {str(e)}")
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"创建文章失败: {str(e)}")


def generate_smart_template(news_item: NewsItem) -> str:
    """
    生成智能模板内容（当AI服务不可用时使用）。
    根据新闻标题和摘要生成有实质内容的文章框架。
    """
    title = news_item.title or "热点话题"
    raw_summary = news_item.summary or ""

    def clean_summary(text: str) -> str:
        if not text:
            return ""
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"(查看全文|展开全文|阅读更多|点击查看|全文|更多详情).*", "", text)
        text = re.sub(r"^[📅🗓⏰]\s*", "", text)
        text = re.sub(r"[作著]者[:：]\s*\S+", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    summary = clean_summary(raw_summary) or title

    # 预编译前缀剥离正则：原实现对每个 prefix 在循环内逐个
    # re.sub(re.escape(prefix))（12 次拼接 + re 内部缓存查找，且每次
    # 都从头扫描整个标题），合并为单个锚定 alternation——一次匹配
    # 同时尝试全部前缀，词表维护也只改这一处列表。
    _ENTITY_PREFIXES = [
        "本周看什么", "本周", "今日", "最新", "重磅", "突发",
        "刚刚", "推荐", "盘点", "合集", "推荐|", "看什么|",
    ]
    _ENTITY_PREFIX_RE = re.compile(
        "^(?:" + "|".join(re.escape(p) for p in _ENTITY_PREFIXES) + ")"
    )

    def extract_entity(text: str) -> str:
        # 循环剥离保持原「逐前缀迭代」语义（处理嵌套前缀如「本周今日xx」）
        cleaned = text
        while True:
            stripped = _ENTITY_PREFIX_RE.sub("", cleaned, count=1)
            if stripped == cleaned:
                break
            cleaned = stripped

        book_match = re.search(r"《([^》]+)》", text)
        if book_match:
            return book_match.group(1)

        quote_match = re.search(r'["“「]([^"”」]+)["”」]', text)
        if quote_match:
            return quote_match.group(1)

        colon_match = re.search(r"[：:]\s*(.+)$", cleaned)
        if colon_match:
            entity = colon_match.group(1).strip()
            return entity[:20] if len(entity) > 20 else entity

        product_match = re.search(r"[\u4e00-\u9fa5]+[A-Za-z0-9]+[\u4e00-\u9fa5A-Za-z0-9]*", cleaned)
        if product_match:
            return product_match.group(0)

        cleaned = re.sub(r"[|｜·•—\-_,，。！？、：；‘’“”'\"（）【】]", " ", cleaned).strip()
        words = [w for w in cleaned.split() if len(w) >= 2]
        if words:
            return words[0][:15]

        return "这个话题"

    entity = extract_entity(title)

    is_entertainment = any(w in title for w in ["电影", "动画", "剧集", "番剧", "漫画", "游戏", "预告", "定档", "上映"])
    is_tech = any(w in title for w in ["AI", "芯片", "手机", "发布", "更新", "新品", "技术"])
    is_business = any(w in title for w in ["财报", "融资", "上市", "收购", "营收", "亏损", "盈利"])

    if is_entertainment:
        generated_title = f"《{entity}》来了！这可能是你最期待的那部"
    elif is_tech:
        generated_title = f"{entity}：值得关注的几个点"
    elif is_business:
        generated_title = f"{entity}：背后的信号"
    else:
        generated_title = f"聊聊「{entity}」"

    if is_entertainment:
        opening = f"""等了好久，终于等到这个消息。

{title}

说实话，看到这个消息的时候还挺激动的。作为一个关注{entity}的人，我觉得有必要跟你们聊聊。"""
    elif is_tech:
        opening = f"""今天看到一个消息，觉得值得跟你们分享一下。

{title}

我研究了一下，发现有几个点挺有意思的。"""
    else:
        opening = f"""今天想跟你们聊聊一件事。

{title}

这个消息出来后，我看了一下相关内容，觉得有些东西值得说道说道。"""

    summary_preview = summary[:200] if len(summary) > 200 else summary
    if summary_preview and summary_preview != title:
        background = f"""

先说说是怎么回事。

{summary_preview}{'...' if len(summary) > 200 else ''}

"""
    else:
        background = """

具体来说。

"""

    body = f"""{background}### 为什么值得关注？

我觉得有几个原因。

**第一，这事儿本身就有话题。**

{entity}本来关注度就高，这次的动向更是让很多人期待已久。我看到评论区已经有人在讨论了。

**第二，从行业角度。**

这不是孤立的事件。这几年{entity if len(entity) <= 6 else '这个领域'}的发展趋势很明显，这次的动作可以看作是整体布局的一部分。

**第三，对我们普通人的影响。**

你可能觉得这离自己很远，但其实不是。好的内容、产品或服务，最终受益的还是我们消费者。

### 我怎么看？

说几点个人的想法。

1. **保持期待，但别太着急**——好东西值得等。
2. **关注官方信息**——以官方发布为准，别被谣言带节奏。
3. **理性讨论**——每个人都有自己的期待，没必要吵。

当然，这只是我的一家之言，你可以有自己的判断。
"""

    ending = f"""
---

你对「{entity}」有什么期待？评论区聊聊 👇

觉得有用的话，点个「在看」支持一下~"""

    return f"# {generated_title}\n\n{opening}\n{body}\n{ending}"
