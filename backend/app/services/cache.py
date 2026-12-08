"""
缓存服务
提供内存缓存功能，用于缓存AI响应
"""

import hashlib
import json
import time
from collections import OrderedDict
from typing import Any, Dict
from dataclasses import dataclass
from ..core.logger import logger


@dataclass
class CacheEntry:
    """缓存条目"""
    value: Any
    expires_at: float
    created_at: float


class CacheService:
    """内存缓存服务

    用 OrderedDict 充当 LRU:get/set 命中时 move_to_end 刷新顺序,
    插入超过 max_entries 时弹出最久未用的条目,避免键随时间散逸
    导致内存无限增长。原先为普通 dict(无序、无上限),本文把逐条放入
    O(1) 的尾插/复用与 O(1) 的队首弹出收敛为常数级 eviction。
    """

    def __init__(self, default_ttl: int = 3600, max_entries: int = 10000):
        """
        初始化缓存服务

        Args:
            default_ttl: 默认缓存时间（秒）
            max_entries: 最大缓存条目数,超出按 LRU 淘汰最旧项
        """
        self._cache: Dict[str, CacheEntry] = OrderedDict()
        self._default_ttl = default_ttl
        self._max_entries = max_entries
        self._hit_count = 0
        self._miss_count = 0

    def _generate_key(self, *args, **kwargs) -> str:
        """生成缓存键"""
        # 将参数转换为可哈希的字符串
        key_data = json.dumps({"args": args, "kwargs": kwargs}, sort_keys=True, default=str)
        return hashlib.md5(key_data.encode()).hexdigest()

    def get(self, key: str) -> Any | None:
        """
        获取缓存值
        
        Args:
            key: 缓存键
            
        Returns:
            缓存值或None
        """
        entry = self._cache.get(key)
        if entry is None:
            self._miss_count += 1
            return None

        # 检查是否过期（ttl=0 时应立即过期，故用 >=）
        if time.time() >= entry.expires_at:
            del self._cache[key]
            self._miss_count += 1
            return None

        # 命中即视为"最近使用",移到队尾维持 LRU 顺序(保证 eviction 淘汰最旧项)
        self._cache.move_to_end(key)
        self._hit_count += 1
        return entry.value

    def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None
    ) -> None:
        """
        设置缓存值
        
        Args:
            key: 缓存键
            value: 缓存值
            ttl: 缓存时间（秒），None则使用默认值
        """
        ttl = ttl if ttl is not None else self._default_ttl
        now = time.time()

        # 已存在则复用现有槽位并刷新到队尾,避免重复累积排名
        if key in self._cache:
            del self._cache[key]

        self._cache[key] = CacheEntry(
            value=value,
            expires_at=now + ttl,
            created_at=now
        )
        self._cache.move_to_end(key)

        # 超过容量时,从队首淘汰最久未用的条目(保持 O(1) 均摊)
        while len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)

    def get_or_set(
        self,
        key: str,
        default_factory: callable,
        ttl: int | None = None
    ) -> Any:
        """
        获取缓存值，如果不存在则设置
        
        Args:
            key: 缓存键
            default_factory: 默认值工厂函数
            ttl: 缓存时间
            
        Returns:
            缓存值
        """
        value = self.get(key)
        if value is None:
            value = default_factory()
            self.set(key, value, ttl)
        return value

    def delete(self, key: str) -> bool:
        """
        删除缓存
        
        Args:
            key: 缓存键
            
        Returns:
            是否成功删除
        """
        if key in self._cache:
            del self._cache[key]
            return True
        return False

    def clear(self) -> None:
        """清空所有缓存"""
        self._cache.clear()
        logger.info("缓存已清空")

    def cleanup_expired(self) -> int:
        """
        清理过期缓存
        
        Returns:
            清理的条目数
        """
        now = time.time()
        expired_keys = [
            key for key, entry in self._cache.items()
            if now > entry.expires_at
        ]
        for key in expired_keys:
            del self._cache[key]

        if expired_keys:
            logger.info(f"清理了 {len(expired_keys)} 个过期缓存条目")

        return len(expired_keys)

    def get_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息"""
        total_requests = self._hit_count + self._miss_count
        hit_rate = (self._hit_count / total_requests * 100) if total_requests > 0 else 0

        return {
            "total_entries": len(self._cache),
            "hit_count": self._hit_count,
            "miss_count": self._miss_count,
            "hit_rate": f"{hit_rate:.2f}%",
            "memory_usage_mb": self._estimate_memory_usage(),
        }

    def _estimate_memory_usage(self) -> float:
        """估算内存使用量（MB）"""
        try:
            import sys
            total_size = 0
            for entry in self._cache.values():
                total_size += sys.getsizeof(entry.value)
            return total_size / (1024 * 1024)
        except Exception:
            return 0.0


# 全局缓存实例
ai_response_cache = CacheService(default_ttl=1800)  # AI响应默认缓存30分钟