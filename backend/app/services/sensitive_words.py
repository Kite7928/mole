"""敏感词分级审查服务。

旧实现是无差别替换表（会把「微信/AI/免费」整词替换，公众号文章无法正常写作），
且发布闸门全量拦截。重写为分级体系：

- block  级：法律/平台规范明文禁止 → 发布闸门拦截
- review 级：灰色营销词 → 编辑器高亮提示，发布放行

词库唯一权威数据源是 sensitive_word_lexicon 表（种子迁移自
app/services/sensitive_seed_words.py，全部标注原始出处）。
无 DB 会话时回退到种子词库，保证旧调用点（统一 AI /check-sensitive 等）不破。

匹配用 DFA（前缀树）自动机：O(len(text))，一次扫描返回全部命中，
替代旧的逐词 str.replace/in 链。
"""

from __future__ import annotations

from typing import Dict, List

from ..core.logger import logger
from .sensitive_seed_words import SEED_WORDS

# 兼容旧导入：unified_ai_advanced 的 /check-sensitive 端点仍读这张映射
LEGACY_SOFT_REPLACEMENTS: Dict[str, str] = {
    "免费领取": "点击了解",
    "限时免费": "限时开放",
    "独家揭秘": "深度解读",
    "翻墙": "跨境访问",
    "破解版": "替代方案",
    "盗版": "非授权版本",
}


class _DFA:
    """前缀树自动机：一次扫描命中最长词。"""

    __slots__ = ("_root", "_words")

    def __init__(self) -> None:
        self._root: dict = {}
        self._words: set[str] = set()

    def add(self, word: str) -> None:
        word = (word or "").strip()
        if not word or word in self._words:
            return
        self._words.add(word)
        node = self._root
        for ch in word:
            node = node.setdefault(ch, {})
        node["\x00"] = word

    def scan(self, text: str) -> List[str]:
        if not text:
            return []
        found: List[str] = []
        seen: set[str] = set()
        n = len(text)
        for i in range(n):
            node = self._root
            j = i
            last_hit = ""
            while j < n:
                node = node.get(text[j])
                if node is None:
                    break
                hit = node.get("\x00")
                if hit:
                    last_hit = hit
                j += 1
            if last_hit and last_hit not in seen:
                seen.add(last_hit)
                found.append(last_hit)
        return found


class SensitiveLexiconService:
    """分级违禁词检测：block 拦截 / review 提示。"""

    def __init__(self) -> None:
        self._dfa_by_level: Dict[str, _DFA] = {"block": _DFA(), "review": _DFA()}
        self._fallback_words: List[dict] = [dict(w) for w in SEED_WORDS]
        for item in self._fallback_words:
            self._dfa_by_level[item["level"]].add(item["word"])
        self._loaded_from_db = False

    # ── 词库加载 ──────────────────────────────────────────
    def reload_from_db(self, rows: List[dict]) -> None:
        """用 DB 词库行重建自动机。rows: [{word, level, source, note}]"""
        dfa: Dict[str, _DFA] = {"block": _DFA(), "review": _DFA()}
        words: List[dict] = []
        for row in rows:
            word = str(row.get("word") or "").strip()
            level = str(row.get("level") or "").strip()
            if not word or level not in dfa:
                continue
            dfa[level].add(word)
            words.append({
                "word": word,
                "level": level,
                "source": row.get("source") or "自定义",
                "note": row.get("note"),
            })
        if not words:
            logger.warning("敏感词库 DB 行为空，保留种子词库")
            return
        self._dfa_by_level = dfa
        self._fallback_words = words
        self._loaded_from_db = True
        logger.info("敏感词库已从 DB 加载 %s 条", len(words))

    @property
    def loaded_from_db(self) -> bool:
        return self._loaded_from_db

    # ── 检测 ──────────────────────────────────────────────
    def scan(self, content: str) -> dict:
        """返回分级检测结果。

        Returns:
            {"block": [词...], "review": [词...], "blocked": bool}
        """
        blocked = self._dfa_by_level["block"].scan(content or "")
        review = self._dfa_by_level["review"].scan(content or "")
        # review 里去掉与 block 重复的（同词只报最严级别）
        review = [w for w in review if w not in set(blocked)]
        return {"block": blocked, "review": review, "blocked": bool(blocked)}

    def check(self, content: str) -> List[str]:
        """兼容旧签名：返回全部命中词（block 在前）。"""
        result = self.scan(content)
        return result["block"] + result["review"]

    def describe(self, words: List[str]) -> List[dict]:
        """给命中词补来源与级别（编辑器高亮用）。"""
        index = {w["word"]: w for w in self._fallback_words}
        out = []
        for word in words:
            meta = index.get(word) or {}
            out.append({
                "word": word,
                "level": meta.get("level", "review"),
                "source": meta.get("source", "未知"),
                "note": meta.get("note"),
            })
        return out


sensitive_lexicon_service = SensitiveLexiconService()


# ── 旧接口兼容层（unified_ai_advanced.py / wechat.py 现调用点不破）──
def check_sensitive_words(content: str) -> List[str]:
    """检测内容命中的违禁词（旧签名保留）。

    语义变化：现在只返回 block+review 全量命中；发布闸门请改用
    sensitive_lexicon_service.scan() 区分级别。
    """
    return sensitive_lexicon_service.check(content or "")


def filter_sensitive_words(content: str) -> str:
    """旧签名保留：仅对灰色词做软替换，block 级不再静默替换而是交由闸门拦截。

    （旧行为把「微信/公众号/AI」整词替换，公众号文章无法正常写作，已废除。）
    """
    if not content:
        return content
    result = sensitive_lexicon_service.scan(content)
    replaced = 0
    for word in result["review"]:
        replacement = LEGACY_SOFT_REPLACEMENTS.get(word)
        if replacement:
            content = content.replace(word, replacement)
            replaced += 1
    if replaced:
        logger.info("灰色词软替换 %s 处（block 级 %s 条交由发布闸门拦截）", replaced, len(result["block"]))
    return content


def get_replacement(word: str) -> str:
    return LEGACY_SOFT_REPLACEMENTS.get(word, word)


def get_all_sensitive_words() -> Dict[str, str]:
    return {w["word"]: w["level"] for w in sensitive_lexicon_service._fallback_words}
