"""
专业的 Prompt 模板系统
用于生成微信公众号文章配图
"""
from typing import Dict, List, Optional, Any
from enum import Enum
import re

from bs4 import BeautifulSoup


class ImageStyle(str, Enum):
    """图片风格枚举"""
    AUTO = "auto"                  # 根据文章语义自动匹配
    PROFESSIONAL = "professional"  # 专业商务
    CREATIVE = "creative"          # 创意艺术
    MINIMAL = "minimal"            # 极简风格
    VIBRANT = "vibrant"            # 鲜艳活力
    TECH = "tech"                  # 科技感
    NATURE = "nature"              # 自然生态
    ABSTRACT = "abstract"          # 抽象艺术
    CHINESE = "chinese"            # 中国风
    CARTOON = "cartoon"            # 卡通插画
    REALISTIC = "realistic"        # 写实摄影
    POSTER = "poster"              # 新中式海报（Mondo/国潮限定色板）


class ImagePosition(str, Enum):
    """图片位置枚举"""
    COVER = "cover"                # 封面图
    PARAGRAPH = "paragraph"        # 段落配图
    INLINE = "inline"              # 行内插图
    CHART = "chart"                # 数据图表
    QUOTE = "quote"                # 引用配图


class PromptTemplate:
    """Prompt 模板基类"""
    
    # 风格描述词映射
    STYLE_DESCRIPTIONS = {
        ImageStyle.AUTO: {
            "zh": "编辑部视觉风格，根据文章语义选择纪实摄影、克制插画或东方审美",
            "en": "editorial visual style adapted to the article semantics",
            "keywords": ["editorial", "clear subject", "natural light", "restrained palette", "high detail"],
            "tongyi_style": "<auto>",
        },
        ImageStyle.PROFESSIONAL: {
            "zh": "专业商务风格，简洁大气，适合职场和商业场景",
            "en": "professional business style, clean and elegant, suitable for workplace and business scenes",
            "keywords": ["professional", "business", "clean", "modern", "elegant"],
            "tongyi_style": "<photography>"
        },
        ImageStyle.CREATIVE: {
            "zh": "创意艺术风格，色彩丰富，充满想象力",
            "en": "creative artistic style, rich colors, full of imagination",
            "keywords": ["creative", "artistic", "colorful", "dynamic", "expressive"],
            "tongyi_style": "<anime>"
        },
        ImageStyle.MINIMAL: {
            "zh": "温暖极简主义风格，类似Kinfolk/Cereal杂志：自然材质、充足留白、柔和光影、精致克制",
            "en": "warm minimalist style like Kinfolk/Cereal magazine: natural materials, ample white space, soft lighting, refined restraint",
            "keywords": ["minimal", "warm tones", "natural materials", "soft light", "elegant", "breathing room"],
            "tongyi_style": "<photography>"
        },
        ImageStyle.VIBRANT: {
            "zh": "鲜艳活力风格，色彩明快，充满能量",
            "en": "vibrant energetic style, bright colors, full of energy",
            "keywords": ["vibrant", "energetic", "bold", "colorful", "striking"],
            "tongyi_style": "<3d cartoon>"
        },
        ImageStyle.TECH: {
            "zh": "科技感风格，未来主义，数字化元素",
            "en": "tech style, futuristic, digital elements",
            "keywords": ["technology", "futuristic", "digital", "blue tones", "modern"],
            "tongyi_style": "<3d cartoon>"
        },
        ImageStyle.NATURE: {
            "zh": "自然生态风格，清新自然，绿色环保",
            "en": "natural ecological style, fresh and natural, green and eco-friendly",
            "keywords": ["natural", "organic", "green", "peaceful", "ecological"],
            "tongyi_style": "<watercolor>"
        },
        ImageStyle.ABSTRACT: {
            "zh": "抽象艺术风格，几何图形，现代艺术",
            "en": "abstract art style, geometric shapes, modern art",
            "keywords": ["abstract", "geometric", "modern art", "colorful", "artistic"],
            "tongyi_style": "<sketch>"
        },
        ImageStyle.CHINESE: {
            "zh": "中国风，当代新中式美学：水墨肌理与现代平面构成交融，宣纸纹理，墨黑宣纸白为主色、朱砂红或鎏金点缀",
            "en": "contemporary Chinese guochao editorial style: ink wash meets modern graphic design, rice-paper texture, restrained palette of ink black and rice white with a cinnabar red or gilded accent",
            "keywords": ["chinese", "ink painting", "traditional", "cultural", "elegant"],
            "tongyi_style": "<chinese painting>"
        },
        ImageStyle.CARTOON: {
            "zh": "卡通插画风格，可爱生动，适合轻松话题",
            "en": "cartoon illustration style, cute and lively, suitable for light topics",
            "keywords": ["cartoon", "illustration", "cute", "lively", "friendly"],
            "tongyi_style": "<3d cartoon>"
        },
        ImageStyle.REALISTIC: {
            "zh": "写实摄影风格，真实自然，高清晰度",
            "en": "realistic photography style, natural and authentic, high definition",
            "keywords": ["realistic", "photography", "natural", "high definition", "authentic"],
            "tongyi_style": "<photography>"
        },
        ImageStyle.POSTER: {
            "zh": "新中式海报风（Mondo/国潮木刻）：限定2-5色丝网印刷质感，单一象征主体+大面积负空间，平涂色块、半调网点与宣纸颗粒，图底反转的戏剧化构图",
            "en": "Chinese guochao/Mondo poster style: limited 2-5 color screen print palette, one symbolic focal subject with vast negative space, flat color blocks, halftone dot and rice-paper grain texture, bold figure-ground composition, vintage print imperfections",
            "keywords": ["poster", "screen print", "limited palette", "negative space", "flat color blocks", "halftone texture", "symbolic focal subject"],
            "tongyi_style": "<chinese painting>"
        }
    }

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

    @staticmethod
    def _clean_text(value: str) -> str:
        text = value or ""
        if "<" in text and ">" in text:
            text = BeautifulSoup(text, "html.parser").get_text(" ")
        text = re.sub(r"!\[[^\]]*\]\([^\)]+\)", " ", text)
        text = re.sub(r"[`*_>#\[\]]", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    # 非遗/传统文化类关键词：这类文章的戏服、戏台、传统器物是内容本体，
    # 必须允许出现，只禁止拍成廉价影楼、旅游宣传画或土味戏说滤镜。
    _HERITAGE_KEYWORDS = (
        "非遗", "非物质文化遗产", "戏曲", "戏腔", "戏台", "戏曲汇", "弋阳腔", "昆曲", "京剧",
        "越剧", "黄梅戏", "豫剧", "川剧", "秦腔", "皮影", "木偶戏", "脸谱",
        "书法", "国画", "水墨", "篆刻", "古琴", "剪纸", "年画", "刺绣", "木版", "木刻",
        "陶艺", "瓷器", "漆器", "传承人", "民俗", "二十四节气", "榫卯",
    )

    @classmethod
    def _is_heritage_context(cls, *texts: Optional[str]) -> bool:
        """判断标题/摘要是否属于非遗或传统文化题材。"""
        context = " ".join((t or "") for t in texts)
        return any(keyword in context for keyword in cls._HERITAGE_KEYWORDS)

    @classmethod
    def _visual_direction(cls, title: str, summary: str, style: ImageStyle) -> Dict[str, str]:
        context = f"{title} {summary}".lower()
        # 非遗/传统文化题材优先：戏台、戏服、老手艺是内容本体，走剧场纪实+新中式构成，
        # 不落入下方"必须现代场景"的通用语境（对非遗内容那是反作用）。
        if style == ImageStyle.POSTER or cls._is_heritage_context(title, summary):
            return {
                "medium": "当代新中式编辑视觉：真实戏台、戏服、老手艺的剧场纪实摄影为主，辅以水墨肌理与宣纸纹理的平面海报构成，如美术馆级 magazines《汉声》的东方审美；避免古装影楼摆拍、乡村旅游宣传画和土味戏说滤镜",
                "palette": "限定2-5色克制色板：宣纸白、墨黑为主，朱砂红或鎏金作唯一高饱和焦点色",
                "lighting": "剧场侧光、舞台追光与暗环境的强对比；静物与手艺场景用柔和自然窗光",
            }
        # 统计古文相关关键词出现次数，避免因引用一句古文就误判整篇文章风格
        chinese_keywords = ["古文", "历史", "传统文化", "诗词", "国学", "古籍", "文言", "经典", "史记", "论语"]
        chinese_count = sum(1 for word in chinese_keywords if word in context)
        # 只有明确指定中国风格，或关键词出现 2 次以上才判定为古文类
        if style == ImageStyle.CHINESE or chinese_count >= 2:
            return {
                "medium": "当代东方编辑插画，水墨肌理与真实纸张质感，避免古装影楼感",
                "palette": "宣纸白、墨黑、黛青与少量朱砂红",
                "lighting": "柔和侧光，层次清楚",
            }
        if style == ImageStyle.TECH or any(word in context for word in ["ai", "人工智能", "科技", "数字", "芯片", "软件"]):
            return {
                "medium": "高端科技编辑插画或真实产品纪实摄影，避免廉价霓虹赛博风",
                "palette": "中性灰、冷白、深蓝，少量高亮色",
                "lighting": "干净轮廓光与自然环境光",
            }
        if style in {ImageStyle.CREATIVE, ImageStyle.CARTOON, ImageStyle.ABSTRACT}:
            return {
                "medium": "成熟的杂志编辑插画，形体简洁，细节克制",
                "palette": "低饱和主色加一处对比色",
                "lighting": "平涂层次与轻微纸张纹理",
            }
        if style == ImageStyle.MINIMAL:
            return {
                "medium": "温暖极简主义摄影，Kinfolk/Cereal杂志风格：俯视或平视构图，自然材质（木、陶、纸、织物），手工感与呼吸空间",
                "palette": "暖色调为主（米色、驼色、棕色、奶油色），避免冷灰和纯白，允许少量金色或黄铜点缀",
                "lighting": "柔和自然窗光，侧光或顶光，营造温润质感，微妙阴影增加层次",
            }
        return {
            "medium": "真实自然的编辑部纪实摄影，避免摆拍、广告棚拍和廉价素材感",
            "palette": "自然中性色，肤色和材质准确，避免高饱和渐变",
            "lighting": "柔和自然光，主体清晰，背景不过度虚化",
        }

    # 摘要中的元描述前缀：直接把「本文介绍…」这类句子当画面主体会诱导模型
    # 画出「拿文章的人」或抽象概念，必须先剥掉再提主体。
    _META_DESC_PREFIXES = (
        "本文将", "本文会", "本文介绍", "本文讲述", "本文分析", "本文探讨",
        "这篇文章", "文章将", "文章会", "文章介绍", "文章讲述", "文章分析",
        "我们将", "我们会", "我们将从", "作者", "笔者", "记者", "编辑",
        "摘要", "简介", "导读", "本文",
    )

    @classmethod
    def _strip_meta_prefixes(cls, text: str) -> str:
        """循环剥离元描述前缀（处理嵌套，如「本文将介绍这篇文章…」）。"""
        cleaned = (text or "").strip()
        changed = True
        while changed and cleaned:
            changed = False
            for prefix in cls._META_DESC_PREFIXES:
                if cleaned.startswith(prefix):
                    cleaned = cleaned[len(prefix):].lstrip("，,：: 、为的了是")
                    changed = True
                    break
        return cleaned.strip()

    @classmethod
    def _derive_visual_subject(cls, title: str, context: str) -> str:
        cleaned_context = cls._clean_text(context)
        # 标题实体优先：标题是作者最浓缩的表达，其实体通常就是画面主体；
        # 摘要首句常是元描述（「本文介绍…」），仅作兜底。
        cleaned_title = cls._strip_meta_prefixes(cls._clean_text(title))
        if len(cleaned_title) >= 4:
            return cleaned_title[:60]

        if cleaned_context:
            first_sentence = re.split(r"[。！？；;]", cleaned_context)[0].strip()
            first_sentence = cls._strip_meta_prefixes(first_sentence)
            if len(first_sentence) >= 8:
                return first_sentence[:90]
        return cleaned_title[:60] or cleaned_context[:60]

    @classmethod
    def _derive_emotion_hook(cls, title: str, summary: str) -> str:
        """根据文章标题和摘要推导情绪钩子，提升封面点击率"""
        context = f"{title} {summary}".lower()

        # 选择类文章：二选一的纠结瞬间
        if any(word in context for word in ["选择", "还是", "vs", "对比", "哪个", "如何选", "到底"]):
            return "人物面对两个选项犹豫纠结的微表情特写，或左右手分别拿着两个物品做选择"

        # 焦虑/困境类：共鸣场景
        if any(word in context for word in ["焦虑", "困境", "压力", "疲惫", "内卷", "崩溃", "难"]):
            return "都市年轻人深夜加班、地铁疲惫、对着电脑发呆等典型困境瞬间，捕捉无奈或疲惫的微表情"

        # 对比/反差类：视觉冲击
        if any(word in context for word in ["对比", "反差", "不同", "另一种", "vs", "才发现", "其实"]):
            return "左右或前后对比：两个人的不同状态，或同一人的before/after反差，视觉张力强"

        # 悬念/揭秘类：信息缺口构图（点击驱动最强的一档，先于其他档判定）
        if any(word in context for word in ["秘密", "内幕", "真相", "没人", "背后", "为什么", "竟然", "居然", "没想到", "万万"]):
            return "半开的门后透出光线、被掀开一角的幕布、或手指悬在未曾按下的按钮上方——主体神情警觉又好奇，构图刻意不展示全貌，制造强烈的信息缺口"

        # 启发/顿悟类：恍然大悟瞬间
        if any(word in context for word in ["发现", "原来", "才知道", "其实", "顿悟", "看懂", "明白"]):
            return "人物突然意识到某事的恍然大悟表情，或打开门/翻开书的瞬间，有故事感"

        # 生活方式类：向往的场景
        if any(word in context for word in ["生活", "日常", "习惯", "方式", "咖啡", "阅读", "独处"]):
            return "温暖宁静的生活瞬间：咖啡馆靠窗、清晨阳光、书房阅读，让人向往的松弛感"

        # 内容创作类：专业感
        if any(word in context for word in ["写", "创作", "文案", "内容", "表达", "写作"]):
            return "创作者在电脑前思考的专注瞬间，或手写笔记的细节特写，光线自然，传达专业感与思考深度"

        # 方法论类：可操作感
        if any(word in context for word in ["方法", "技巧", "如何", "步骤", "流程", "教你"]):
            return "工具或手部操作的细节特写，或流程图示的可视化瞬间，传达可操作性和专业度"

        # 职场/成长类：向上感
        if any(word in context for word in ["职场", "成长", "晋升", "升职", "跳槽", "能力"]):
            return "职场人物自信、专注或交流的瞬间，传递向上的力量感和专业气质，光线明亮"

        # 情感/关系类：共鸣时刻
        if any(word in context for word in ["情感", "关系", "爱情", "友情", "亲情", "相处"]):
            return "人与人之间的真实互动瞬间：对视、拥抱、对话、或独处时的思考表情，情绪真挚不做作"

        # 默认兜底：人脸+微表情+未尽动作——信息流缩略图点击率最高的通用模板。
        # 融入标题核心主题做场景化，避免无钩子文章的封面退化为空泛空镜。
        core_subject = cls._derive_visual_subject(title, summary)
        return (
            f"与「{core_subject}」相关的具体瞬间：一张真实人脸特写占据画面主体，"
            f"带着可辨识的强情绪微表情（惊讶/凝重/会心/若有所思），动作定格在"
            f"未完成的瞬间（正在转头、话到嘴边、手刚伸向目标），让滑动到这里的"
            f"人不点开就难受；禁止空镜、纯物体静物和概念抽象图"
        )

    @classmethod
    def build_cover_prompt(
        cls,
        title: str,
        summary: Optional[str] = None,
        style: ImageStyle = ImageStyle.PROFESSIONAL,
        language: str = "zh",
        provider: str = "tongyi"
    ) -> Dict[str, str]:
        """
        构建封面图 Prompt
        
        Args:
            title: 文章标题
            summary: 文章摘要
            style: 图片风格
            language: 语言（zh/en）
            provider: 提供商（tongyi/dalle/midjourney）
            
        Returns:
            包含完整 prompt 的字典
        """
        style_info = cls.STYLE_DESCRIPTIONS.get(style, cls.STYLE_DESCRIPTIONS[ImageStyle.AUTO])
        clean_summary = cls._clean_text(summary or "")[:180]
        visual = cls._visual_direction(title, clean_summary, style)
        subject = cls._derive_visual_subject(title, clean_summary)
        emotion_hook = cls._derive_emotion_hook(title, clean_summary)
        heritage = bool(visual.get("heritage")) or style == ImageStyle.POSTER or cls._is_heritage_context(title, clean_summary)
        if heritage:
            banned_subjects_zh = "古装影楼摆拍、旅游宣传画、戏说古风土味滤镜（戏服、戏台、传统服饰与器物是内容本体，必须保留）"
            banned_subjects_en = "cliched costume-studio poses, tourist-brochure visuals, and kitsch historical filters - traditional costume, stage, tools and architecture ARE the subject and must be kept, rendered as contemporary museum-grade imagery"
        else:
            banned_subjects_zh = "古装服饰、传统建筑、历史场景（即使标题引用历史词汇作为比喻，也必须生成现代场景）"
            banned_subjects_en = "ancient costumes, traditional architecture, or historical scenes even when the title uses historical metaphors - generate ONLY modern scenes"

        if language == "zh":
            base_prompt = f"""微信公众号横版封面（2.35:1 超宽幅），文章《{title}》。
【画面主体】{subject}
【情绪钩子】{emotion_hook}
【具体场景】必须有「人物 + 动作 + 情绪」的真实可拍摄瞬间，不要空镜百科图或摆拍棚照
【视觉媒介】{visual['medium']}
【色彩】{visual['palette']}；优先使用对比色增强视觉冲击（如冷暖对比、明暗对比）；中等饱和环境色 + 一处高饱和视觉焦点（焦点区饱和度明显高于环境），确保缩小到拇指尺寸的信息流缩略图中仍能被一眼扫到
【光线】{visual['lighting']}
【构图】2.35:1超宽横幅（公众号信息流大图比例，上下会被轻度裁切，主体头部与关键表情须位于画面垂直中央60%安全区内）；主体居中偏左，占画面高度70%~90%；前景、中景、背景层次明确；右上角预留25%安全区域供标题叠加（该区域色调偏暗、背景虚化或自然阴影，确保白色文字有足够对比度>4.5:1）；主体人物视线或动作朝向右上标题区形成引导但不抢焦点；不要生成文字
【悬念感】画面定格在动作未完成的瞬间：人物正在转头/回头看向镜头或画外、门只开了一半、手刚伸向某物——用未尽动作制造信息缺口，引发点开看结局的冲动
【艺术指导】优先真实人物、真实物体和真实场景，避免概念图；用一个瞬间讲故事，而不是堆砌元素；画面必须存在明确情绪与叙事张力
【质感】像《GQ》《Vista看天下》《人物》等成熟编辑部封面：电影感纪实摄影、高级杂志选题视觉、真实材质、自然肤色、克制后期
【风格一致性】与同篇文章其它配图共享统一色板、光线方向、镜头语言和材质风格
【禁止】任何中文或英文字符、标题字、Logo、水印、二维码、UI界面、拼贴海报、边框、廉价渐变、塑料3D小人、赛博霓虹滥用、素材图库摆拍感、畸形手指、重复肢体、无关装饰、星盘全图、百科示意图、密密麻麻符号堆砌、呆板证件照式构图；{banned_subjects_zh}
"""
            if clean_summary:
                base_prompt += f"【文章语义】{clean_summary}\n"
        else:
            base_prompt = f"""Editorial 2.35:1 ultra-wide cover image for the WeChat article "{title}" (feed thumbnail crops top/bottom; keep the subject's head and key expression within the central 60% vertical safe zone).
Main subject: {subject}. Prefer a human judgment moment, contrast scene, or social situation over encyclopedic diagrams.
Medium: {visual['medium']}. Palette: {visual['palette']}. Lighting: {visual['lighting']}.
Color strategy: mid-saturation environment with ONE high-saturation focal point clearly popping from the background, so the thumbnail reads at thumb size.
Suspense: freeze an unfinished action - a person mid-turn glancing back toward camera, a door half open, a hand just reaching for something - an open loop that begs a click.
Composition: subject center-left occupying 70%-90% of frame height, clear foreground/mid/background layers, dimmed or blurred safe area in the top-right corner (contrast > 4.5:1 for white title text), subject gaze or gesture subtly leading toward that corner without competing with it; no generated typography.
Avoid all letters, Chinese characters, logos, watermarks, QR codes, UI screenshots, poster collage, cheap gradients, deformed hands, duplicated limbs, star-chart clutter, encyclopedia diagrams, and unrelated decoration. CRITICAL: no {banned_subjects_en}.
"""
            if clean_summary:
                base_prompt += f"Article meaning: {clean_summary}\n"
        
        return {
            "prompt": base_prompt.strip(),
            "style": style.value,
            "style_description": style_info['zh'] if language == 'zh' else style_info['en'],
            "tongyi_style": style_info['tongyi_style'],
            "position": "cover",
            "language": language
        }
    
    @classmethod
    def build_paragraph_prompt(
        cls,
        paragraph_title: str,
        paragraph_content: str,
        article_title: str,
        style: ImageStyle = ImageStyle.PROFESSIONAL,
        position_index: int = 0,
        language: str = "zh",
        provider: str = "tongyi"
    ) -> Dict[str, str]:
        """
        构建段落配图 Prompt
        
        Args:
            paragraph_title: 段落标题
            paragraph_content: 段落内容摘要
            article_title: 文章主标题
            style: 图片风格
            position_index: 段落位置索引
            language: 语言
            provider: 提供商
            
        Returns:
            包含完整 prompt 的字典
        """
        style_info = cls.STYLE_DESCRIPTIONS.get(style, cls.STYLE_DESCRIPTIONS[ImageStyle.AUTO])
        content_summary = cls._clean_text(paragraph_content)[:220]
        visual = cls._visual_direction(article_title, content_summary, style)
        visual_subject = cls._derive_visual_subject(paragraph_title, content_summary)
        display_title = paragraph_title if not re.fullmatch(r"核心段落\d+", paragraph_title or "") else visual_subject[:24]
        heritage = bool(visual.get("heritage")) or style == ImageStyle.POSTER or cls._is_heritage_context(article_title, content_summary)
        if heritage:
            banned_subjects_zh = "古装影楼摆拍、旅游宣传画、土味戏说滤镜（戏服、戏台与传统器物是内容本体，必须保留）"
            banned_subjects_en = "cliched costume-studio poses or tourist-brochure visuals - traditional costume, stage and craft tools are the subject and must be kept"
        else:
            banned_subjects_zh = "古装服饰、传统建筑、历史场景（即使标题引用历史词汇作为比喻，也必须生成现代场景）"
            banned_subjects_en = "ancient costumes, traditional architecture, or historical scenes even when the title uses historical metaphors - generate ONLY modern scenes"

        if language == "zh":
            # 按位次强化「总模型 / 自测 / 对照」三类可转发画面
            role_hint = {
                1: """优先画「总模型/地图感」：一个清晰结构被一眼看懂，3~5个核心节点，不要密密麻麻标注。
                   如果有文字标注，字体要大（至少占节点面积的30%），确保截图转发后仍清晰可读。
                   整体布局要独立完整，截图后不需要上下文也能看懂核心逻辑。
                   参考：知识星球的思维导图卡片、得到App的知识清单图""",
                2: """优先画「自测/选择瞬间」：人物面对二选一或被提问的神态，画面干净可截图。
                   必须有明确的视觉对比（左vs右，或A vs B选项），传递强烈的"纠结感"。
                   人物表情要到位且夸张，让看到截图的人产生"这不就是我吗？"的即刻共鸣。
                   截图后即使不知道文章内容，也能理解这是一个"选择困境"场景""",
                3: """优先画「正反对照」：左右分屏或前后对比的人物/场景反差，强化记忆点。
                   视觉反差要强烈（明暗、色彩、情绪、状态），一眼看出对比点。
                   典型对比：before/after、好习惯vs坏习惯、积极vs消极状态。
                   截图转发后，即使脱离文章也能独立传播（因为对比本身就是完整信息）""",
            }.get(position_index if position_index >= 1 else position_index + 1,
                  "优先画可转发的具体生活瞬间：有情节、有情绪、截图后能独立理解")

            base_prompt = f"""微信公众号正文横版配图，文章《{article_title}》，章节《{display_title}》。
【段落内容】{content_summary}
【画面主体】{visual_subject}
【场景动作】必须把段落中的人物、物体、动作和环境转成一个具体可见瞬间，不能只画抽象概念
【画面职责】{role_hint}
【视觉媒介】{visual['medium']}
【色彩与光线】{visual['palette']}；{visual['lighting']}
【构图】16:9横幅，中景或近景优先，主体占画面40%~65%；必须有前景、中景、背景层次；避免信息过载与多主体争抢焦点；适合手机截图传播
【艺术指导】将段落观点转化为一个真实发生的瞬间，而不是概念插图；优先人物互动、工作场景、生活场景、物体细节特写；强调动作与情绪
【一致性】与文章封面共享统一色板、镜头语言、材质风格和光线方向，但主体与场景保持变化
【审美要求】高级编辑摄影、纪实感、电影感、杂志专题视觉；避免廉价 AI 海报感
【禁止】任何文字、字母、数字、Logo、水印、二维码、UI截图、海报排版、拼贴、空泛抽象背景、无关人物、塑料3D小人、赛博霓虹滥用、素材图库摆拍感、畸形手指、重复肢体、百科全表、星盘密标；{banned_subjects_zh}
"""
        else:
            role_hint = {
                1: "Prefer a clean structural overview / mental model moment.",
                2: "Prefer a self-test or binary-choice human moment, screenshot-friendly.",
                3: "Prefer a strong contrast pair (before/after or left/right personality contrast).",
            }.get(position_index if position_index >= 1 else position_index + 1, "Prefer a concrete shareable life moment.")

            base_prompt = f"""Editorial 16:9 body image for the section "{display_title}" in "{article_title}".
Paragraph meaning: {content_summary}.
Visible subject and action: {visual_subject}. Turn the paragraph into one concrete observable moment, not an abstract concept.
Role: {role_hint}
Medium: {visual['medium']}. Palette and light: {visual['palette']}; {visual['lighting']}.
Use one focal subject, clear environment, medium or close shot, natural breathing room, screenshot-friendly for WeChat sharing.
Avoid all text, letters, numbers, logos, watermarks, QR codes, UI screenshots, poster layouts, collages, generic abstract backgrounds, unrelated people, deformed hands, duplicated limbs, dense charts, and star-map clutter. CRITICAL: no {banned_subjects_en}.
"""
        
        return {
            "prompt": base_prompt.strip(),
            "style": style.value,
            "style_description": style_info['zh'] if language == 'zh' else style_info['en'],
            "tongyi_style": style_info['tongyi_style'],
            "position": f"paragraph_{position_index}",
            "paragraph_title": paragraph_title,
            "language": language
        }
    
    @classmethod
    def analyze_article_for_images(
        cls,
        content: str,
        max_images: int = 5
    ) -> List[Dict[str, Any]]:
        """
        分析文章内容，建议配图位置
        
        Args:
            content: 文章内容（Markdown格式）
            max_images: 最多建议的图片数量
            
        Returns:
            建议的配图位置列表
        """
        suggestions = []
        paragraph_suggestions: List[Dict[str, Any]] = []
        paragraph_index = 1

        def add_paragraph_suggestion(title: str, description: str):
            nonlocal paragraph_index
            paragraph_suggestions.append({
                "position": f"paragraph_{paragraph_index}",
                "type": "paragraph",
                "title": title,
                "description": (description or "")[:200],
                "priority": paragraph_index + 1,
            })
            paragraph_index += 1
        
        # 1. 封面图（必须）
        suggestions.append({
            "position": "cover",
            "type": "cover",
            "title": "文章封面",
            "description": "文章主封面图",
            "priority": 1
        })
        
        # 2. 分析段落标题（H2/H3）并按全文均匀抽样，避免配图集中在开头
        available_slots = max(0, max_images - 1)
        if available_slots == 0:
            return suggestions[:max_images]

        heading_candidates: List[Dict[str, str]] = []
        is_html = bool(re.search(r"<(?:h[1-6]|p|section|article)\b", content, flags=re.IGNORECASE))

        if is_html:
            soup = BeautifulSoup(content, "html.parser")
            headings = soup.find_all(["h2", "h3"])
            for heading in headings:
                section_parts: List[str] = []
                for sibling in heading.next_siblings:
                    sibling_name = getattr(sibling, "name", None)
                    if sibling_name in {"h2", "h3"}:
                        break
                    if hasattr(sibling, "get_text"):
                        text = sibling.get_text(" ", strip=True)
                    else:
                        text = str(sibling).strip()
                    if text:
                        section_parts.append(text)
                heading_candidates.append({
                    "title": heading.get_text(" ", strip=True),
                    "content": " ".join(section_parts),
                })
        else:
            heading_pattern = re.compile(r'^(#{2,3})\s+(.+)$', re.MULTILINE)
            heading_matches = list(heading_pattern.finditer(content))
            for idx, match in enumerate(heading_matches):
                section_start = match.end()
                section_end = heading_matches[idx + 1].start() if idx + 1 < len(heading_matches) else len(content)
                heading_candidates.append({
                    "title": match.group(2).strip(),
                    "content": content[section_start:section_end].strip(),
                })

        if heading_candidates:
            pick_count = min(available_slots, len(heading_candidates))
            picked_indices = cls._pick_even_indices(len(heading_candidates), pick_count)
            for picked_idx in picked_indices:
                heading = heading_candidates[picked_idx]
                add_paragraph_suggestion(heading["title"], heading["content"])

        # 3. 正文配图数量
        # 默认产品侧传 max_images=4（封面+3）；此处严格尊重 max_images。
        # 理想结构仍是「总模型 / 自测 / 对照」，由写作模板的小标题对齐。
        target_paragraph_count = available_slots

        if len(paragraph_suggestions) > target_paragraph_count:
            picked = cls._pick_even_indices(len(paragraph_suggestions), target_paragraph_count)
            paragraph_suggestions = [paragraph_suggestions[i] for i in picked]

        if len(paragraph_suggestions) < target_paragraph_count:
            if is_html:
                soup = BeautifulSoup(content, "html.parser")
                raw_blocks = [
                    node.get_text(" ", strip=True)
                    for node in soup.find_all(["p", "li", "blockquote"])
                    if not node.find("img")
                ]
            else:
                content_without_heading = re.sub(r'^#{1,6}\s+.*$', '', content, flags=re.MULTILINE)
                raw_blocks = [block.strip() for block in re.split(r'\n{2,}', content_without_heading) if block.strip()]

            fallback_blocks: List[str] = []
            for block in raw_blocks:
                if block.startswith('![') or block.startswith('<img'):
                    continue
                cleaned = cls._clean_text(block)
                if len(cleaned) >= 20:
                    fallback_blocks.append(cleaned)

            if not fallback_blocks:
                plain_text = cls._clean_text(content)

                if plain_text:
                    chunk_size = 140
                    for start in range(0, len(plain_text), chunk_size):
                        chunk = plain_text[start:start + chunk_size].strip()
                        if len(chunk) >= 20:
                            fallback_blocks.append(chunk)

            needed = target_paragraph_count - len(paragraph_suggestions)
            if needed > 0 and fallback_blocks:
                pick_count = min(needed, len(fallback_blocks))
                picked_indices = cls._pick_even_indices(len(fallback_blocks), pick_count)
                # 无小标题的文章：图位标题按「总模型/自测/对照」三段职责命名，
                # 使正文配图仍能对位产品契约的配图职责（build_paragraph_prompt
                # 的 role_hint 按位次给 1:总模型 2:自测 3:对照）。
                fallback_roles = ["总模型", "自测", "对照"]
                for order, picked_idx in enumerate(picked_indices):
                    block = fallback_blocks[picked_idx]
                    visual_title = re.split(r"[。！？；;，,]", block)[0].strip()[:24]
                    role_name = fallback_roles[order] if order < len(fallback_roles) else f"正文场景{paragraph_index}"
                    add_paragraph_suggestion(
                        f"{role_name}：{visual_title}" if visual_title else f"{role_name}",
                        block,
                    )

        suggestions.extend(paragraph_suggestions[:available_slots])
        return suggestions[:max_images]
    
    @classmethod
    def _calculate_optimal_image_count(cls, content: str, max_images: int) -> int:
        """
        根据文章字数动态计算最佳配图数量

        最佳配图密度：每 500~600 字配 1 张图
        - 过密（< 300 字/图）：显得不专业，像"图片堆砌"
        - 过疏（> 800 字/图）：阅读疲劳，跳出率 +30%

        Args:
            content: 文章内容（包含 HTML 标签）
            max_images: 用户指定的最大图片数（上限）

        Returns:
            最佳配图数量（包含封面）
        """
        # 提取纯文本字数
        clean_content = cls._clean_text(content)
        content_length = len(clean_content)

        # 根据字数计算最佳配图数量（包含封面）
        # 产品契约「封面 + 总模型/自测/对照 3 张正文图」：短文也保底 4 张，
        # 保证三段配图职责（总模型/自测/对照）完整落地；长文按密度追加。
        # max_images 仍是硬上限，本函数只会在契约保底与密度档之间取低。
        if content_length < 1500:
            optimal = 4  # 1 封面 + 3 段落（契约保底：总模型/自测/对照）
        elif content_length < 2500:
            optimal = 5  # 1 封面 + 4 段落
        elif content_length < 4000:
            optimal = 7  # 1 封面 + 6 段落
        else:
            optimal = 10  # 1 封面 + 9 段落（上限）

        # 不超过用户指定的上限
        return min(optimal, max_images)

    @classmethod
    def build_batch_prompts(
        cls,
        title: str,
        content: str,
        summary: Optional[str] = None,
        style: ImageStyle = ImageStyle.PROFESSIONAL,
        max_images: int = 5,
        language: str = "zh",
        provider: str = "tongyi"
    ) -> List[Dict[str, Any]]:
        """
        批量构建文章所有配图的 Prompts

        Args:
            title: 文章标题
            content: 文章内容
            summary: 文章摘要
            style: 图片风格
            max_images: 最多生成图片数（上限）
            language: 语言
            provider: 提供商

        Returns:
            所有配图的 prompts 列表
        """
        # 1. 根据文章字数动态计算最佳配图数量
        optimal_count = cls._calculate_optimal_image_count(content, max_images)

        # 2. 分析文章结构
        image_positions = cls.analyze_article_for_images(content, max_images=optimal_count)
        
        prompts = []
        
        for pos in image_positions:
            if pos["type"] == "cover":
                prompt_data = cls.build_cover_prompt(
                    title=title,
                    summary=summary,
                    style=style,
                    language=language,
                    provider=provider
                )
            else:
                prompt_data = cls.build_paragraph_prompt(
                    paragraph_title=pos["title"],
                    paragraph_content=pos["description"],
                    article_title=title,
                    style=style,
                    position_index=image_positions.index(pos),
                    language=language,
                    provider=provider
                )
            
            prompt_data["priority"] = pos["priority"]
            prompt_data["suggested_position"] = pos["position"]
            prompts.append(prompt_data)
        
        return prompts


# 便捷函数
def get_cover_prompt(
    title: str,
    summary: Optional[str] = None,
    style: str = "professional",
    language: str = "zh"
) -> str:
    """获取封面图 prompt（便捷函数）"""
    try:
        style_enum = ImageStyle(style)
    except ValueError:
        style_enum = ImageStyle.PROFESSIONAL
    
    result = PromptTemplate.build_cover_prompt(title, summary, style_enum, language)
    return result["prompt"]


def get_paragraph_prompt(
    paragraph_title: str,
    paragraph_content: str,
    article_title: str,
    style: str = "professional",
    language: str = "zh"
) -> str:
    """获取段落配图 prompt（便捷函数）"""
    try:
        style_enum = ImageStyle(style)
    except ValueError:
        style_enum = ImageStyle.PROFESSIONAL
    
    result = PromptTemplate.build_paragraph_prompt(
        paragraph_title, paragraph_content, article_title, style_enum, language=language
    )
    return result["prompt"]


def analyze_and_build_prompts(
    title: str,
    content: str,
    summary: Optional[str] = None,
    style: str = "professional",
    max_images: int = 5,
    language: str = "zh",
    provider: str = "auto",
) -> List[Dict[str, Any]]:
    """分析文章并构建所有配图 prompts"""
    try:
        style_enum = ImageStyle(style)
    except ValueError:
        style_enum = ImageStyle.PROFESSIONAL
    
    return PromptTemplate.build_batch_prompts(
        title=title,
        content=content,
        summary=summary,
        style=style_enum,
        max_images=max_images,
        language=language,
        provider=provider,
    )
