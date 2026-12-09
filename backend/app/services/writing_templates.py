"""
智能写作模板系统
根据新闻类型自动选择最适合的写作风格
"""

from typing import Dict, Any, List
from enum import Enum
import random


class ArticleType(str, Enum):
    """文章类型枚举"""
    SOCIAL = "social"           # 社会民生类
    BUSINESS = "business"       # 商业财经类
    TECH = "tech"               # 科技数码类
    LIFESTYLE = "lifestyle"     # 生活方式类
    ENTERTAINMENT = "entertainment"  # 娱乐休闲类
    SELF_TEST = "self_test"     # 自测对照类（国学/性格/关系/方法论）


class WritingTemplate:
    """写作模板类"""

    # 全站通用「真人感」硬约束：生成时注入，质检时对照
    HUMAN_VOICE_RULES = """
【真人感硬约束 - 违反即不合格】
1. 全程像一个具体的人在跟读者说话，不要像运营填模板、也不要像百科词条。
2. 必须出现第一人称经历：至少 2 处「我…」（例如：我之前 / 我后来才懂 / 我自己偏… / 我合作时…）。
3. 必须有 1 个具体小故事或场景（时间/人物/动作/结果），禁止只有抽象道理。
4. 禁止模板标签和说明书口吻，包括但不限于：
   「可截图金句」「读者可执行步骤」「流量原则」「结论先行」「核心看点」「深度解读」
   「一、二、三要点」式目录腔、「如下所示」「综上所述」「值得注意的是」。
5. 句子要短、可出声读；少用排比堆砌；口头禅、对话、反问可以有，但不要装腔。
6. 结尾用真人会说的话收束（提问/邀请/半句提醒），不要口号式升华。
7. 自检：如果删掉所有「我」，文章还成立且像AI通稿——必须重写。
""".strip()

    # ============ 1. 社会民生类模板 ============
    SOCIAL_TEMPLATES = {
        "name": "社会民生",
        "description": "适合春运、民生、社会热点等新闻",
        "openings": [
            "看到这条新闻的时候，我正在{场景}。",
            "说实话，看到这个数字的时候，我愣了一下。",
            "如果此刻你正在{场景}，你应该已经感受到了。",
            "今天刷到个消息，让我想跟你聊聊。",
            "先问你个问题：{问题}？",
        ],
        "angles": [
            {
                "title": "🔥 这届{主题}，有点猛",
                "content": "先说数据。{数据详情}。我特意查了下对比：{对比数据}。{分析观点}",
            },
            {
                "title": "💡 几个细节值得注意",
                "content": "第一，{细节1}。{分析1}\n\n第二，{细节2}。{分析2}",
            },
            {
                "title": "🎯 这不仅是{事件}，更是{深层意义}",
                "content": "你可能会说，不就是{表面现象}吗？但作为一个长期关注{领域}的人，我看到了不一样的东西。\n\n{核心观点}：\n- {论据1}\n- {论据2}\n- {论据3}",
            },
        ],
        "quotes": [
            "数据是冰冷的，但数据背后的人是温暖的。",
            "每一个数字，都是一个真实的人、一段真实的故事。",
            "看懂了数据，就看懂了这个时代。",
            "宏观是数据，微观是一个个具体的人生。",
        ],
        "endings": [
            "这{数字}{单位}里，有你的那一{量词}吗？评论区聊聊。",
            "你{动作}了吗？还是正在{状态}？",
            "{问题}，你的答案是什么？",
            "写到这儿，突然想听听你的故事。",
        ],
        "style_hints": [
            "用第一人称，像跟朋友聊天",
            "数据要具象化（4200万→地球到月球）",
            "多提'你'，增强代入感",
            "加入个人感受：惊讶、感慨、思考",
        ],
    }

    # ============ 2. 商业财经类模板 ============
    BUSINESS_TEMPLATES = {
        "name": "商业财经",
        "description": "适合财报、市场、商业动态等新闻",
        "openings": [
            "资本市场永远不缺故事，但这个故事有点不一样。",
            "昨晚看到这则消息，我第一时间想的是：{核心问题}",
            "商业世界有个规律：{规律}。这次也不例外。",
            "先抛一个问题：{问题}？看完这篇文章，你会有答案。",
        ],
        "angles": [
            {
                "title": "📊 先看数据",
                "content": "直接上干货：\n\n{数据列表}\n\n这些数字说明什么？",
            },
            {
                "title": "🔍 拆解逻辑",
                "content": "为什么{现象}？我认为有三个原因：\n\n**第一，{原因1}**\n{解释1}\n\n**第二，{原因2}**\n{解释2}\n\n**第三，{原因3}**\n{解释3}",
            },
            {
                "title": "💰 对普通人的影响",
                "content": "你可能会问：这跟我有什么关系？\n\n关系大了。{影响分析}\n\n{具体建议}",
            },
        ],
        "quotes": [
            "商业的本质是创造价值，而非追逐热点。",
            "看懂趋势的人赚钱，看不懂趋势的人买单。",
            "数据不会说谎，但解读数据的人可能会。",
            "最好的投资，是投资自己的认知。",
        ],
        "endings": [
            "你怎么看{事件}？是{观点A}还是{观点B}？",
            "{问题}，欢迎评论区交流。",
            "关于{主题}，你还有什么想了解？留言告诉我。",
        ],
        "style_hints": [
            "逻辑要清晰：数据→分析→结论",
            "专业术语要解释",
            "给出 actionable 的建议",
            "保持客观理性",
        ],
    }

    # ============ 3. 科技数码类模板 ============
    TECH_TEMPLATES = {
        "name": "科技数码",
        "description": "适合新产品、技术突破、行业动态等新闻",
        "openings": [
            "科技圈又出大新闻了！",
            "作为一个{身份}，看到这则消息我{情绪}。",
            "这个产品技术，可能会改变{领域}的格局。",
            "先问个问题：{问题}？答案可能会让你{情绪}。",
        ],
        "angles": [
            {
                "title": "🚀 这是什么？",
                "content": "简单说，{通俗解释}。\n\n技术原理：{原理简述}（不用懂，知道厉害就行）",
            },
            {
                "title": "⚡ 有什么亮点？",
                "content": "我总结了{数字}个核心看点：\n\n{亮点列表}\n\n{深度解读}",
            },
            {
                "title": "🤔 值得买/用吗？",
                "content": "先说结论：{结论}\n\n**适合人群：**\n{适合人群}\n\n**不适合人群：**\n{不适合人群}\n\n**购买建议：**\n{建议}",
            },
        ],
        "quotes": [
            "技术本身不重要，技术带来的改变才重要。",
            "今天的黑科技，是明天的基础设施。",
            "好产品解决痛点，伟大的产品创造需求。",
            "科技的温度，在于它让生活更美好。",
        ],
        "endings": [
            "你会考虑{动作}吗？为什么？",
            "关于这个产品技术，你最关心什么？",
            "{问题}，来评论区聊聊。",
        ],
        "style_hints": [
            "复杂技术要通俗化",
            "多用类比和比喻",
            "给出明确的购买/使用建议",
            "保持对技术的热情",
        ],
    }

    # ============ 4. 生活方式类模板 ============
    LIFESTYLE_TEMPLATES = {
        "name": "生活方式",
        "description": "适合健康、旅行、美食、家居等新闻",
        "openings": [
            "最近发现了一个有趣的现象：{现象}",
            "作为一个{身份}，我必须跟你分享这个。",
            "今天想聊点轻松的：{主题}",
            "先问你：{问题}？",
        ],
        "angles": [
            {
                "title": "🌟 这是什么？",
                "content": "简单来说，{通俗解释}。\n\n我第一次知道的时候，{个人感受}",
            },
            {
                "title": "💡 有什么用？",
                "content": "实际体验下来，我发现{发现}：\n\n**好处1：**{好处1}\n**好处2：**{好处2}\n**好处3：**{好处3}",
            },
            {
                "title": "📝 我的建议",
                "content": "如果你也想{动作}，我有{数字}个建议：\n\n{建议列表}\n\n{注意事项}",
            },
        ],
        "quotes": [
            "生活不是赶路，而是感受路。",
            "最好的生活，是适合自己的生活。",
            "小确幸，才是生活的真谛。",
            "懂得生活的人，更懂得工作的意义。",
        ],
        "endings": [
            "你有什么{主题}的心得？欢迎分享。",
            "{问题}？评论区等你。",
            "如果觉得有用，记得分享给朋友~",
        ],
        "style_hints": [
            "语气轻松自然",
            "多分享个人体验",
            "实用性强，有干货",
            "多用 emoji 增加亲和力",
        ],
    }

    # ============ 5.5 自测对照类模板（反科普）============
    SELF_TEST_TEMPLATES = {
        "name": "自测对照",
        "description": "适合国学、性格、关系、方法论：不教百科，做自测、对照、可转发",
        "openings": [
            "先别急着学概念。问你一个更扎心的问题：{问题}？",
            "很多人收藏了{主题}，却从来没用过一次。今天只做一件事：让你当场能用。",
            "如果你对身边人的第一反应经常是{场景}，这篇文章可能比百科更有用。",
            "我不教你背完{主题}。我只给你一个能当场用的判断框架。",
        ],
        "angles": [
            {
                "title": "🎯 先抛一个能用的锚点",
                "content": "结论先行：{核心锚点}。\n\n你只需要记住这一句，后面所有例子都围着它转。\n\n{为什么比背名词更重要}",
            },
            {
                "title": "🧪 3 道自测题（30 秒）",
                "content": "别看答案，先凭直觉选：\n\n**Q1** {题目1}\nA / B\n\n**Q2** {题目2}\nA / B\n\n**Q3** {题目3}\nA / B\n\n你的倾向大致是：{解读}。这不是算命，是观察习惯的镜子。",
            },
            {
                "title": "⚔️ 一组高能对照",
                "content": "最容易搞混的一对：{对象A} vs {对象B}。\n\n- **{对象A}** 正面：{A正}；反面：{A反}\n- **{对象B}** 正面：{B正}；反面：{B反}\n\n现实场景：{场景对照}\n\n记住反差，比记住定义更有用。",
            },
        ],
        "quotes": [
            "能用的认知，才配得上被转发。",
            "别背完整地图，先拿到今晚就能用的路标。",
            "对照比定义更接近生活。",
            "自测不是结论，是开始观察的开关。",
        ],
        "endings": [
            "你三道题更偏 A 还是 B？评论区回两个字母就行。",
            "把对照那一段转给最想「看懂」的那个人。",
            "今晚就用一次：观察身边一个人的第一反应，再回来告诉我准不准。",
        ],
        "style_hints": [
            "禁止百科体：不写「是什么/起源/分类大全」",
            "开头必须是痛点或自测，不是定义",
            "全文只保留 1 个总模型 + 1 组对照 + 3 道自测",
            "每节末预留可截图金句或对照卡",
            "结尾必须能回两个字或一个选项",
        ],
    }

    # ============ 5. 娱乐休闲类模板 ============
    ENTERTAINMENT_TEMPLATES = {
        "name": "娱乐休闲",
        "description": "适合影视、明星、综艺、八卦等新闻",
        "openings": [
            "吃瓜吃到自己家！",
            "这也太{形容词}了吧！",
            "今天的快乐源泉：{主题}",
            "刚看到这条消息，我{反应}",
        ],
        "angles": [
            {
                "title": "🍉 发生了什么？",
                "content": "快速复盘：{事件经过}\n\n关键信息：\n{信息列表}",
            },
            {
                "title": "🤷 怎么看？",
                "content": "说实话，{观点}。\n\n{分析}\n\n{调侃/吐槽}",
            },
            {
                "title": "💭 延伸思考",
                "content": "这件事背后，其实反映了{深层现象}。\n\n{进一步分析}",
            },
        ],
        "quotes": [
            "娱乐圈永远不缺瓜，缺的是好瓜。",
            "理性吃瓜，快乐加倍。",
            "戏如人生，人生如戏。",
            "吃瓜群众也是群众。",
        ],
        "endings": [
            "你怎么看？站哪边？",
            "{问题}，评论区见！",
            "关注我，吃瓜不迷路~",
        ],
        "style_hints": [
            "轻松调侃，别太严肃",
            "适当玩梗",
            "保持中立，不站队",
            "娱乐至上，开心就好",
        ],
    }

    # 类型映射表
    TEMPLATE_MAP = {
        ArticleType.SOCIAL: SOCIAL_TEMPLATES,
        ArticleType.BUSINESS: BUSINESS_TEMPLATES,
        ArticleType.TECH: TECH_TEMPLATES,
        ArticleType.LIFESTYLE: LIFESTYLE_TEMPLATES,
        ArticleType.ENTERTAINMENT: ENTERTAINMENT_TEMPLATES,
        ArticleType.SELF_TEST: SELF_TEST_TEMPLATES,
    }

    # 类型关键词映射（用于自动识别）
    TYPE_KEYWORDS = {
        ArticleType.SOCIAL: [
            "春运", "交通", "天气", "疫情", "教育", "医疗", "养老", "住房",
            "就业", "收入", "物价", "民生", "社会", "公共", "政策", "法规",
            "事故", "灾害", "救援", "公益", "志愿者", "社区", "家庭"
        ],
        ArticleType.BUSINESS: [
            "财报", "营收", "利润", "股价", "上市", "融资", "投资", "并购",
            "市场", "行业", "企业", "公司", "品牌", "商业", "经济", "金融",
            "房地产", "股市", "基金", "理财", "消费", "零售", "电商"
        ],
        ArticleType.TECH: [
            "科技", "技术", "AI", "人工智能", "芯片", "手机", "电脑", "汽车",
            "互联网", "软件", "硬件", "算法", "数据", "云计算", "5G", "新能源",
            "发布", "新品", "发布会", "升级", "迭代", "创新", "突破"
        ],
        ArticleType.LIFESTYLE: [
            "健康", "养生", "健身", "减肥", "美食", "菜谱", "餐厅", "旅行",
            "旅游", "酒店", "民宿", "家居", "装修", "收纳", "穿搭", "时尚",
            "护肤", "化妆", "读书", "电影", "音乐", "宠物", "植物"
        ],
        ArticleType.ENTERTAINMENT: [
            "明星", "演员", "歌手", "综艺", "电视剧", "电影", "票房", "导演",
            "娱乐", "八卦", "绯闻", "恋情", "结婚", "离婚", "出轨", "爆料",
            "网红", "主播", "直播", "短视频", "吐槽", "吃瓜", "爆料"
        ],
        ArticleType.SELF_TEST: [
            "星宿", "二十八宿", "四象", "命理", "性格", "MBTI", "人格", "自测",
            "测试", "对照", "正反面", "看人", "识人", "关系", "沟通", "国学",
            "易经", "八字", "生肖", "五行", "情商", "边界感", "方法论", "模型",
            "要点", "看懂", "记住", "区别", "怎么判断", "值不值得"
        ],
    }

    @classmethod
    def detect_article_type(cls, title: str, summary: str = "") -> ArticleType:
        """
        根据标题和摘要自动识别文章类型

        Args:
            title: 文章标题
            summary: 文章摘要

        Returns:
            文章类型
        """
        text = f"{title} {summary}".lower()

        scores = {}
        for article_type, keywords in cls.TYPE_KEYWORDS.items():
            score = sum(1 for keyword in keywords if keyword.lower() in text)
            scores[article_type] = score

        # 返回得分最高的类型，如果都为0则返回社会民生
        if max(scores.values()) == 0:
            return ArticleType.SOCIAL

        return max(scores, key=scores.get)

    @classmethod
    def get_template(cls, article_type: ArticleType) -> Dict[str, Any]:
        """
        获取指定类型的模板

        Args:
            article_type: 文章类型

        Returns:
            模板字典
        """
        return cls.TEMPLATE_MAP.get(article_type, cls.SOCIAL_TEMPLATES)

    @classmethod
    def generate_article_prompt(
        cls,
        title: str,
        summary: str,
        source: str,
        article_type: ArticleType = None
    ) -> str:
        """
        生成AI写作提示词 - 专业自媒体创作者角度
        
        优化要点：
        1. 强调标题创作技巧和传播性
        2. 提供具体的内容框架和钩子写法
        3. 强调情绪调动和共鸣感
        4. 给出可操作的结构指导
        
        Args:
            title: 新闻标题
            summary: 新闻摘要
            source: 新闻来源
            article_type: 文章类型（可选，自动识别）

        Returns:
            AI提示词
        """
        import re
        
        # 清理摘要（移除HTML标签、"查看全文"等无用文本）
        def clean_summary(text: str) -> str:
            if not text:
                return ""
            # 移除HTML标签
            text = re.sub(r'<[^>]+>', '', text)
            # 移除"查看全文"、"展开全文"、"阅读更多"等
            text = re.sub(r'(查看全文|展开全文|阅读更多|点击查看|全文|更多详情|复制链接|打开APP).*', '', text, flags=re.IGNORECASE)
            # 移除日期标记
            text = re.sub(r'^[📅🗓⏰]\s*', '', text)
            # 移除作者信息
            text = re.sub(r'[作著]者[：:]\s*\S+', '', text)
            # 移除"..."结尾的截断标记
            text = re.sub(r'\.\.\.$', '...', text)
            # 清理多余空白
            text = re.sub(r'\s+', ' ', text).strip()
            return text
        
        clean_sum = clean_summary(summary)
        if not clean_sum:
            clean_sum = title

        if article_type is None:
            article_type = cls.detect_article_type(title, clean_sum)

        template = cls.get_template(article_type)
        
        # 提取关键词用于标题创作
        keywords = cls._extract_keywords(title)

        # 自测对照类：反百科，优先社交货币与可行动
        if article_type == ArticleType.SELF_TEST:
            prompt = f"""基于以下素材创作「可自测、可对照、可转发」的公众号文章（禁止百科体）：

【原始素材】
标题：{title}
内容：{clean_sum}
来源：{source}
类型：{template['name']}

{cls.HUMAN_VOICE_RULES}

【内容取舍 - 必须遵守】
1. 读者要的不是「学会全部概念」，而是「今晚能判断一个人/一件事」
2. 禁止写成词条：不写起源、完整列表、逐条定义、历史沿革
3. 全文只保留 **1 个总锚点 + 3 道自测 + 1 组高能对照**
4. 对照要用口语讲清楚正反面与口头禅，不要贴「可截图」标签；需要金句就自然写进段落里
5. 配图预期：封面 1 + 正文 3（总模型 / 自测 / 对照），用小标题把三块钉死，但小标题也要像人话

【标题创作 - 三选一最优】
1. 反常识：记全没用，但记住 X 就能…
2. 自测：3 道题看出你更像…
3. 对照：为什么总把 A 和 B 搞混 / 看错人
禁止纯科普标题如「一文看懂」「全面解析」「是什么」
关键词参考：{keywords}

【结构 - 像在讲自己的经历】
**开头（80-120字）**
用你自己或身边人的尴尬场景切入，不解释名词。
参考语气：{random.choice(template['openings'])}

**正文三节（小标题用真人会说的话，不要「第一要点」）**
{chr(10).join(f"- 对应意图：{angle['title']}（改写成自然小标题）" for angle in template['angles'])}
每一节都要有「我…」的经历或观察，再落到读者能用的判断。

**结尾（40-70字）**
必须能用「两个字母 / 一个选项」回复，语气像聊天收尾。
参考：{random.choice(template['endings'])}

【风格】
{chr(10).join(f"- {h}" for h in template['style_hints'])}
- 短段落，手机可读；有态度，不装权威

【输出】
- Markdown；字数 1000-1500
- 第一行是标题，不加「标题：」前缀
- 三个正文小标题清晰，便于配图落在节后

开始创作："""
            return prompt

        prompt = f"""基于以下素材创作有真人感的公众号文章：

【原始素材 - 必须基于以下内容创作，不能偏离】
标题：{title}
内容：{clean_sum}
来源：{source}
类型：{template['name']}

{cls.HUMAN_VOICE_RULES}

【强制要求 - 违反会导致内容不合格】
1. **必须基于上述原始素材创作** - 文章必须围绕这个具体新闻事件展开，不能写成通用模板
2. **开头必须引用具体新闻** - 第一段必须提及"{title[:20]}..."这个具体事件，建立关联
3. **必须引用原文信息** - 正文必须包含原文的具体数据、事实、观点，不能全是泛泛而谈
4. **针对性分析** - 分析必须针对这个具体事件，不是通用的"近年来..."
5. **禁止套话** - 禁止使用"随着时代的发展""在这个信息爆炸的时代"等万能开头

【内容关联性检查】
写完后请自检：如果去掉原标题，读者能看出这是针对哪个具体事件写的吗？如果不能，请重写。

【标题创作 - 必须做到】
从以下角度创作3个备选标题，选择最佳：

1. **悬念式标题**（制造好奇）
   - "我以为...没想到..."
   - "看完这个数据，我沉默了"
   - "真相可能会让你意外"

2. **数字式标题**（具体可信）
   - "3个真相"、"5个方法"
   - "87%的人不知道"
   - "超过4200万次"

3. **情绪式标题**（引发共鸣）
   - "扎心了"
   - "太真实了"
   - "细思极恐"

关键词参考：{keywords}

【内容结构 - 严格遵循】

**一、开头钩子（100-150字）**
必须包含：
- 场景代入："看到这条消息的时候，我正在..."
- 情绪共鸣："说实话，看到这个我有点震惊/担心/好奇..."
- 价值预告："今天我想跟你聊聊这背后的真相"

参考风格：{random.choice(template['openings'])}

**二、正文展开（3-4节，每节200-300字）**
{chr(10).join(f"第{i+1}节 {angle['title']}" for i, angle in enumerate(template['angles']))}

每节要求：
- 先亮观点，再给数据/案例
- 加入洞察："很多人没注意到的是..."
- 段落不超过3行，适合手机阅读

**三、金句提炼（1-2句）**
参考风格：
{chr(10).join(f"- {q}" for q in template['quotes'][:3])}

要求：朗朗上口，适合转发和截图

**四、互动结尾（50-80字）**
参考方向：
- "你怎么看？是A还是B？"
- "欢迎在评论区分享你的故事"
- "关于这个话题，下期深入聊聊..."

参考风格：{random.choice(template['endings'])}

【写作风格检查清单】
✓ 至少两处「我…」的真实经历或判断，不是空泛的「笔者认为」
✓ 用"你"对话，但不要连续说教
✓ 关键事实写清楚，少用空形容词
✓ 避免"震惊""重磅"等夸张词
✓ 有观点、有态度；金句如果有，嵌在段落里，不要单独贴标签

【质量自检】
- 出声读一段，像不像你会发给朋友的文字？
- 删掉所有「我」之后，是不是立刻变成AI通稿？
- 有没有一个具体场景，而不是只有道理？
- 结尾能不能让人回一句人话？

【输出要求】
- Markdown格式
- 字数：1200-1800字
- 标题放第一行，不加"标题："前缀
- 语言自然，像真人写作

开始创作："""

        return prompt
    
    @classmethod
    def _extract_keywords(cls, title: str) -> str:
        """提取标题关键词用于创作参考"""
        import re
        
        # 提取2-5字的关键词
        keywords = []
        stop_words = ['的', '了', '是', '在', '我', '有', '和', '就', '不', '人', 
                      '都', '一', '一个', '这个', '那个', '今天', '现在']
        
        for i in range(len(title)):
            for j in range(i+2, min(i+6, len(title)+1)):
                word = title[i:j]
                if word not in stop_words:
                    keywords.append(word)
        
        # 去重取前5个
        unique = list(dict.fromkeys(keywords))[:5]
        return "、".join(unique) if unique else title[:15]

    @classmethod
    def get_all_template_info(cls) -> List[Dict[str, str]]:
        """获取所有模板信息"""
        return [
            {
                "type": t.value,
                "name": cls.TEMPLATE_MAP[t]["name"],
                "description": cls.TEMPLATE_MAP[t]["description"],
            }
            for t in ArticleType
        ]


# 便捷函数
def detect_type(title: str, summary: str = "") -> str:
    """检测文章类型"""
    return WritingTemplate.detect_article_type(title, summary).value


def generate_prompt(title: str, summary: str, source: str, article_type: str = None) -> str:
    """生成写作提示词"""
    if article_type:
        t = ArticleType(article_type)
    else:
        t = None
    return WritingTemplate.generate_article_prompt(title, summary, source, t)


def get_template_list() -> List[Dict[str, str]]:
    """获取模板列表"""
    return WritingTemplate.get_all_template_info()


# 导出服务实例（供其他模块使用）
writing_template_service = WritingTemplate