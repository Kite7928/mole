"""违禁词分级词库模型。

来源与原始出处标注：
- 广告法：《中华人民共和国广告法》第九条绝对化用语等明文禁止表述（block）
- 微信平台规范：《微信公众平台运营规范》明令禁止的诱导/欺诈/夸大类词（block）
- 医疗功效：无资质不得宣称的治疗/功效承诺词（block）
- 风险灰色词：不必然违规但易触发限流的营销词（review，高亮放行不拦截）
"""

from sqlalchemy import Column, Integer, String, DateTime
from datetime import datetime

from ..core.database import Base


class SensitiveWordLexicon(Base):
    """违禁词分级词库（敏感词闸门的唯一权威数据源）"""

    __tablename__ = "sensitive_word_lexicon"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    word = Column(String(200), nullable=False, unique=True, index=True, comment="词或短语")
    level = Column(String(20), nullable=False, index=True, comment="级别：block=发布拦截 / review=高亮提示")
    source = Column(String(100), nullable=False, comment="来源（广告法/微信平台规范/医疗功效/风险灰色词/自定义）")
    note = Column(String(500), nullable=True, comment="备注与法条/规范出处")
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "word": self.word,
            "level": self.level,
            "source": self.source,
            "note": self.note,
        }
