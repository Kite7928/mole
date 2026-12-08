"""
文章配图服务
支持批量生成封面图和段落配图
"""
import asyncio
import re
from typing import Dict, List, Optional, Any

from bs4 import BeautifulSoup
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete
from datetime import datetime

from ..models.article import Article
from ..core.logger import logger
from .image_provider_manager import image_provider_manager
from .prompt_templates import (
    PromptTemplate,
    ImageStyle,
    analyze_and_build_prompts,
    get_cover_prompt
)


class ArticleImageService:
    """文章配图服务"""

    def __init__(self):
        # Pollinations 免费层极易 429。批量配图必须串行，避免 4 张图同时打爆主图源。
        self.max_concurrent = 1

    async def _rewrite_prompts_to_english(self, prompts: List[Dict[str, Any]]) -> None:
        """把中文模板提示词批量改写成 flux 友好的英文场景描述（原地更新）。

        扩散模型（Pollinations/flux、SDXL）对英文的理解远好于中文，中文模板直接出图
        会泛化、廉价。这里用一次 LLM 调用把所有配图的画面意图改写成具体的英文摄影/插画
        描述，显著提升出图质量。

        设计要点：
        - 单次调用覆盖全部配图，避免触发上游 5 次/分钟限速
        - 任何异常都静默回退到原中文提示词，绝不阻断出图主流程
        - 只描述期望画面，不写否定项（否定项由 provider 的 positive_only 逻辑处理）
        """
        if not prompts:
            return

        # 延迟导入，避免与 unified_ai_service 形成循环依赖
        from .unified_ai_service import unified_ai_service, AIProviderError

        # 用主体/场景/风格拼一个精简的输入清单，降低 token 消耗
        items: List[str] = []
        for index, item in enumerate(prompts):
            subject = (item.get("paragraph_title") or "").strip()
            raw = (item.get("prompt") or "").strip()
            scene = PromptTemplate._clean_text(raw)[:200]
            position = item.get("suggested_position", f"image_{index}")
            label = "cover" if position == "cover" else "paragraph"
            head = f"[{index}] type={label}"
            if subject:
                head += f" subject={subject}"
            items.append(f"{head}\n{scene}")

        joined = "\n\n".join(items)
        system_prompt = (
            "You are a world-class editorial art director and Flux/SDXL prompt engineer. "
            "Rewrite each Chinese editorial image brief into ONE premium English image prompt. "
            "Structure every prompt in this order: subject + action, composition, exact color palette, medium/texture, lighting, mood. "
            "Composition discipline: ONE clear focal subject; for flat illustration/poster styles use generous negative space, symbolic objects or silhouettes over detailed faces; for photography styles use documentary framing with a human judgment moment. "
            "Color discipline: name 2-5 EXACT colors (e.g. 'ink black, rice white, cinnabar red') instead of vague 'colorful'; mid-saturation environment with one high-saturation focal color. "
            "Texture discipline: anchor the medium concretely - photographic grain for photography, rice-paper texture / halftone dots / ink-wash gradients for Chinese or illustration styles. "
            "Prefer documentary photography, cinematic realism, sophisticated magazine visuals and human storytelling. "
            "Avoid stock-photo feeling, generic AI art, plastic 3D characters, over-designed concept art and neon cyberpunk aesthetics unless explicitly required. "
            "Maintain visual consistency across images from the same article through palette, lighting direction and lens language. "
            "CRITICAL - EMOTION HOOK PRESERVATION: the Chinese brief contains an 情绪钩子 (emotion hook) and/or 悬念感 (suspense/open-loop composition) section. "
            "These are the single most important conversion elements. You MUST translate them into concrete, vivid English scene details "
            "(specific micro-expressions, unfinished actions, glances toward camera, half-open doors, reaching hands) "
            "and place them prominently in the prompt. NEVER dilute, generalize or drop them - a neutral restatement is a failure. "
            "CRITICAL - CONTEXT ACCURACY: if the title uses historical metaphors (like 签判/magistrate, 状元/top scholar, 举人/candidate) "
            "to describe modern situations, generate ONLY modern scenes - office workers, contemporary clothing, "
            "modern settings (office, cafe, apartment). BUT if the article is genuinely about traditional culture or "
            "intangible heritage (非遗, 戏曲, 书法, 水墨, 传承人, 手艺...), traditional costume, stage, instruments, tools and "
            "architecture ARE the subject - keep them and render them as contemporary museum-grade imagery, "
            "avoiding costume-studio cliche and tourist-brochure kitsch. "
            "Rules: describe subject, action, setting, lighting, composition and medium "
            "(editorial photography or restrained illustration); keep it under 60 words; "
            "no text/letters/watermark/logo mentions; no negations; no quotes. "
            "Return ONLY a JSON array of strings, one per input item, in the same order."
        )
        user_prompt = (
            f"Rewrite the following {len(items)} image briefs into English diffusion prompts.\n\n"
            f"{joined}\n\n"
            'Output format: ["prompt 0", "prompt 1", ...]'
        )

        try:
            response = await unified_ai_service.generate(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.5,
                max_tokens=1200,
                use_cache=True,
            )
        except (AIProviderError, Exception) as error:  # noqa: BLE001
            logger.warning("配图提示词英文化失败，回退中文模板: %s", type(error).__name__)
            return

        english_prompts = self._parse_english_prompts(response.content, len(prompts))
        if not english_prompts:
            logger.warning("配图提示词英文化返回无法解析，回退中文模板")
            return

        rewritten = 0
        for item, english in zip(prompts, english_prompts):
            english = (english or "").strip()
            if len(english) < 8:
                continue
            # 保留中文原文用于排障，正式出图使用英文
            item["prompt_zh"] = item.get("prompt")
            item["prompt"] = english
            # 英文提示词已自带画风，清空通义风格标签避免污染 flux
            item["tongyi_style"] = None
            rewritten += 1

        logger.info("配图提示词英文化完成，%s/%s 条改写成功", rewritten, len(prompts))

    @staticmethod
    def _parse_english_prompts(content: str, expected: int) -> List[str]:
        """从 LLM 响应中解析英文提示词数组，兼容裸 JSON 与代码块包裹。"""
        import json

        text = (content or "").strip()
        if not text:
            return []

        # 优先提取 JSON 数组片段
        match = re.search(r"\[.*\]", text, flags=re.DOTALL)
        candidate = match.group(0) if match else text
        try:
            data = json.loads(candidate)
        except (ValueError, json.JSONDecodeError):
            return []

        if not isinstance(data, list):
            return []
        result = [str(entry).strip() for entry in data]
        # 数量不足时用空串补齐，多出时截断，保证与输入一一对应
        if len(result) < expected:
            result.extend([""] * (expected - len(result)))
        return result[:expected]

    @staticmethod
    def _pick_even_indices(total: int, count: int) -> List[int]:
        """在 [0, total) 中均匀挑选 count 个索引。"""
        if total <= 0 or count <= 0:
            return []

        if count >= total:
            return list(range(total))

        if count == 1:
            return [total // 2]

        step = (total - 1) / (count - 1)
        selected: List[int] = []

        for i in range(count):
            candidate = round(i * step)

            if selected and candidate <= selected[-1]:
                candidate = selected[-1] + 1

            max_allowed = total - (count - len(selected))
            if candidate > max_allowed:
                candidate = max_allowed

            selected.append(candidate)

        return selected
    
    async def generate_article_images(
        self,
        db: AsyncSession,
        article_id: int,
        style: str = "professional",
        max_images: int = 5,
        language: str = "zh",
        auto_insert: bool = True,
        provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        为文章批量生成配图
        
        Args:
            db: 数据库会话
            article_id: 文章ID
            style: 图片风格
            max_images: 最多生成图片数
            language: 语言
            auto_insert: 是否自动插入到文章内容中
            
        Returns:
            生成结果
        """
        # 获取文章
        result = await db.execute(
            select(Article).where(Article.id == article_id)
        )
        article = result.scalar_one_or_none()
        
        if not article:
            return {"success": False, "error": "文章不存在"}
        
        try:
            # 1. 分析文章并构建所有 prompts
            prompts = analyze_and_build_prompts(
                title=article.title,
                content=article.content or "",
                summary=article.summary,
                style=style,
                max_images=max_images,
                language=language,
                provider=provider or "auto",
            )
            if getattr(article, "cover_image_url", None):
                prompts = [item for item in prompts if item.get("suggested_position") != "cover"]

            # 把中文模板提示词批量改写成 flux 友好的英文，失败自动回退（不阻断出图）
            await self._rewrite_prompts_to_english(prompts)

            logger.info(f"文章《{article.title}》计划生成 {len(prompts)} 张配图")
            
            # 2. 串行生成（控制并发=1），图片之间留间隔，避免免费图源 429
            generated_images = []
            semaphore = asyncio.Semaphore(self.max_concurrent)
            
            async def generate_with_limit(prompt_data: Dict, index: int) -> Dict:
                async with semaphore:
                    if index > 0:
                        await asyncio.sleep(2.0)
                    return await self._generate_single_image(
                        db, article_id, prompt_data, language, provider
                    )

            results = []
            for i, prompt_data in enumerate(prompts):
                try:
                    results.append(await generate_with_limit(prompt_data, i))
                except Exception as exc:
                    results.append(exc)
            
            # 3. 处理结果
            success_count = 0
            failed_count = 0
            
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(f"图片生成失败: {result}")
                    failed_count += 1
                    generated_images.append({
                        "position": prompts[i].get("suggested_position"),
                        "success": False,
                        "error": str(result)
                    })
                elif result.get("success"):
                    success_count += 1
                    generated_images.append(result)
                else:
                    failed_count += 1
                    generated_images.append(result)
            
            # 4. 如果需要，自动插入到文章内容
            if auto_insert and success_count > 0:
                await self._insert_images_into_content(db, article, generated_images)

            error_message = None
            if success_count <= 0:
                reasons = [
                    str(item.get("error")).strip()
                    for item in generated_images
                    if item.get("error")
                ]
                # 去重并保留顺序
                unique_reasons = list(dict.fromkeys(reasons))
                error_message = "；".join(unique_reasons[:3]) if unique_reasons else "未生成有效配图"
                if getattr(image_provider_manager, "last_generate_error", None):
                    manager_error = str(image_provider_manager.last_generate_error).strip()
                    if manager_error and manager_error not in error_message:
                        error_message = f"{error_message}；{manager_error}" if error_message != "未生成有效配图" else manager_error
            
            return {
                "success": success_count > 0,
                "article_id": article_id,
                "total": len(prompts),
                "success_count": success_count,
                "failed_count": failed_count,
                "images": generated_images,
                "error": error_message,
            }
            
        except Exception as e:
            logger.error(f"批量生成配图失败: {e}")
            return {
                "success": False,
                "article_id": article_id,
                "total": 0,
                "success_count": 0,
                "failed_count": 0,
                "images": [],
                "error": str(e),
            }
    
    async def _generate_single_image(
        self,
        db: AsyncSession,
        article_id: int,
        prompt_data: Dict[str, Any],
        language: str = "zh",
        provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        生成单张图片
        
        Args:
            db: 数据库会话
            article_id: 文章ID
            prompt_data: Prompt 数据
            language: 语言
            
        Returns:
            生成结果
        """
        try:
            position = prompt_data.get("suggested_position", "unknown")
            prompt = prompt_data.get("prompt", "")
            style = prompt_data.get("style", "professional")
            tongyi_style = prompt_data.get("tongyi_style") or style or "<auto>"
            
            logger.info(f"生成 {position} 图片: {prompt[:50]}...")
            
            # 使用 image_provider_manager 生成图片。
            # raw_prompt 避免 generate_cover 再包一层长模板；style 优先通义风格枚举。
            # 尺寸按位置区分：封面用 2.35:1（900x383）匹配公众号信息流大图的
            # 展示裁切比例，避免 1.8:1 源图被上下各裁掉约 11% 导致主体/表情
            # 被切；正文配图维持 1.8:1（900x500）。
            is_cover = position == "cover"
            image_path = await image_provider_manager.generate_cover(
                db=db,
                title=prompt_data.get("paragraph_title") or prompt[:80],
                raw_prompt=prompt,
                provider_type=provider,
                style=tongyi_style,
                width=900,
                height=383 if is_cover else 500,
                # 封面关闭 Pollinations 服务端 enhance 二次扩写：它会不受控地
                # 改写我们精心设计的情绪钩子/悬念构图，稀释点击转化要素；
                # 段落配图保留 enhance 提升泛化质量。
                enhance=not is_cover,
                negative_prompt="text, letters, watermark, logo, QR code, UI, poster layout, collage, infographic, flyer, stock photo, cheap advertising image, plastic 3d character, excessive neon, oversaturated colors, low quality, blurry, deformed hands, duplicated limbs, extra fingers, distorted face",
            )
            
            if not image_path:
                detail = getattr(image_provider_manager, "last_generate_error", None) or "图片生成失败"
                return {
                    "position": position,
                    "success": False,
                    "error": detail
                }
            
            # 转换为 URL 路径
            image_url = image_path.replace("\\", "/").split("/")[-1]
            image_url = f"uploads/{image_url}"
            
            return {
                "position": position,
                "success": True,
                "url": image_url,
                "prompt": prompt,
                "style": style,
                "paragraph_title": prompt_data.get("paragraph_title"),
                "provider": provider,
                "type": "cover" if position == "cover" else "paragraph"
            }
            
        except Exception as e:
            logger.error(f"生成图片失败: {e}")
            return {
                "position": prompt_data.get("suggested_position", "unknown"),
                "success": False,
                "error": str(e)
            }
    
    async def _insert_images_into_content(
        self,
        db: AsyncSession,
        article: Article,
        images: List[Dict[str, Any]]
    ):
        """
        将生成的图片插入到文章内容中
        
        Args:
            db: 数据库会话
            article: 文章对象
            images: 生成的图片列表
        """
        content = article.content or ""
        
        # 按位置排序图片
        cover_image = None
        paragraph_images = []
        
        for img in images:
            if not img.get("success"):
                continue
            if img["position"] == "cover":
                cover_image = img
            else:
                paragraph_images.append(img)
        
        # 更新封面图
        if cover_image:
            article.cover_image_url = cover_image["url"]
        
        # 插入段落配图
        if paragraph_images and content:
            new_content = self._insert_paragraph_images(content, paragraph_images)
            article.content = new_content
        
        await db.commit()
        logger.info(f"已自动插入 {len(images)} 张图片到文章")
    
    def _insert_paragraph_images(
        self,
        content: str,
        images: List[Dict[str, Any]]
    ) -> str:
        """
        在文章内容中插入段落配图
        
        策略：
        1. 在每个 H2 标题后插入一张图片
        2. 如果段落内容较长（>300字），在段落中间也插入图片
        
        Args:
            content: 原始内容（Markdown）
            images: 段落图片列表
            
        Returns:
            插入图片后的内容
        """
        if re.search(r"<(?:h[1-6]|p|section|article)\b", content, flags=re.IGNORECASE):
            return self._insert_html_paragraph_images(content, images)

        lines = content.split("\n")
        new_lines = []
        image_index = 0

        heading_line_indices = [
            idx for idx, line in enumerate(lines)
            if line.startswith("## ") or line.startswith("### ")
        ]

        heading_insert_map: Dict[int, Dict[str, Any]] = {}
        if heading_line_indices:
            heading_pick_count = min(len(images), len(heading_line_indices))
            picked_heading_indices = self._pick_even_indices(len(heading_line_indices), heading_pick_count)

            for i, picked_idx in enumerate(picked_heading_indices):
                heading_line_idx = heading_line_indices[picked_idx]
                heading_insert_map[heading_line_idx] = images[i]

        for line_idx, line in enumerate(lines):
            new_lines.append(line)

            if line_idx in heading_insert_map:
                img = heading_insert_map[line_idx]
                img_markdown = f"\n![段落配图]({img['url']})\n"
                new_lines.append(img_markdown)
                image_index += 1

        merged_content = "\n".join(new_lines)

        # H2 数量不足时，兜底插入到普通段落后，确保正文配图数量达标
        if image_index >= len(images):
            return merged_content

        paragraphs = merged_content.split("\n\n")
        candidate_indices: List[int] = []
        for idx, block in enumerate(paragraphs):
            stripped = block.strip()
            if not stripped:
                continue
            if stripped.startswith("#"):
                continue
            if stripped.startswith("![") or stripped.startswith("<img"):
                continue
            if "![段落配图](" in stripped:
                continue
            candidate_indices.append(idx)

        remaining = len(images) - image_index
        if remaining > 0 and candidate_indices:
            pick_count = min(remaining, len(candidate_indices))
            picked_candidates = self._pick_even_indices(len(candidate_indices), pick_count)

            for picked_idx in picked_candidates:
                if image_index >= len(images):
                    break
                paragraph_idx = candidate_indices[picked_idx]
                img = images[image_index]
                paragraphs[paragraph_idx] = f"{paragraphs[paragraph_idx]}\n\n![段落配图]({img['url']})"
                image_index += 1

        return "\n\n".join(paragraphs)

    def _insert_html_paragraph_images(self, content: str, images: List[Dict[str, Any]]) -> str:
        soup = BeautifulSoup(content, "html.parser")
        headings = soup.find_all(["h2", "h3"])
        unused_images = list(images)

        # 第一阶段：尝试匹配标题与图片
        # 原实现每个标题线性扫 unused_images 找 paragraph_title 匹配，
        # 且每个候选图都要对标题重新做一次 re.sub 归一化：O(h·m) 次
        # 匹配 + O(h·m) 次正则。改为对图片标题归一化一次建索引、
        # 标题归一化一次后 O(1) 查找，整体 O(h + m)。
        # 索引值为「同题图片 FIFO 队列」：原 next(...) 每次取 unused_images
        # 中第一张同题图，两个相同标题会依次消费两张同题图片，队列精确
        # 复刻该语义（含 unused_images.remove 的消耗行为）。
        queue_by_normalized: Dict[str, List[Dict[str, Any]]] = {}
        for image in unused_images:
            normalized_image_title = re.sub(r"\s+", "", str(image.get("paragraph_title") or ""))
            if normalized_image_title:
                queue_by_normalized.setdefault(normalized_image_title, []).append(image)

        for heading in headings:
            normalized_title = re.sub(r"\s+", "", heading.get_text(" ", strip=True))
            queue = queue_by_normalized.get(normalized_title)
            if not queue:
                continue
            matched = queue.pop(0)
            if not queue:
                del queue_by_normalized[normalized_title]
            figure = soup.new_tag("figure")
            figure["class"] = "article-inline-image"
            image_tag = soup.new_tag("img", src=matched["url"], alt=f"{heading.get_text(' ', strip=True)}配图")
            image_tag["style"] = "width:100%;height:auto;display:block;border-radius:8px;"
            figure.append(image_tag)
            heading.insert_after(figure)
            unused_images.remove(matched)

        # 第二阶段：将剩余图片插入到可用的 H2/H3 标题后
        if unused_images and headings:
            available = [heading for heading in headings if not heading.find_next_sibling("figure", class_="article-inline-image")]
            picked = self._pick_even_indices(len(available), min(len(unused_images), len(available)))
            for image, index in zip(unused_images, picked):
                heading = available[index]
                figure = soup.new_tag("figure")
                figure["class"] = "article-inline-image"
                image_tag = soup.new_tag("img", src=image["url"], alt="段落配图")
                image_tag["style"] = "width:100%;height:auto;display:block;border-radius:8px;"
                figure.append(image_tag)
                heading.insert_after(figure)
                unused_images.remove(image)

        # 第三阶段：如果还有剩余图片且没有 H2/H3 标题，插入到段落之间
        if unused_images:
            paragraphs = soup.find_all("p")
            if paragraphs:
                # 在段落之间均匀分布图片
                insert_count = min(len(unused_images), len(paragraphs) - 1)
                if insert_count > 0:
                    picked_indices = self._pick_even_indices(len(paragraphs) - 1, insert_count)
                    for i, picked_idx in enumerate(picked_indices):
                        if i >= len(unused_images):
                            break
                        image = unused_images[i]
                        target_paragraph = paragraphs[picked_idx]
                        figure = soup.new_tag("figure")
                        figure["class"] = "article-inline-image"
                        image_tag = soup.new_tag("img", src=image["url"], alt="段落配图")
                        image_tag["style"] = "width:100%;height:auto;display:block;border-radius:8px;"
                        figure.append(image_tag)
                        target_paragraph.insert_after(figure)

        return str(soup)
    
    def _replace_paragraph_image(self, content: str, ordinal: int, new_url: str) -> tuple[str, bool]:
        """替换正文中第 ordinal 张段落配图的 URL（1-based），返回(新内容, 是否命中)。

        兼容 Markdown 与 HTML 两种正文：
        - Markdown：按出现顺序定位第 ordinal 个 ![...](...) 图片
        - HTML：定位第 ordinal 个 figure.article-inline-image 内的 img

        ordinal <= 0 或超出实际图片数量时返回原文与 False，由调用方决定兜底策略。
        """
        if ordinal <= 0 or not content:
            return content, False

        is_html = bool(re.search(r"<(?:figure|img|p|h[1-6])\b", content, flags=re.IGNORECASE))
        if is_html:
            soup = BeautifulSoup(content, "html.parser")
            figures = soup.select("figure.article-inline-image")
            images = [fig.find("img") for fig in figures if fig.find("img")]
            # 兜底：没有 figure 包裹时退回全部 img
            if not images:
                images = soup.find_all("img")
            if ordinal > len(images):
                return content, False
            target = images[ordinal - 1]
            target["src"] = new_url
            return str(soup), True

        # Markdown：仅替换 URL，保留原有 alt 文本
        matches = list(re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", content))
        if ordinal > len(matches):
            return content, False
        target = matches[ordinal - 1]
        start, end = target.span(1)
        return content[:start] + new_url + content[end:], True

    async def regenerate_single_image(
        self,
        db: AsyncSession,
        article_id: int,
        position: str,
        style: str = "professional",
        language: str = "zh"
    ) -> Dict[str, Any]:
        """
        重新生成单张图片
        
        Args:
            db: 数据库会话
            article_id: 文章ID
            position: 图片位置（cover/paragraph_N）
            style: 风格
            language: 语言
            
        Returns:
            生成结果
        """
        # 获取文章
        result = await db.execute(
            select(Article).where(Article.id == article_id)
        )
        article = result.scalar_one_or_none()
        
        if not article:
            return {"success": False, "error": "文章不存在"}
        
        try:
            # 分析文章结构
            prompts = analyze_and_build_prompts(
                title=article.title,
                content=article.content or "",
                summary=article.summary,
                style=style,
                language=language
            )
            
            # 找到对应位置的 prompt
            target_prompt = None
            for p in prompts:
                if p.get("suggested_position") == position:
                    target_prompt = p
                    break
            
            if not target_prompt:
                return {"success": False, "error": f"未找到位置 {position} 的配图配置"}
            
            # 重新生成
            result = await self._generate_single_image(
                db, article_id, target_prompt, language
            )
            
            # 更新文章内容
            if result.get("success") and position != "cover":
                # position 形如 paragraph_2，序号即正文中第几张段落配图（1-based）。
                # 旧实现用 position 去匹配图片 URL，但 URL 中根本不含 position，
                # 导致替换永远失效、新图成为孤儿。改为按序号定位并替换实际图片。
                ordinal_match = re.search(r"(\d+)$", position)
                ordinal = int(ordinal_match.group(1)) if ordinal_match else 0
                new_content, replaced = self._replace_paragraph_image(
                    article.content or "", ordinal, result["url"]
                )
                if not replaced:
                    # 正文中尚无该序号配图（可能被手动删过），退回按结构插入，避免丢图
                    new_content = self._insert_paragraph_images(article.content or "", [result])
                article.content = new_content
                await db.commit()
            elif result.get("success") and position == "cover":
                article.cover_image_url = result["url"]
                await db.commit()

            return result
            
        except Exception as e:
            logger.error(f"重新生成图片失败: {e}")
            return {"success": False, "error": str(e)}
    
    async def analyze_article_structure(
        self,
        article_id: int,
        content: str,
        title: str
    ) -> Dict[str, Any]:
        """
        分析文章结构，建议配图位置
        
        Args:
            article_id: 文章ID
            content: 文章内容
            title: 文章标题
            
        Returns:
            分析结果
        """
        try:
            # 使用 PromptTemplate 分析
            suggestions = PromptTemplate.analyze_article_for_images(content)
            
            # 构建 prompts 预览
            prompts_preview = analyze_and_build_prompts(
                title=title,
                content=content,
                style="professional"
            )
            
            return {
                "success": True,
                "article_id": article_id,
                "total_suggestions": len(suggestions),
                "suggestions": suggestions,
                "prompts_preview": [
                    {
                        "position": p.get("suggested_position"),
                        "prompt": p.get("prompt", "")[:100] + "...",
                        "style": p.get("style")
                    }
                    for p in prompts_preview
                ]
            }
            
        except Exception as e:
            logger.error(f"分析文章结构失败: {e}")
            return {"success": False, "error": str(e)}


# 全局实例
article_image_service = ArticleImageService()
