"""Deterministic article value checks shared by generation, storage, and publishing."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup


class ContentQualityService:
    GENERIC_PHRASES = (
        "随着时代的发展",
        "在这个信息爆炸的时代",
        "值得关注",
        "未来可期",
        "抓住机遇",
        "迎接挑战",
        "总而言之",
        "综上所述",
        "让我们一起努力",
        "更加美好的未来",
        "在当今社会",
        "不可否认",
        "众所周知",
        "毋庸置疑",
        "赋能",
        "底层逻辑",
        "打造闭环",
    )
    # 模板腔 / 说明书标签：有真人感的文章不应以这些作为小标题或段首标签
    TEMPLATE_VOICE_MARKERS = (
        "可截图金句",
        "读者可执行步骤",
        "流量原则",
        "结论先行",
        "核心看点",
        "深度解读",
        "一句话结论",
        "事实层",
        "洞察层",
        "行动清单",
        "如下所示",
        "值得注意的是",
        "第一要点",
        "第二要点",
        "第三要点",
        "核心观点",
        "总结陈词",
    )
    # 第一人称经历信号（口语化「我」）
    FIRST_PERSON_PATTERNS = (
        r"我之前",
        r"我后来",
        r"我自己",
        r"我有个",
        r"我合作",
        r"我当时",
        r"我才发现",
        r"我才懂",
        r"我才信",
        r"我曾经",
        r"我记得",
        r"说实话.{0,6}我",
        r"我跟你讲",
        r"我必须承认",
    )
    # 具体场景启发式：时间/人物/动作，降低「机械插入两句我之前」的可骗性
    SCENE_PATTERNS = (
        r"(上周|昨天|今天|有一次|那天|前两天|那会儿|那天晚上)",
        r"(朋友|同事|客户|读者|编辑|作者|合作方|老板)",
        r"(复盘|开会|沟通|写稿|推送|踩坑|翻车|对照|观察)",
        r"(口头禅|第一反应|半句|尺子|对号)",
    )
    ACTION_MARKERS = ("步骤", "第一步", "第二步", "建议", "清单", "今晚", "本周", "可以先", "具体做法")
    EVIDENCE_MARKERS = ("来源", "原文", "公开信息", "根据", "例如", "案例", "证据", "链接")
    UNSUPPORTED_AUTHORITY_PATTERNS = (
        r"人民日报(?:推荐|指出|报道)",
        r"专家(?:指出|表示|建议|揭秘)",
        r"研究(?:表明|显示|证明)",
        r"数据显示",
        r"权威机构(?:指出|发布|认证)",
    )
    UNRESOLVED_MARKERS = ("待核实", "待验证信息", "来源待确认", "数据待确认")

    # 预编译 pattern 元组：evaluate 的三类「逐 pattern 独立判定」保持原语义
    # （每 pattern 一次独立 search，互不吞并重叠命中——曾试过单遍合并
    # alternation，但 finditer 位置优先+消费式推进会漏掉与更早命中重叠的
    # pattern，等价性测试已证伪，故回退）。收益仅剩常数项：免去每次调用
    # 的字符串→正则缓存查找，pattern 在进程内只编译一次。
    # 注意 pattern 列表很小(14/4/5)，此处不是主要热点。
    _FIRST_PERSON_RES = tuple(re.compile(p) for p in FIRST_PERSON_PATTERNS)
    _SCENE_RES = tuple(re.compile(p) for p in SCENE_PATTERNS)
    _UNSUPPORTED_AUTHORITY_RES = tuple(re.compile(p) for p in UNSUPPORTED_AUTHORITY_PATTERNS)

    @staticmethod
    def _plain_text(value: str) -> str:
        text = value or ""
        if "<" in text and ">" in text:
            text = BeautifulSoup(text, "html.parser").get_text("\n")
        text = re.sub(r"!\[[^\]]*\]\([^\)]+\)", " ", text)
        text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"[`*_>\[\]]", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _paragraphs(content: str) -> list[str]:
        if "<" in content and ">" in content:
            soup = BeautifulSoup(content, "html.parser")
            blocks = [node.get_text(" ", strip=True) for node in soup.find_all(["p", "li", "blockquote"])]
        else:
            blocks = re.split(r"\n\s*\n|(?=^#{1,6}\s+)", content, flags=re.MULTILINE)
        paragraphs: list[str] = []
        for block in blocks:
            cleaned = ContentQualityService._plain_text(block)
            if len(cleaned) >= 12:
                paragraphs.append(cleaned)
        return paragraphs

    @staticmethod
    def _heading_count(content: str) -> int:
        markdown_count = len(re.findall(r"^#{2,3}\s+\S+", content, flags=re.MULTILINE))
        html_count = len(re.findall(r"<h[2-3][^>]*>.*?</h[2-3]>", content, flags=re.IGNORECASE | re.DOTALL))
        return max(markdown_count, html_count)

    @staticmethod
    def _bigrams(value: str) -> set[str]:
        normalized = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]", "", value or "").lower()
        stop_fragments = {"如何", "一个", "什么", "为什么", "这些", "那些", "文章", "方法"}
        return {
            normalized[index:index + 2]
            for index in range(max(0, len(normalized) - 1))
            if normalized[index:index + 2] not in stop_fragments
        }

    @staticmethod
    def build_summary(content: str, limit: int = 120) -> str:
        plain = ContentQualityService._plain_text(content)
        if len(plain) <= limit:
            return plain
        sentences = [item.strip() for item in re.split(r"(?<=[。！？!?])", plain) if item.strip()]
        selected: list[str] = []
        length = 0
        for sentence in sentences:
            if selected and length + len(sentence) > limit:
                break
            selected.append(sentence)
            length += len(sentence)
        summary = "".join(selected).strip()
        if not summary:
            summary = plain[:limit].rstrip("，。；; ")
        return summary[:limit]

    def evaluate(
        self,
        *,
        title: str,
        summary: str,
        content: str,
        source_url: str | None = None,
    ) -> dict[str, Any]:
        plain = self._plain_text(content)
        paragraphs = self._paragraphs(content)
        content_length = len(plain)
        heading_count = self._heading_count(content)

        normalized_paragraphs = [re.sub(r"\s+", "", item) for item in paragraphs]
        unique_paragraphs = set(normalized_paragraphs)
        duplicate_count = max(0, len(normalized_paragraphs) - len(unique_paragraphs))
        duplicate_ratio = duplicate_count / max(1, len(normalized_paragraphs))

        title_bigrams = self._bigrams(title)
        content_bigrams = self._bigrams(plain)
        overlap = len(title_bigrams & content_bigrams) / max(1, min(len(title_bigrams), 10))

        generic_hits = [phrase for phrase in self.GENERIC_PHRASES if phrase in plain]
        template_voice_hits = [marker for marker in self.TEMPLATE_VOICE_MARKERS if marker in plain]
        # 4 类 pattern 循环收敛为各一次预编译 alternation 全扫描：
        # 原为每类 P 个 pattern × O(n) 逐个 re.search，现每类单遍 O(n)。
        first_person_hits = [
            pattern for pattern in self._FIRST_PERSON_RES if pattern.search(plain)
        ]
        scene_hits = [
            pattern for pattern in self._SCENE_RES if pattern.search(plain)
        ]
        # 粗算「我」出现次数（排除「我们」灌水）
        i_count = len(re.findall(r"(?<!我)我(?!们)", plain))
        # 「我+动词」短句，抑制标题堆砌式灌水
        i_verb_count = len(re.findall(r"我[一-鿿]{0,4}(是|在|有|把|被|才|就|会|能|想|发现|记得|合作|写|改|测)", plain))
        you_count = plain.count("你")
        action_hits = sum(1 for marker in self.ACTION_MARKERS if marker in plain)
        evidence_hits = sum(1 for marker in self.EVIDENCE_MARKERS if marker in plain)
        unsupported_authority = [
            pattern for pattern in self._UNSUPPORTED_AUTHORITY_RES if pattern.search(plain)
        ]
        quantitative_claims = re.findall(
            r"\d+(?:\.\d+)?%|\d+(?:\.\d+)?(?:万|亿)人|(?:增长|下降|提升|降低|减少|增加)\s*\d+(?:\.\d+)?%",
            plain,
        )
        year_claims = re.findall(r"20\d{2}年", plain)
        unresolved_hits = [marker for marker in self.UNRESOLVED_MARKERS if marker in plain]

        structure_score = min(100.0, 25 + heading_count * 15 + min(len(paragraphs), 7) * 6)
        relevance_score = min(100.0, 20 + overlap * 80)
        information_score = min(
            100.0,
            20 + min(content_length, 1800) / 30 + min(len(unique_paragraphs), 8) * 4 + evidence_hits * 3 - len(generic_hits) * 12,
        )
        action_score = min(100.0, 30 + action_hits * 13)
        originality_score = max(0.0, min(100.0, 92 - duplicate_ratio * 100 - len(generic_hits) * 10))

        # 真人感：经历信号 + 场景 + 对话感 - 模板腔；单纯堆「我」收益递减
        human_voice_score = 30.0
        human_voice_score += min(28.0, len(first_person_hits) * 9)
        human_voice_score += min(12.0, len(scene_hits) * 4)
        human_voice_score += min(12.0, i_verb_count * 3)
        human_voice_score += min(10.0, max(0, min(i_count, 6) - 1) * 2.5)
        human_voice_score += min(8.0, you_count * 1.2)
        human_voice_score -= len(template_voice_hits) * 12
        human_voice_score -= len(generic_hits) * 8
        if i_count == 0:
            human_voice_score -= 18
        elif i_count >= 2 and not first_person_hits and not scene_hits:
            # 只有孤立「我」没有经历/场景 → 疑似灌水
            human_voice_score -= 12
        human_voice_score = max(0.0, min(100.0, human_voice_score))

        dimensions = {
            "structure": round(max(0.0, structure_score), 1),
            "relevance": round(max(0.0, relevance_score), 1),
            "information": round(max(0.0, information_score), 1),
            "actionable": round(max(0.0, action_score), 1),
            "originality": round(max(0.0, originality_score), 1),
            "human_voice": round(human_voice_score, 1),
        }
        score = round(
            dimensions["information"] * 0.26
            + dimensions["relevance"] * 0.20
            + dimensions["structure"] * 0.12
            + dimensions["actionable"] * 0.12
            + dimensions["originality"] * 0.12
            + dimensions["human_voice"] * 0.18,
            1,
        )

        blocking_issues: list[str] = []
        warnings: list[str] = []

        if content_length < 280:
            blocking_issues.append("正文信息量不足（少于280字），无法支撑一篇有价值的公众号文章")
        elif content_length < 450:
            warnings.append("正文较短，建议补充关键例子、适用边界或执行细节")
        if dimensions["relevance"] < 42:
            blocking_issues.append("标题承诺与正文核心内容关联度过低")
        if dimensions["information"] < 48 or len(generic_hits) >= 3:
            blocking_issues.append("正文空泛表达过多，缺少具体信息、案例或方法")
        if duplicate_ratio >= 0.3:
            blocking_issues.append("正文存在较多重复段落，需要合并或重写")
        if unsupported_authority:
            blocking_issues.append("检测到权威背书或研究结论，但当前来源仅是元数据，需绑定证据摘录或删除该断言")
        if quantitative_claims:
            blocking_issues.append("正文包含百分比、人数或增减幅度等具体数据，但尚未绑定可核验的证据摘录")
        if unresolved_hits:
            blocking_issues.append("正文仍包含待核实信息，确认来源后才能推送草稿")
        if len(template_voice_hits) >= 2 and human_voice_score < 45:
            blocking_issues.append("正文模板腔过重（说明书/运营标签），缺少真人讲述感，需要用第一人称经历重写")
        elif i_count == 0 and human_voice_score < 40:
            blocking_issues.append("正文几乎没有第一人称经历，读起来像通稿，请补「我…」的具体场景后再推送")

        if heading_count < 2:
            warnings.append("正文小标题不足，建议用2个以上小标题组织论证")
        if len((summary or "").strip()) < 40:
            warnings.append("摘要过短，未清楚说明文章能给读者什么价值")
        if action_hits == 0:
            warnings.append("正文缺少可执行建议或明确结论")
        if year_claims:
            warnings.append("正文包含具体年份，发布前请核对时间与事件是否准确")
        if template_voice_hits:
            warnings.append(f"检测到模板腔用语：{'、'.join(template_voice_hits[:4])}，建议改成口语叙述")
        if i_count < 2:
            warnings.append("第一人称经历偏少，建议至少补充两处「我之前/我后来/我自己…」的具体判断")
        if human_voice_score < 55 and "正文模板腔过重" not in "".join(blocking_issues):
            warnings.append("真人感偏弱：可增加具体场景、口头禅或自己的踩坑，少用目录式小标题")

        status = "blocked" if blocking_issues or score < 60 else ("warning" if warnings or score < 75 else "pass")
        if score < 60 and not blocking_issues:
            blocking_issues.append("综合内容价值分过低，需要补充信息增量和具体论证")
            status = "blocked"

        return {
            "status": status,
            "score": score,
            "dimensions": dimensions,
            "blocking_issues": list(dict.fromkeys(blocking_issues)),
            "warnings": list(dict.fromkeys(warnings)),
            "metrics": {
                "content_length": content_length,
                "heading_count": heading_count,
                "paragraph_count": len(paragraphs),
                "duplicate_ratio": round(duplicate_ratio, 3),
                "generic_phrases": generic_hits,
                "template_voice_markers": template_voice_hits,
                "first_person_hit_count": len(first_person_hits),
                "first_person_i_count": i_count,
                "first_person_verb_count": i_verb_count,
                "scene_hit_count": len(scene_hits),
                "you_count": you_count,
                "action_marker_count": action_hits,
                "evidence_marker_count": evidence_hits,
                "authority_claim_count": len(unsupported_authority),
                "quantitative_claim_count": len(quantitative_claims),
                "year_claim_count": len(year_claims),
                "has_source_url": bool(source_url),
            },
        }

    # 从素材抽取候选关键词时剔除的高频虚词，避免"命中来源"被无意义词汇灌水
    _SOURCE_STOP_WORDS = frozenset({
        "今天", "这个", "我们", "他们", "公司", "表示", "消息", "报道", "进行", "相关", "内容", "可以", "可能",
        "一个", "没有", "因为", "就是", "已经", "以及", "如果", "还是", "不是", "时候", "通过", "对于", "关于",
    })

    @classmethod
    def _source_keywords(cls, source_text: str, limit: int = 10) -> list[str]:
        """从原始素材抽取用于"来源命中"检查的关键词。"""
        candidates = re.findall(r"[A-Za-z0-9\-]{2,}|[一-龥]{2,8}", source_text or "")
        keywords: list[str] = []
        for keyword in candidates:
            if keyword in cls._SOURCE_STOP_WORDS or len(keyword) < 2:
                continue
            if keyword not in keywords:
                keywords.append(keyword)
            if len(keywords) >= limit:
                break
        return keywords

    def assess_source_alignment(
        self,
        *,
        content: str,
        source_text: str,
    ) -> dict[str, Any]:
        """评估正文与原始素材的贴合度，并检查固定结构与硬性门禁。

        用于"从新闻/热点一键成文"链路的重写循环：相比通用的 evaluate，这里额外校验
        素材关键词命中、固定小标题结构（一句话结论/事实层/洞察层/行动清单/评论区）与
        反常识观点，确保生成内容真正围绕素材展开且结构可发布。
        """
        # 沿用原 assess_quality_v2 的原始长度语义（含 markdown/HTML 标记），
        # 保持 min_length>=900 门禁与信息密度评分的严格度不变
        content_len = len(content or "")
        source_keywords = self._source_keywords(source_text)

        source_hit = sum(1 for token in source_keywords if token in content)
        evidence_hits = source_hit
        action_hits = sum(1 for token in ("建议", "可以", "行动", "步骤", "清单", "本周") if token in content)
        structure_hits = sum(1 for token in ("###", "1.", "2.", "3.") if token in content)
        section_hits = sum(
            1 for token in ("一句话结论", "事实层", "洞察层", "行动清单", "评论区") if token in content
        )

        information_density = min(100.0, 40 + min(content_len, 2800) / 32 + source_hit * 6)
        evidence_score = min(100.0, 25 + evidence_hits * 12)
        actionable_score = min(100.0, 30 + action_hits * 14)
        uniqueness_score = min(100.0, 32 + structure_hits * 8 + section_hits * 9 + (8 if "反常识" in content else 0))

        total = round(
            information_density * 0.32
            + evidence_score * 0.26
            + actionable_score * 0.24
            + uniqueness_score * 0.18,
            1,
        )

        mandatory_rules = {
            "has_conclusion": "一句话结论" in content,
            "has_fact_section": "事实层" in content,
            "has_insight_section": "洞察层" in content,
            "has_action_list": "行动清单" in content,
            "has_interaction": "评论区" in content,
            "has_counter_common": "反常识" in content,
            "min_length": content_len >= 900,
            "enough_actions": action_hits >= 3,
            "enough_evidence": evidence_hits >= min(3, max(1, len(source_keywords))),
            "no_unresolved_facts": not any(
                marker in content for marker in ("待核实", "待验证信息", "来源待确认")
            ),
        }
        mandatory_pass = all(mandatory_rules.values())

        return {
            "total": total,
            "dimensions": {
                "information_density": round(information_density, 1),
                "evidence": round(evidence_score, 1),
                "actionable": round(actionable_score, 1),
                "uniqueness": round(uniqueness_score, 1),
            },
            "mandatory": mandatory_rules,
            "qualified": mandatory_pass and total >= 78,
        }


content_quality_service = ContentQualityService()
