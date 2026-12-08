"""违禁词分级种子词库（原始出处标注）。

block 级：法律/平台规范明文禁止，发布闸门直接拦截。
review 级：灰色营销词，不必然违规但易限流，编辑器高亮提示、发布放行。

出处：
- 广告法：全国人大《中华人民共和国广告法》第九条（绝对化用语）、第十七条等
- 微信平台规范：《微信公众平台运营规范》4.x（诱导/夸大/欺诈类）
- 医疗功效：广告法第十六条 + 平台医疗内容规则（无资质不得宣称功效）
"""

SEED_WORDS: list[dict] = [
    # ── 广告法第九条 绝对化用语（block）──
    {"word": "最佳", "level": "block", "source": "广告法", "note": "第九条：国家级/最高级/最佳等用语"},
    {"word": "最好", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "最优", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "最高级", "level": "block", "source": "广告法", "note": "第九条明文列举"},
    {"word": "国家级", "level": "block", "source": "广告法", "note": "第九条明文列举"},
    {"word": "世界级", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "全球第一", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "全网第一", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "销量第一", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "行业第一", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "第一名", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "顶级", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "极品", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "第一品牌", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "独一无二", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "史无前例", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},
    {"word": "万能", "level": "block", "source": "广告法", "note": "第九条绝对化用语"},

    # ── 广告法第十七条 医疗/功效宣称（block，无资质）──
    {"word": "包治百病", "level": "block", "source": "医疗功效", "note": "广告法第十七条+医疗内容规范"},
    {"word": "根治", "level": "block", "source": "医疗功效", "note": "无资质不得宣称治愈"},
    {"word": "治愈率", "level": "block", "source": "医疗功效", "note": "医疗广告禁用疗效数据"},
    {"word": "有效率", "level": "block", "source": "医疗功效", "note": "医疗广告禁用疗效数据"},
    {"word": "药到病除", "level": "block", "source": "医疗功效", "note": "功效承诺"},
    {"word": "无效退款", "level": "block", "source": "医疗功效", "note": "功效承诺类"},
    {"word": "立竿见影", "level": "review", "source": "医疗功效", "note": "功效暗示，非医疗文亦属夸大"},

    # ── 投资理财承诺收益（block）──
    {"word": "保本", "level": "block", "source": "广告法", "note": "金融广告不得承诺收益/保本"},
    {"word": "保收益", "level": "block", "source": "广告法", "note": "金融广告禁语"},
    {"word": "稳赚不赔", "level": "block", "source": "广告法", "note": "收益承诺"},
    {"word": "零风险", "level": "block", "source": "广告法", "note": "风险误导"},
    {"word": "躺赚", "level": "block", "source": "风险灰色词", "note": "投资收益暗示，平台严打"},
    {"word": "暴富", "level": "block", "source": "风险灰色词", "note": "夸大收益"},
    {"word": "一夜暴富", "level": "block", "source": "风险灰色词", "note": "夸大收益"},

    # ── 微信平台运营规范 诱导类（block）──
    {"word": "点击领取", "level": "block", "source": "微信平台规范", "note": "运营规范4.9诱导行为"},
    {"word": "转发抽奖", "level": "block", "source": "微信平台规范", "note": "运营规范4.9诱导分享"},
    {"word": "分享领红包", "level": "block", "source": "微信平台规范", "note": "诱导分享+现金诱导"},
    {"word": "不转不是", "level": "block", "source": "微信平台规范", "note": "运营规范4.9胁迫诱导"},
    {"word": "关注领取", "level": "block", "source": "微信平台规范", "note": "诱导关注"},

    # ── 灰色营销词（review，高亮放行）──
    {"word": "免费领取", "level": "review", "source": "风险灰色词", "note": "易触发营销判定"},
    {"word": "限时免费", "level": "review", "source": "风险灰色词", "note": "营销紧迫感词"},
    {"word": "仅此一天", "level": "review", "source": "风险灰色词", "note": "虚假紧迫感"},
    {"word": "错过再等一年", "level": "review", "source": "风险灰色词", "note": "虚假紧迫感"},
    {"word": "内部渠道", "level": "review", "source": "风险灰色词", "note": "暗示违规获取"},
    {"word": "独家揭秘", "level": "review", "source": "风险灰色词", "note": "标题党夸大"},
    {"word": "翻墙", "level": "block", "source": "风险灰色词", "note": "违法工具相关"},
    {"word": "VPN", "level": "review", "source": "风险灰色词", "note": "技术语境 vs 违规语境需人工判断"},
    {"word": "破解版", "level": "block", "source": "风险灰色词", "note": "侵权内容"},
    {"word": "盗版", "level": "block", "source": "风险灰色词", "note": "侵权内容"},
    {"word": "激活码", "level": "review", "source": "风险灰色词", "note": "可能涉软件盗版语境"},
]
