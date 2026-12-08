"""
热门话题获取服务
支持多平台热门话题抓取（微博、知乎、抖音、今日头条等）
实时更新话题列表，话题分类和标签管理，话题热度评分
"""

from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
from enum import Enum
import asyncio
import json
import re
from functools import partial
import httpx
from bs4 import BeautifulSoup
import feedparser
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..core.logger import logger
from ..core.config import settings
from ..core.exceptions import HotspotFetchError
from ..core.lazy_http import LazyAsyncClient


class HotspotSource(str, Enum):
    """热门话题来源枚举"""
    WEIBO = "weibo"
    ZHIHU = "zhihu"
    DOUYIN = "douyin"
    TOUTIAO = "toutiao"
    BILIBILI = "bilibili"
    KR36 = "kr36"        # 36氪
    SSPAI = "sspai"      # 少数派
    REDDIT = "reddit"    # Reddit 讨论
    BLUESKY = "bluesky"  # Bluesky 观点
    X_RSS = "x_rss"      # X 的 RSS/RSSHub 补充源
    SEARCH_SUGGEST = "search_suggest"  # 搜索需求（360/Bing 联想长尾词）


class HotspotCategory(str, Enum):
    """热门话题分类枚举"""
    TECH = "tech"              # 科技
    SOCIAL = "social"          # 社交
    ENTERTAINMENT = "entertainment"  # 娱乐
    KNOWLEDGE = "knowledge"    # 知识
    NEWS = "news"              # 新闻
    BUSINESS = "business"      # 商业
    LIFE = "life"              # 生活
    EDUCATION = "education"    # 教育
    FINANCE = "finance"        # 财经
    GENERAL = "general"        # 综合


class HotspotService:
    """热门话题获取服务"""

    # 标题去重阈值:字级 bigram Jaccard 相似度超过此值视为重复。
    # bigram 比字符集合 Jaccard 严格得多(仅差一字的近似标题约 0.73),
    # 故阈值取 0.6 而非直觉的 0.8,才能真正拦住近似重复。
    TITLE_DEDUP_THRESHOLD = 0.6

    # 各来源抓取的 Strategy 注册表:源码枚举 -> (内部 key, 抓取方法名)。
    # fetch_all_hotspots 据此派发并发任务,替代原先逐 source 的 if/elif 分支爆炸;
    # 新增来源只需在此登记并获得默认全量列表 inclusion,无需改动派发逻辑。
    FETCH_STRATEGIES: dict[HotspotSource, tuple[str, str]] = {
        HotspotSource.WEIBO: ("weibo", "fetch_weibo_hotspots"),
        HotspotSource.ZHIHU: ("zhihu", "fetch_zhihu_hotspots_rsshub"),
        HotspotSource.DOUYIN: ("douyin", "fetch_douyin_hotspots"),
        HotspotSource.TOUTIAO: ("toutiao", "fetch_toutiao_hotspots"),
        HotspotSource.BILIBILI: ("bilibili", "fetch_bilibili_hotspots_rsshub"),
        HotspotSource.KR36: ("kr36", "fetch_kr36_hotspots"),
        HotspotSource.SSPAI: ("sspai", "fetch_sspai_hotspots"),
        HotspotSource.REDDIT: ("reddit", "fetch_reddit_hotspots"),
        HotspotSource.BLUESKY: ("bluesky", "fetch_bluesky_hotspots"),
        HotspotSource.X_RSS: ("x_rss", "fetch_x_rss_hotspots"),
        HotspotSource.SEARCH_SUGGEST: ("search_suggest", "fetch_search_suggest_hotspots"),
    }

    # 官方 RSS 兜底（不依赖公共 RSSHub，国内通常更稳）
    OFFICIAL_RSS_FALLBACKS = {
        HotspotSource.KR36.value: "https://36kr.com/feed",
        HotspotSource.SSPAI.value: "https://sspai.com/feed",
    }

    def __init__(self):
        # 与 news_fetcher 对齐：默认不走系统代理，避免 Windows 坏代理导致全源 ConnectError
        self.http_client = LazyAsyncClient(lambda: httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=3.0),
            follow_redirects=True,
            trust_env=settings.RSS_FETCH_TRUST_ENV,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                )
            },
        ))
        # 外网源专用客户端：仅在配置 HOTSPOT_EXTERNAL_PROXY 时启用代理
        external_proxy = (settings.HOTSPOT_EXTERNAL_PROXY or "").strip() or None
        self.external_http_client = LazyAsyncClient(lambda: httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=8.0),
            follow_redirects=True,
            trust_env=False,
            proxy=external_proxy,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
                ),
                "Accept": "application/json, text/plain, */*",
            },
        ))
        self.cache = {}
        self.cache_duration = 3600  # 缓存1小时
        # 用于执行同步 RSS 解析的线程池
        self._executor = None

    def _get_executor(self):
        """懒加载线程池"""
        if self._executor is None:
            from concurrent.futures import ThreadPoolExecutor
            self._executor = ThreadPoolExecutor(max_workers=3)
        return self._executor

    @staticmethod
    def _is_loopback_base(base: str) -> bool:
        lowered = (base or "").lower()
        return "localhost" in lowered or "127.0.0.1" in lowered or "0.0.0.0" in lowered

    async def _parse_feed_with_timeout(self, url: str, timeout: float = 10.0):
        """先用 httpx 拉正文，再在线程池里 feedparser 解析。

        直接 feedparser.parse(url) 会走 urllib 并继承系统代理，在本机常见坏代理下
        会 SSL EOF / ConnectError；与 news_fetcher 的 trust_env 策略保持一致。
        """
        loop = asyncio.get_event_loop()
        try:
            response = await self.http_client.get(url, timeout=timeout)
            if response.status_code >= 500:
                logger.warning("RSS 源返回 %s: %s", response.status_code, url)
                return None
            content = response.content or b""
            if not content.strip():
                logger.warning("RSS 源空响应: %s", url)
                return None

            parse_func = partial(feedparser.parse, content)
            return await asyncio.wait_for(
                loop.run_in_executor(self._get_executor(), parse_func),
                timeout=min(max(timeout, 1.0), 8.0),
            )
        except asyncio.TimeoutError:
            logger.warning(f"RSS 解析超时: {url}")
            return None
        except Exception as e:
            logger.warning(f"RSS 解析失败: {url} - {type(e).__name__}: {e}")
            return None

    def _rsshub_base_urls(self) -> List[str]:
        """返回按优先级排列的 RSSHub 实例列表:主实例在前,兜底实例在后。

        主实例应配置为自建实例(不受公共实例限流影响),兜底实例是公共实例。
        去重并保持顺序,末尾去除斜杠以便拼接 path。
        本机 loopback 实例放到队尾：未启动时不阻塞公共兜底。
        """
        candidates = [settings.RSSHUB_BASE_URL, *settings.RSSHUB_FALLBACK_URLS]
        seen = set()
        primary: List[str] = []
        loopbacks: List[str] = []
        for base in candidates:
            if not base:
                continue
            normalized = base.rstrip("/")
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            if self._is_loopback_base(normalized):
                loopbacks.append(normalized)
            else:
                primary.append(normalized)
        return primary + loopbacks

    @staticmethod
    def _sanitize_external_url(url: Any) -> str:
        """清洗第三方源返回的热点链接（借鉴 TrendRadar 域名安全校验思路）。

        RSS 聚合实例（RSSHub 公共实例、Nitter、Reddit RSS）返回的 link 是外部数据，
        可能被注入 javascript:/data: 伪协议、userinfo 回调（https://baidu.com@evil.com）
        或超长垃圾 URL。落库与前端 href 渲染前必须校验：

        - 仅允许 http/https 绝对地址（React 拦 javascript: 但 data:/ Meta 跳转不拦）
        - 用 urlparse().hostname 判断，天然免疫 userinfo 绕过
        - 丢弃无 hostname、控制字符或超长（>1000，与 Hotspot.url 列宽一致）的候选项

        校验失败返回空串，热点仍入池，只是不可点击。
        """
        from urllib.parse import urlparse

        value = re.sub(r"[\x00-\x20\x7f]", "", str(url or "").strip())
        if not value or len(value) > 1000:
            return ""
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https"):
            return ""
        if parsed.username or parsed.password:
            # userinfo 回调注入：https://baidu.com@evil.com 的真实主机是 evil.com
            return ""
        if not parsed.hostname:
            return ""
        return value

    def _entries_to_hotspots(
        self,
        entries: List[Any],
        *,
        source: str,
        category: str,
        heat_step: int,
        count: int,
    ) -> List[Dict[str, Any]]:
        hotspots: List[Dict[str, Any]] = []
        for entry in list(entries or []):
            if len(hotspots) >= count:
                break
            try:
                title = getattr(entry, "title", None) or (entry.get("title") if isinstance(entry, dict) else None)
                link = getattr(entry, "link", None) or (entry.get("link") if isinstance(entry, dict) else None)
                title_text = str(title or "").strip()
                if not title_text:
                    continue
                rank = len(hotspots) + 1
                hotspots.append({
                    "rank": rank,
                    "title": title_text,
                    "url": self._sanitize_external_url(link),
                    "heat": (count - rank + 1) * heat_step,
                    "source": source,
                    "category": category,
                    "tags": [],
                    "created_at": datetime.utcnow().isoformat(),
                })
            except Exception as e:
                logger.warning(f"解析 {source} RSS 项失败: {str(e)}")
                continue
        return hotspots

    async def _fetch_via_rsshub(
        self,
        path: str,
        source: str,
        category: str,
        heat_step: int,
        count: int,
        timeout: float = 6.0,
    ) -> List[Dict[str, Any]]:
        """通用 RSSHub 抓取:按实例优先级依次尝试,任一成功即返回。

        各源仅在 path/source/category/heat_step 上不同,逻辑统一收敛于此,
        消除原先 5 个方法的重复代码。RSSHub 通常不提供热度,用排名反推
        (rank 越靠前 heat 越高),供后续 heat_score 组内归一使用。

        Args:
            path: RSSHub 路由路径(如 "/weibo/search/hot")
            source: 来源枚举值
            category: 分类枚举值
            heat_step: 排名到伪热度的换算步长(不同源保持原有量纲差异)
            count: 获取数量
            timeout: 单实例解析超时

        Returns:
            话题列表;所有实例均失败时返回空列表
        """
        rel_path = path if path.startswith("/") else f"/{path}"

        for base in self._rsshub_base_urls():
            feed_url = f"{base}{rel_path}"
            # 未启动的本机 RSSHub 快速失败，避免拖死整轮 cron
            instance_timeout = 2.0 if self._is_loopback_base(base) else timeout
            feed = await self._parse_feed_with_timeout(feed_url, timeout=instance_timeout)
            if feed is None or not getattr(feed, "entries", None):
                logger.warning(f"RSSHub 实例无有效数据,尝试下一个: {feed_url}")
                continue

            hotspots = self._entries_to_hotspots(
                feed.entries,
                source=source,
                category=category,
                heat_step=heat_step,
                count=count,
            )
            if hotspots:
                logger.info(f"成功获取 {source} 话题(RSSHub {base}) {len(hotspots)} 条")
                return hotspots

        logger.error(f"所有 RSSHub 实例均未能获取 {source} 数据")
        return []

    async def _fetch_via_official_rss(
        self,
        feed_url: str,
        source: str,
        category: str,
        heat_step: int,
        count: int,
        timeout: float = 10.0,
    ) -> List[Dict[str, Any]]:
        """官方 RSS 兜底（不经 RSSHub）。"""
        feed = await self._parse_feed_with_timeout(feed_url, timeout=timeout)
        if feed is None or not getattr(feed, "entries", None):
            logger.warning("官方 RSS 无有效数据: %s", feed_url)
            return []
        hotspots = self._entries_to_hotspots(
            feed.entries,
            source=source,
            category=category,
            heat_step=heat_step,
            count=count,
        )
        if hotspots:
            logger.info("成功获取 %s 话题(官方 RSS) %s 条", source, len(hotspots))
        return hotspots

    async def fetch_weibo_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取微博热搜。优先 weibo.com/ajax JSON，失败再尝试页面解析。"""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://weibo.com/",
        }
        try:
            response = await self.http_client.get(
                "https://weibo.com/ajax/side/hotSearch",
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
            realtime = ((payload.get("data") or {}).get("realtime") or []) if isinstance(payload, dict) else []
            hotspots: List[Dict[str, Any]] = []
            for i, item in enumerate(realtime[:count]):
                if not isinstance(item, dict):
                    continue
                title = str(item.get("note") or item.get("word") or "").strip()
                if not title:
                    continue
                scheme = str(item.get("word_scheme") or item.get("word") or title).strip()
                from urllib.parse import quote
                item_url = f"https://s.weibo.com/weibo?q={quote(scheme)}"
                heat = item.get("num")
                try:
                    heat_val = int(heat) if heat is not None else 0
                except (TypeError, ValueError):
                    heat_val = self._parse_heat(str(heat or "0"))
                hotspots.append(
                    {
                        "rank": int(item.get("realpos") or item.get("rank") or i + 1),
                        "title": title,
                        "url": item_url,
                        "heat": heat_val,
                        "source": HotspotSource.WEIBO.value,
                        "category": HotspotCategory.SOCIAL.value,
                        "tags": [],
                        "created_at": datetime.utcnow().isoformat(),
                    }
                )
            if hotspots:
                logger.info("成功获取微博热搜话题 %s 条 (ajax)", len(hotspots))
                return hotspots
        except Exception as e:  # noqa: BLE001
            logger.warning("微博 ajax 热搜失败: %s: %s", type(e).__name__, e)

        # 页面解析兜底（常被反爬，保留但不再作为主路径）
        try:
            url = "https://s.weibo.com/top/summary"
            response = await self.http_client.get(
                url,
                headers={
                    "User-Agent": headers["User-Agent"],
                    "Referer": "https://weibo.com/",
                },
            )
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            hotspots = []
            items = soup.select("#pl_top_realtimehot table tbody tr")
            for i, item in enumerate(items[:count]):
                try:
                    rank = i + 1
                    title_elem = item.select_one("td a")
                    heat_elem = item.select_one("td span")
                    if not title_elem:
                        continue
                    title = title_elem.text.strip()
                    href = title_elem.get("href", "") or ""
                    item_url = href if str(href).startswith("http") else "https://s.weibo.com" + str(href)
                    heat = heat_elem.text.strip() if heat_elem else "0"
                    hotspots.append(
                        {
                            "rank": rank,
                            "title": title,
                            "url": item_url,
                            "heat": self._parse_heat(heat),
                            "source": HotspotSource.WEIBO.value,
                            "category": HotspotCategory.SOCIAL.value,
                            "tags": [],
                            "created_at": datetime.utcnow().isoformat(),
                        }
                    )
                except Exception as e:  # noqa: BLE001
                    logger.warning("解析微博热搜项失败: %s", e)
                    continue
            logger.info("成功获取微博热搜话题 %s 条 (html)", len(hotspots))
            return hotspots
        except Exception as e:  # noqa: BLE001
            logger.error("获取微博热搜失败: %s: %s", type(e).__name__, e)
            return []

    async def fetch_douyin_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取抖音热点榜。"""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.douyin.com/",
        }
        try:
            response = await self.http_client.get(
                "https://www.douyin.com/aweme/v1/web/hot/search/list/",
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
            data = payload.get("data") if isinstance(payload, dict) else None
            word_list = (data or {}).get("word_list") if isinstance(data, dict) else None
            if not isinstance(word_list, list):
                logger.warning("抖音热点响应无 word_list")
                return []

            from urllib.parse import quote

            hotspots: List[Dict[str, Any]] = []
            for i, item in enumerate(word_list[:count]):
                if not isinstance(item, dict):
                    continue
                title = str(item.get("word") or "").strip()
                if not title:
                    continue
                sentence_id = item.get("sentence_id") or item.get("group_id") or ""
                item_url = (
                    f"https://www.douyin.com/hot/{sentence_id}"
                    if sentence_id
                    else f"https://www.douyin.com/search/{quote(title)}"
                )
                try:
                    heat_val = int(item.get("hot_value") or 0)
                except (TypeError, ValueError):
                    heat_val = 0
                event_time = item.get("event_time")
                created_at = datetime.utcnow().isoformat()
                if isinstance(event_time, (int, float)) and event_time > 0:
                    try:
                        created_at = datetime.utcfromtimestamp(int(event_time)).isoformat()
                    except (OverflowError, OSError, ValueError):
                        pass
                hotspots.append(
                    {
                        "rank": int(item.get("position") or item.get("rank") or i + 1),
                        "title": title,
                        "url": item_url,
                        "heat": heat_val,
                        "source": HotspotSource.DOUYIN.value,
                        "category": HotspotCategory.ENTERTAINMENT.value,
                        "tags": [],
                        "created_at": created_at,
                    }
                )
            logger.info("成功获取抖音热点 %s 条", len(hotspots))
            return hotspots
        except Exception as e:  # noqa: BLE001
            logger.error("获取抖音热点失败: %s: %s", type(e).__name__, e)
            return []

    async def fetch_toutiao_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取今日头条热榜。"""
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.toutiao.com/",
        }
        try:
            response = await self.http_client.get(
                "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc",
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()
            items = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                logger.warning("头条热榜响应无 data 列表")
                return []

            hotspots: List[Dict[str, Any]] = []
            for i, item in enumerate(items[:count]):
                if not isinstance(item, dict):
                    continue
                title = str(item.get("Title") or "").strip()
                if not title:
                    continue
                item_url = str(item.get("Url") or "").strip()
                cluster_id = item.get("ClusterIdStr") or item.get("ClusterId")
                if not item_url and cluster_id not in (None, ""):
                    item_url = f"https://www.toutiao.com/trending/{cluster_id}/"
                try:
                    heat_val = int(float(item.get("HotValue") or 0))
                except (TypeError, ValueError):
                    heat_val = 0
                hotspots.append(
                    {
                        "rank": i + 1,
                        "title": title,
                        "url": item_url or f"https://www.toutiao.com/search/?keyword={title}",
                        "heat": heat_val,
                        "source": HotspotSource.TOUTIAO.value,
                        "category": HotspotCategory.NEWS.value,
                        "tags": [],
                        "created_at": datetime.utcnow().isoformat(),
                    }
                )
            logger.info("成功获取今日头条热榜 %s 条", len(hotspots))
            return hotspots
        except Exception as e:  # noqa: BLE001
            logger.error("获取今日头条热榜失败: %s: %s", type(e).__name__, e)
            return []

    async def fetch_zhihu_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取知乎热榜。

        www.zhihu.com/api/v3/... 常返回 401；改用 api.zhihu.com/topstory/hot-list，
        并在失败时再尝试旧路径，避免整源空返回。
        """
        endpoints = [
            "https://api.zhihu.com/topstory/hot-list",
            "https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total?limit=50&desktop=true",
        ]
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.zhihu.com/hot",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }

        last_error: Exception | None = None
        for endpoint in endpoints:
            try:
                response = await self.http_client.get(endpoint, headers=headers)
                response.raise_for_status()
                payload = response.json()
                items = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(items, list) or not items:
                    logger.warning("知乎热榜响应无 data 列表: %s", endpoint)
                    continue

                hotspots: List[Dict[str, Any]] = []
                for i, item in enumerate(items[:count]):
                    if not isinstance(item, dict):
                        continue
                    try:
                        target = item.get("target") if isinstance(item.get("target"), dict) else {}
                        title = str(target.get("title") or "").strip()
                        if not title:
                            continue
                        qid = target.get("id")
                        item_url = (
                            f"https://www.zhihu.com/question/{qid}"
                            if qid not in (None, "")
                            else str(target.get("url") or "").strip()
                        )
                        heat_text = str(item.get("detail_text") or "0")
                        hotspots.append(
                            {
                                "rank": i + 1,
                                "title": title,
                                "url": item_url,
                                "heat": self._parse_heat(heat_text),
                                "source": HotspotSource.ZHIHU.value,
                                "category": HotspotCategory.KNOWLEDGE.value,
                                "summary": str(target.get("excerpt") or "")[:200] or None,
                                "tags": [],
                                "created_at": datetime.utcnow().isoformat(),
                            }
                        )
                    except Exception as e:  # noqa: BLE001
                        logger.warning("解析知乎热榜项失败: %s", e)
                        continue

                if hotspots:
                    logger.info("成功获取知乎热榜话题 %s 条 (%s)", len(hotspots), endpoint)
                    return hotspots
            except Exception as e:  # noqa: BLE001
                last_error = e
                logger.warning("知乎热榜接口失败 %s: %s: %s", endpoint, type(e).__name__, e)

        if last_error is not None:
            logger.error("获取知乎热榜失败: %s: %s", type(last_error).__name__, last_error)
        return []

    async def fetch_bilibili_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """
        获取B站热门话题

        Args:
            count: 获取数量

        Returns:
            话题列表
        """
        try:
            # 使用B站热门API
            url = "https://api.bilibili.com/x/web-interface/popular"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }

            response = await self.http_client.get(url, headers=headers)
            response.raise_for_status()

            data = response.json()
            hotspots = []

            for i, item in enumerate(data.get('data', {}).get('list', [])[:count]):
                try:
                    title = item.get('title', '')
                    url = f"https://www.bilibili.com/video/{item.get('bvid', '')}"
                    heat = item.get('stat', {}).get('view', 0)

                    hotspots.append({
                        "rank": i + 1,
                        "title": title,
                        "url": url,
                        "heat": heat,
                        "source": HotspotSource.BILIBILI.value,
                        "category": "entertainment",
                        "tags": [],
                        "created_at": datetime.utcnow().isoformat()
                    })
                except Exception as e:
                    logger.warning(f"解析B站热门项失败: {str(e)}")
                    continue

            logger.info(f"成功获取B站热门话题 {len(hotspots)} 条")
            return hotspots

        except Exception as e:
            logger.error(f"获取B站热门失败: {type(e).__name__}: {e}")
            return []

    async def fetch_weibo_hotspots_rsshub(self, count: int = 20) -> List[Dict[str, Any]]:
        """
        通过 RSSHub 获取微博热搜（备用方案）

        Args:
            count: 获取数量

        Returns:
            话题列表
        """
        hotspots = await self._fetch_via_rsshub(
            path="/weibo/search/hot",
            source=HotspotSource.WEIBO.value,
            category=HotspotCategory.SOCIAL.value,
            heat_step=10000,
            count=count,
        )
        if hotspots:
            return hotspots
        # 所有 RSSHub 实例均失败时，切换到直接抓取
        logger.warning("RSSHub 获取微博热搜失败，切换到直接抓取")
        return await self.fetch_weibo_hotspots(count)

    async def fetch_zhihu_hotspots_rsshub(self, count: int = 20) -> List[Dict[str, Any]]:
        """知乎：官方 JSON 优先（稳），RSSHub 仅作补充。"""
        direct = await self.fetch_zhihu_hotspots(count)
        if direct:
            return direct
        logger.warning("知乎官方接口失败，回退 RSSHub")
        return await self._fetch_via_rsshub(
            path="/zhihu/hot-list",
            source=HotspotSource.ZHIHU.value,
            category=HotspotCategory.KNOWLEDGE.value,
            heat_step=10000,
            count=count,
        )

    async def fetch_bilibili_hotspots_rsshub(self, count: int = 20) -> List[Dict[str, Any]]:
        """
        B站：官方 API 优先（稳且快），RSSHub 仅作补充。
        """
        direct = await self.fetch_bilibili_hotspots(count)
        if direct:
            return direct
        logger.warning("B站官方 API 失败，切换到 RSSHub")
        return await self._fetch_via_rsshub(
            path="/bilibili/popular",
            source=HotspotSource.BILIBILI.value,
            category=HotspotCategory.ENTERTAINMENT.value,
            heat_step=10000,
            count=count,
        )

    async def fetch_kr36_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """
        获取36氪热点：官方 feed 优先，RSSHub 补充。
        """
        official = self.OFFICIAL_RSS_FALLBACKS.get(HotspotSource.KR36.value)
        if official:
            hotspots = await self._fetch_via_official_rss(
                feed_url=official,
                source=HotspotSource.KR36.value,
                category=HotspotCategory.TECH.value,
                heat_step=5000,
                count=count,
            )
            if hotspots:
                return hotspots
        logger.warning("36氪官方 RSS 失败，切换到 RSSHub")
        return await self._fetch_via_rsshub(
            path="/36kr/latest",
            source=HotspotSource.KR36.value,
            category=HotspotCategory.TECH.value,
            heat_step=5000,
            count=count,
        )

    async def fetch_sspai_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """
        获取少数派热点：官方 feed 优先，RSSHub 补充。
        """
        official = self.OFFICIAL_RSS_FALLBACKS.get(HotspotSource.SSPAI.value)
        if official:
            hotspots = await self._fetch_via_official_rss(
                feed_url=official,
                source=HotspotSource.SSPAI.value,
                category=HotspotCategory.TECH.value,
                heat_step=5000,
                count=count,
            )
            if hotspots:
                return hotspots
        logger.warning("少数派官方 RSS 失败，切换到 RSSHub")
        return await self._fetch_via_rsshub(
            path="/sspai/latest",
            source=HotspotSource.SSPAI.value,
            category=HotspotCategory.TECH.value,
            heat_step=5000,
            count=count,
        )

    async def fetch_reddit_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取 Reddit 热帖（需 HOTSPOT_EXTERNAL_PROXY 出网）。

        reddit.com/*.json 常 403；改用 RSS（redditmedia / top.rss）更稳。
        """
        if not (settings.HOTSPOT_EXTERNAL_PROXY or "").strip():
            logger.warning("Reddit 跳过：未配置 HOTSPOT_EXTERNAL_PROXY")
            return []

        subreddits = settings.HOTSPOT_REDDIT_SUBREDDITS or [
            "technology",
            "MachineLearning",
            "programming",
            "artificial",
            "LocalLLaMA",
        ]
        # 子版串行 + 间隔，降低 redditmedia 429；每个子版少取几条
        per_sub = max(2, min(5, (count + len(subreddits) - 1) // max(len(subreddits), 1)))
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml, */*",
        }
        collected: List[Dict[str, Any]] = []
        seen_titles: set[str] = set()

        for sub in subreddits:
            sub_name = str(sub or "").strip().lstrip("r/").strip("/")
            if not sub_name:
                continue
            feed_urls = [
                f"https://www.redditmedia.com/r/{sub_name}/.rss",
                f"https://www.reddit.com/r/{sub_name}/top/.rss?t=day",
                f"https://www.reddit.com/r/{sub_name}/hot/.rss",
            ]
            got_sub = 0
            for feed_url in feed_urls:
                if got_sub >= per_sub:
                    break
                try:
                    response = await self.external_http_client.get(
                        feed_url,
                        headers=headers,
                        timeout=15.0,
                    )
                    if response.status_code >= 400 or not (response.content or b"").strip():
                        logger.warning(
                            "Reddit RSS 不可用 %s -> %s",
                            feed_url,
                            response.status_code,
                        )
                        continue
                    loop = asyncio.get_event_loop()
                    feed = await loop.run_in_executor(
                        self._get_executor(),
                        partial(feedparser.parse, response.content),
                    )
                    entries = list(getattr(feed, "entries", []) or [])
                    if not entries:
                        continue
                    for entry in entries:
                        if got_sub >= per_sub:
                            break
                        title = str(getattr(entry, "title", "") or "").strip()
                        if not title:
                            continue
                        title_key = title.lower()
                        if title_key in seen_titles:
                            continue
                        seen_titles.add(title_key)
                        link = str(getattr(entry, "link", "") or "").strip()
                        # reddit RSS 常给评论页；优先用 id/link
                        if not link:
                            link = f"https://www.reddit.com/r/{sub_name}/"
                        summary = str(
                            getattr(entry, "summary", None)
                            or getattr(entry, "description", None)
                            or ""
                        )
                        summary = re.sub(r"<[^>]+>", "", summary).strip()[:200] or None
                        published = (
                            getattr(entry, "published", None)
                            or getattr(entry, "updated", None)
                            or datetime.utcnow().isoformat()
                        )
                        # RSS 无稳定 score，用名次伪热度，后续 _apply_heat_scores 再归一
                        collected.append(
                            {
                                "rank": 0,
                                "title": title,
                                "url": link,
                                "heat": max(1000, (per_sub - got_sub) * 1000),
                                "source": HotspotSource.REDDIT.value,
                                "category": HotspotCategory.SOCIAL.value,
                                "summary": summary,
                                "tags": [f"r/{sub_name}"],
                                "created_at": str(published),
                            }
                        )
                        got_sub += 1
                    if got_sub:
                        logger.info(
                            "Reddit r/%s 经 RSS 获取 %s 条 (%s)",
                            sub_name,
                            got_sub,
                            feed_url,
                        )
                        break
                except Exception as e:  # noqa: BLE001
                    logger.warning(
                        "Reddit RSS 失败 %s: %s: %s",
                        feed_url,
                        type(e).__name__,
                        e,
                    )
            # 子版间隔，降低 429
            await asyncio.sleep(0.6)

        collected.sort(key=lambda x: x.get("heat", 0), reverse=True)
        hotspots = collected[:count]
        for i, item in enumerate(hotspots, start=1):
            item["rank"] = i
        if hotspots:
            logger.info("成功获取 Reddit 热帖 %s 条", len(hotspots))
        else:
            logger.error("Reddit 热帖为空（检查代理节点是否被 reddit 拦截）")
        return hotspots

    async def fetch_bluesky_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取 Bluesky 热门/讨论帖（需 HOTSPOT_EXTERNAL_PROXY 出网）。"""
        if not (settings.HOTSPOT_EXTERNAL_PROXY or "").strip():
            logger.warning("Bluesky 跳过：未配置 HOTSPOT_EXTERNAL_PROXY")
            return []

        endpoints = [
            (
                "https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed"
                "?feed=at://did:plc:z72i7hdynmk6r22z27h6tvur/app.bsky.feed.generator/whats-hot"
                f"&limit={min(max(count, 1), 50)}"
            ),
            (
                "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts"
                f"?q=technology&limit={min(max(count, 1), 50)}&sort=top"
            ),
        ]
        headers = {
            "User-Agent": "gzh-hotspot/1.0",
            "Accept": "application/json",
        }

        for endpoint in endpoints:
            try:
                response = await self.external_http_client.get(endpoint, headers=headers)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    continue

                # getFeed → feed[]; searchPosts → posts[]
                raw_items = payload.get("feed") or payload.get("posts") or []
                if not isinstance(raw_items, list) or not raw_items:
                    continue

                hotspots: List[Dict[str, Any]] = []
                for i, raw in enumerate(raw_items[:count]):
                    if not isinstance(raw, dict):
                        continue
                    post = raw.get("post") if isinstance(raw.get("post"), dict) else raw
                    if not isinstance(post, dict):
                        continue
                    record = post.get("record") if isinstance(post.get("record"), dict) else {}
                    title = str(record.get("text") or post.get("text") or "").strip()
                    if not title:
                        continue
                    # 标题取首行，避免整帖过长
                    title = title.split("\n", 1)[0].strip()[:120]
                    author = post.get("author") if isinstance(post.get("author"), dict) else {}
                    handle = str(author.get("handle") or "").strip()
                    uri = str(post.get("uri") or "").strip()
                    rkey = uri.rsplit("/", 1)[-1] if uri else ""
                    item_url = (
                        f"https://bsky.app/profile/{handle}/post/{rkey}"
                        if handle and rkey
                        else (f"https://bsky.app/profile/{handle}" if handle else uri)
                    )
                    try:
                        like_count = int(post.get("likeCount") or 0)
                        repost_count = int(post.get("repostCount") or 0)
                        reply_count = int(post.get("replyCount") or 0)
                        heat_val = like_count * 2 + repost_count * 3 + reply_count
                    except (TypeError, ValueError):
                        heat_val = 0
                    created_at = str(record.get("createdAt") or post.get("indexedAt") or "").strip()
                    if not created_at:
                        created_at = datetime.utcnow().isoformat()
                    hotspots.append(
                        {
                            "rank": i + 1,
                            "title": title,
                            "url": item_url or "https://bsky.app/",
                            "heat": heat_val,
                            "source": HotspotSource.BLUESKY.value,
                            "category": HotspotCategory.SOCIAL.value,
                            "summary": str(record.get("text") or "")[:200] or None,
                            "tags": [handle] if handle else [],
                            "created_at": created_at,
                        }
                    )
                if hotspots:
                    logger.info("成功获取 Bluesky 动态 %s 条", len(hotspots))
                    return hotspots
            except Exception as e:  # noqa: BLE001
                logger.warning("Bluesky 接口失败 %s: %s: %s", endpoint, type(e).__name__, e)

        logger.error("Bluesky 动态为空（检查代理是否可访问 public.api.bsky.app）")
        return []

    @staticmethod
    def _nitter_status_to_x_url(link: str, handle: str) -> str:
        """把 Nitter 链接尽量还原为 x.com 状态页。"""
        text = (link or "").strip()
        if not text:
            return f"https://x.com/{handle}" if handle else "https://x.com/"
        # .../status/123 或 .../status/123#m
        match = re.search(r"/status/(\d+)", text)
        if match and handle:
            return f"https://x.com/{handle}/status/{match.group(1)}"
        if handle:
            return f"https://x.com/{handle}"
        return text

    async def fetch_x_rss_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """获取 X/Twitter 科技账号动态（经 Nitter RSS，需外网代理）。"""
        if not (settings.HOTSPOT_EXTERNAL_PROXY or "").strip():
            logger.warning("X/RSS 跳过：未配置 HOTSPOT_EXTERNAL_PROXY")
            return []

        accounts = [
            str(a or "").strip().lstrip("@")
            for a in (settings.HOTSPOT_X_ACCOUNTS or [])
            if str(a or "").strip()
        ]
        nitter_bases = [
            str(b or "").strip().rstrip("/")
            for b in (settings.HOTSPOT_NITTER_BASE_URLS or ["https://nitter.net"])
            if str(b or "").strip()
        ]
        if not accounts or not nitter_bases:
            logger.warning("X/RSS 跳过：未配置账号或 Nitter 实例")
            return []

        per_account = max(2, (count + len(accounts) - 1) // len(accounts))
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        }
        collected: List[Dict[str, Any]] = []
        seen: set[str] = set()

        for handle in accounts:
            got = 0
            for base in nitter_bases:
                if got >= per_account:
                    break
                feed_url = f"{base}/{handle}/rss"
                try:
                    response = await self.external_http_client.get(
                        feed_url,
                        headers=headers,
                        timeout=15.0,
                    )
                    if response.status_code >= 400 or not (response.content or b"").strip():
                        logger.warning(
                            "Nitter RSS 不可用 %s -> %s",
                            feed_url,
                            response.status_code,
                        )
                        continue
                    loop = asyncio.get_event_loop()
                    feed = await loop.run_in_executor(
                        self._get_executor(),
                        partial(feedparser.parse, response.content),
                    )
                    entries = list(getattr(feed, "entries", []) or [])
                    if not entries:
                        continue
                    for entry in entries:
                        if got >= per_account:
                            break
                        title = str(getattr(entry, "title", "") or "").strip()
                        if not title:
                            continue
                        title = title.split("\n", 1)[0].strip()[:140]
                        key = title.lower()
                        if key in seen:
                            continue
                        seen.add(key)
                        raw_link = str(getattr(entry, "link", "") or "").strip()
                        item_url = self._nitter_status_to_x_url(raw_link, handle)
                        summary = str(getattr(entry, "summary", "") or "")
                        summary = re.sub(r"<[^>]+>", "", summary).strip()[:200] or None
                        published = (
                            getattr(entry, "published", None)
                            or getattr(entry, "updated", None)
                            or datetime.utcnow().isoformat()
                        )
                        collected.append(
                            {
                                "rank": 0,
                                "title": title,
                                "url": item_url,
                                "heat": max(500, (per_account - got) * 800),
                                "source": HotspotSource.X_RSS.value,
                                "category": HotspotCategory.TECH.value,
                                "summary": summary,
                                "tags": [f"@{handle}"],
                                "created_at": str(published),
                            }
                        )
                        got += 1
                    if got:
                        logger.info(
                            "X @%s 经 Nitter 获取 %s 条 (%s)",
                            handle,
                            got,
                            base,
                        )
                        break
                except Exception as e:  # noqa: BLE001
                    logger.warning(
                        "X/Nitter 失败 %s: %s: %s",
                        feed_url,
                        type(e).__name__,
                        e,
                    )
            # 账号之间稍作间隔，降低 Nitter 限流概率
            await asyncio.sleep(0.4)

        collected.sort(key=lambda x: x.get("heat", 0), reverse=True)
        hotspots = collected[:count]
        for i, item in enumerate(hotspots, start=1):
            item["rank"] = i
        if hotspots:
            logger.info("成功获取 X/RSS 动态 %s 条", len(hotspots))
        else:
            logger.error("X/RSS 动态为空（检查代理与 Nitter 实例）")
        return hotspots

    # ── 搜索需求源：真实搜索长尾词（360 联想为主，Bing 兜底）──
    # 微信搜一搜/搜狗/百度联想无服务端开放端点（实测反爬），360 与 Bing 的
    # suggest API 完全开放且中文质量高——这是 5118 长尾词挖掘的同源原始料。
    # 信任等级：proxy（搜索联想 ≠ 微信搜一搜，仅作需求方向代理信号）。
    SEARCH_SUGGEST_360_URL = "https://sug.so.360.cn/suggest"
    SEARCH_SUGGEST_BING_URL = "https://api.bing.com/osjson.aspx"

    async def _fetch_suggest_words_for_seed(self, seed: str) -> List[str]:
        """单个种子词的联想词列表：360 优先，失败回退 Bing。"""
        words: List[str] = []
        try:
            resp = await self.http_client.get(
                self.SEARCH_SUGGEST_360_URL,
                params={"word": seed, "encodein": "utf-8", "encodeout": "utf-8"},
                headers={"Referer": "https://www.so.com/"},
            )
            payload = resp.json()
            for item in (payload.get("result") or []):
                word = str((item or {}).get("word") or "").strip()
                if word and word != seed:
                    words.append(word)
        except Exception as e:  # noqa: BLE001
            logger.info("360 联想失败 %s: %s，回退 Bing", seed, type(e).__name__)
        if not words:
            try:
                resp = await self.http_client.get(
                    self.SEARCH_SUGGEST_BING_URL,
                    params={"query": seed},
                )
                payload = resp.json()
                if isinstance(payload, list) and len(payload) >= 2 and isinstance(payload[1], list):
                    words = [
                        str(w).strip()
                        for w in payload[1]
                        if str(w or "").strip() and str(w).strip() != seed
                    ]
            except Exception as e:  # noqa: BLE001
                logger.warning("Bing 联想失败 %s: %s", seed, type(e).__name__)
        return words

    async def fetch_search_suggest_hotspots(self, count: int = 20) -> List[Dict[str, Any]]:
        """搜索需求长尾词源：按配置种子展开联想词，供「今日可写」与标题需求评分共用。"""
        from urllib.parse import quote

        seeds = [s.strip() for s in (settings.HOTSPOT_SEARCH_SEEDS or []) if s and s.strip()]
        if not seeds:
            logger.warning("search_suggest 源未配置种子词（HOTSPOT_SEARCH_SEEDS），跳过")
            return []

        collected: Dict[str, Dict[str, Any]] = {}
        for seed in seeds:
            words = await self._fetch_suggest_words_for_seed(seed)
            for idx, word in enumerate(words):
                if word in collected:
                    continue
                collected[word] = {
                    "rank": len(collected) + 1,
                    "title": word,
                    "url": self._sanitize_external_url(f"https://www.so.com/s?q={quote(word)}"),
                    # RSS 无真实热度量纲，用名次伪热度，_apply_heat_scores 归一后跨源可比
                    "heat": max(1000, (len(words) - idx) * 200),
                    "source": HotspotSource.SEARCH_SUGGEST.value,
                    "category": HotspotCategory.GENERAL.value,
                    "summary": f"搜索需求词（{seed}·360/Bing 联想，proxy 信号）",
                    "tags": [seed],
                    "created_at": datetime.utcnow().isoformat(),
                }

        hotspots = list(collected.values())[:count]
        for i, item in enumerate(hotspots, start=1):
            item["rank"] = i
        if hotspots:
            logger.info("成功获取搜索需求词 %s 条", len(hotspots))
        else:
            logger.warning("搜索需求词为空（360/Bing 联想均失败）")
        return hotspots

    async def fetch_all_hotspots(
        self,
        sources: Optional[List[HotspotSource]] = None,
        count: int = 20
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        获取所有来源的热门话题

        Args:
            sources: 来源列表（不指定则获取所有）
            count: 每个来源获取数量

        Returns:
            按来源分类的话题列表
        """
        if sources is None:
            sources = list(self.FETCH_STRATEGIES.keys())

        results = {}

        # 并发获取各来源话题，使用 gather 和 return_exceptions 确保部分失败不影响整体。
        # 从 FETCH_STRATEGIES 注册表按枚举取 (key, 方法名),游标化 getattr 绑定方法,
        # 既消除 if/elif 分支爆炸,也让待抓取来源与默认全量列表天然一致。
        tasks = []
        source_names = []
        for source in sources:
            spec = self.FETCH_STRATEGIES.get(source)
            if spec is None:
                continue
            source_name, method_name = spec
            fetcher = getattr(self, method_name)
            tasks.append(fetcher(count))
            source_names.append(source_name)

        # 并行抓取；总超时放宽到 45s，避免多实例回退 + 官方 RSS 被过早掐断
        try:
            completed_tasks = await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True),
                timeout=45.0
            )
            
            for source_name, result in zip(source_names, completed_tasks):
                if isinstance(result, Exception):
                    logger.error(f"获取 {source_name} 话题失败: {str(result)}")
                    results[source_name] = []
                else:
                    results[source_name] = result
        except asyncio.TimeoutError:
            logger.warning("获取热点数据总超时，返回已有结果")
            # 为未完成的数据源填充空结果
            for source_name in source_names:
                if source_name not in results:
                    results[source_name] = []

        # 按来源归一化热度为可比的 heat_score(供跨源排序与落库)
        self._apply_heat_scores(results)

        # 更新缓存
        self._update_cache(results)

        return results

    async def fetch_all_hotspots_cached(
        self,
        sources: Optional[List[HotspotSource]] = None,
        count: int = 20,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """读接口的缓存优先抓取。

        读取接口(热点列表兜底、选题建议)重复触发全源外网抓取是主要浪费:
        单次可长达 45s 且烧外部 API 配额。本方法先看进程内缓存快照——
        缓存新鲜(默认 1 小时)且覆盖请求的全部来源时直接返回快照,不做任何外部
        IO;否则才回退到实时抓取。worker 使用的 fetch_all_hotspots 语义不变,
        仍总是抓最新,保证落库不读到过期数据。
        """
        requested = sources if sources is not None else list(self.FETCH_STRATEGIES.keys())
        requested_names = {s.value for s in requested}

        cached = self._get_cache()
        if cached and requested_names.issubset(cached.keys()):
            return cached

        return await self.fetch_all_hotspots(sources, count)

    async def get_merged_hotspots(
        self,
        sources: Optional[List[HotspotSource]] = None,
        count: int = 50
    ) -> List[Dict[str, Any]]:
        """
        获取合并后的热门话题列表（按热度排序）——实时路径，总是重新抓取。

        Args:
            sources: 来源列表
            count: 总数量

        Returns:
            合并后的话题列表
        """
        all_hotspots = await self.fetch_all_hotspots(sources)
        return self._merge_and_dedup(all_hotspots, count)

    async def get_merged_hotspots_cached(
        self,
        sources: Optional[List[HotspotSource]] = None,
        count: int = 50,
    ) -> List[Dict[str, Any]]:
        """合并后的热门话题——缓存读路径。

        优先使用进程内一小时内抓取过的快照(由 worker 定时刷新写入),命中即
        返回,避免读接口重复触发外部抓取(单次可长达 45s 且烧外部 API 配额);
        缓存未命中或未覆盖所需来源时才回退到实时抓取。
        """
        all_hotspots = await self.fetch_all_hotspots_cached(sources, count)
        return self._merge_and_dedup(all_hotspots, count)

    def _merge_and_dedup(
        self,
        all_hotspots: Dict[str, List[Dict[str, Any]]],
        count: int,
    ) -> List[Dict[str, Any]]:
        """把按来源分组的热点合并为一个跨源列表:按 heat_score 排序 + bigram 去重。

        被实时路径(get_merged_hotspots)与缓存路径(get_merged_hotspots_cached)共用,
        避免两处复制粘贴同一份排序/去重逻辑。
        """
        merged = []
        for source_name, hotspots in all_hotspots.items():
            merged.extend(hotspots)

        # 按归一化后的 heat_score 跨源排序(各源原始 heat 量纲不可比)
        merged.sort(key=lambda x: x.get('heat_score', 0), reverse=True)

        # 去重:标题 bigram 相似度超过 TITLE_DEDUP_THRESHOLD 视为重复。
        # bigram Jaccard 比字符集合 Jaccard 严格,阈值取 0.6(而非旧的 0.8)才能
        # 覆盖仅差一两字的近似标题。用 bigram 倒排索引把候选比较限定在
        # "共享至少一个 bigram"的已选项上,避免每个新标题与全部 seen 做 O(n²) 比较。
        unique_hotspots = []
        kept_norms = []                    # 已保留项的归一化标题
        bigram_index: Dict[str, set] = {}  # bigram -> 已保留项索引集合

        for hotspot in merged:
            title = hotspot.get('title', '')
            norm = self._normalize_title(title)
            if not norm:
                continue

            bigrams = self._title_bigrams(norm)
            # 收集共享 bigram 的候选项,只跟这些比较
            candidate_ids = set()
            for bg in bigrams:
                candidate_ids |= bigram_index.get(bg, set())

            is_duplicate = any(
                self._similarity(title, kept_norms[cid]) > self.TITLE_DEDUP_THRESHOLD
                for cid in candidate_ids
            )

            if not is_duplicate:
                new_id = len(kept_norms)
                unique_hotspots.append(hotspot)
                kept_norms.append(norm)
                for bg in bigrams:
                    bigram_index.setdefault(bg, set()).add(new_id)

            if len(unique_hotspots) >= count:
                break

        return unique_hotspots

    def _parse_heat(self, heat_str: str) -> int:
        """解析热度字符串为数字。

        兼容「705 万热度」「1.2万」「12,000」等常见格式。
        """
        text = str(heat_str or "").strip().replace(",", "").replace("，", "")
        if not text:
            return 0
        try:
            # 优先匹配「数字 + 万/亿」，忽略后缀如「热度」
            match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([万亿])?", text)
            if not match:
                digits = re.sub(r"[^0-9.]", "", text)
                return int(float(digits)) if digits else 0
            value = float(match.group(1))
            unit = match.group(2) or ""
            if unit == "万":
                return int(value * 10000)
            if unit == "亿":
                return int(value * 100000000)
            return int(value)
        except Exception:  # noqa: BLE001
            return 0

    def _normalize_title(self, title: str) -> str:
        """标题归一化,用于去重比较

        转小写并剔除标点、空白、emoji 等噪声字符,仅保留中日韩文字、
        字母与数字。使"iPhone16 发布!"与"iphone16发布"归一化后相等。
        """
        if not title:
            return ""
        # \w 覆盖字母数字下划线,补充中日韩统一表意文字区间
        return re.sub(r"[^\w一-鿿]", "", title.lower())

    def _title_bigrams(self, normalized: str) -> set:
        """生成字级 bigram 集合

        中文以单字为最小语义单位,字符集合 Jaccard 会把"华为发布"与
        "发布华为"判为完全相同。改用相邻двух字 bigram,可区分词序:
        "华为发布"→{华为,为发,发布},"发布华为"→{发布,布华,华为},
        交集仅 {华为,发布},相似度显著低于 1.0。
        """
        if len(normalized) < 2:
            return {normalized} if normalized else set()
        return {normalized[i:i + 2] for i in range(len(normalized) - 1)}

    def _similarity(self, str1: str, str2: str) -> float:
        """基于字级 bigram 的标题相似度(0.0-1.0)

        先归一化再比较:完全相同短路返回 1.0,否则计算 bigram Jaccard。
        """
        n1 = self._normalize_title(str1)
        n2 = self._normalize_title(str2)
        if not n1 or not n2:
            return 0.0
        if n1 == n2:
            return 1.0

        b1 = self._title_bigrams(n1)
        b2 = self._title_bigrams(n2)
        intersection = len(b1 & b2)
        union = len(b1 | b2)
        return intersection / union if union > 0 else 0.0

    def _apply_heat_scores(
        self, results: Dict[str, List[Dict[str, Any]]]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """按来源把热度归一化为可比的 heat_score(0-100)

        各源原始 heat 量纲不一(RSSHub 用排名伪造、B站用真实播放量、
        微博用真实热度值),直接混合排序会失真。改用各源都可靠提供的
        rank 做组内线性归一:排名第 1 → 100 分,组内末位分数最低。
        原始 heat 字段保留不动,仅新增 heat_score 供跨源排序与落库。
        """
        for items in results.values():
            n = len(items)
            if n == 0:
                continue
            for item in items:
                rank = item.get("rank", 0) or 0
                if rank >= 1:
                    item["heat_score"] = round((n - rank + 1) / n * 100, 2)
                else:
                    item["heat_score"] = 0.0
        return results

    def _update_cache(self, data: Dict[str, List[Dict[str, Any]]]):
        """更新缓存"""
        self.cache = {
            "data": data,
            "timestamp": datetime.utcnow()
        }

    def _get_cache(self) -> Optional[Dict[str, Any]]:
        """获取缓存"""
        if not self.cache:
            return None

        timestamp = self.cache.get("timestamp")
        if datetime.utcnow() - timestamp > timedelta(seconds=self.cache_duration):
            return None

        return self.cache.get("data")

    async def generate_topic_suggestions(
        self,
        sources: Optional[List[HotspotSource]] = None,
        count: int = 10,
        suggestion_count: int = 5
    ) -> Dict[str, Any]:
        """
        基于热点生成 AI 选题建议

        Args:
            sources: 热点来源列表
            count: 每个来源获取的热点数量
            suggestion_count: 生成的选题建议数量

        Returns:
            选题建议列表
        """
        try:
            # 获取热点数据:走缓存读路径,命中进程内近一小时快照即不触发外网抓取。
            # 原实现每次选题都实时抓全源(最长 45s 且烧外部配额),现优先复用
            # worker 落库前写入的快照,命中时秒级返回。
            if sources:
                hotspots = await self.get_merged_hotspots(sources, count)
            else:
                hotspots = await self.get_merged_hotspots_cached(None, count)

            if not hotspots:
                return {
                    "success": False,
                    "message": "未获取到热点数据",
                    "suggestions": []
                }

            # 取前 15 个热点进行分析
            top_hotspots = hotspots[:15]
            hotspot_list = "\n".join([
                f"{i+1}. {h['title']} (热度: {h['heat']}, 来源: {h['source']})"
                for i, h in enumerate(top_hotspots)
            ])

            # 构建提示词
            prompt = f"""你是一个资深的内容策划专家，擅长从热点中挖掘有价值的选题。

请分析以下热点列表，找出 {suggestion_count} 个适合作为自媒体文章选题的主题。

热点列表：
{hotspot_list}

请输出 {suggestion_count} 个选题建议，每个建议包含：
1. 选题标题（吸引眼球，18-28字）
2. 热度评分（0-100，基于热点热度）
3. 推荐理由（为什么这个选题有价值）
4. 适合的风格（专业/轻松/幽默）
5. 目标读者群
6. 关键词标签（3-5个）

请以JSON格式返回，格式如下：
[
  {{
    "title": "选题标题",
    "heat_score": 85,
    "reason": "推荐理由",
    "style": "专业",
    "target_audience": "目标读者群",
    "keywords": ["关键词1", "关键词2", "关键词3"],
    "related_hotspots": ["相关热点1", "相关热点2"]
  }}
]

确保选题标题有吸引力，符合微信生态特点。"""

            # 调用 AI 服务
            from .unified_ai_service import unified_ai_service

            messages = [
                {"role": "system", "content": "你是一个专业的自媒体内容策划专家，擅长从热点中挖掘有价值的选题。"},
                {"role": "user", "content": prompt}
            ]

            response = await unified_ai_service.generate(
                messages=messages,
                temperature=0.7,
                max_tokens=3000
            )

            # 解析 AI 响应
            import json
            import re

            content = response.content

            # 提取 JSON
            json_match = re.search(r'\[.*\]', content, re.DOTALL)
            if json_match:
                try:
                    suggestions = json.loads(json_match.group(0))
                except json.JSONDecodeError:
                    logger.warning("AI 返回的 JSON 解析失败，使用备用解析")
                    suggestions = self._parse_suggestions_fallback(content, suggestion_count)
            else:
                suggestions = self._parse_suggestions_fallback(content, suggestion_count)

            logger.info(f"成功生成 {len(suggestions)} 个选题建议")
            return {
                "success": True,
                "suggestions": suggestions,
                "hotspots_used": len(top_hotspots)
            }

        except Exception as e:
            logger.error(f"生成选题建议失败: {str(e)}")
            return {
                "success": False,
                "message": f"生成选题建议失败: {str(e)}",
                "suggestions": []
            }

    def _parse_suggestions_fallback(self, content: str, count: int) -> List[Dict[str, Any]]:
        """备用选题解析方法"""
        import re

        suggestions = []

        # 尝试提取标题
        title_pattern = r'(?:标题|title)[:：]\s*["\']([^"\']+)["\']'
        titles = re.findall(title_pattern, content, re.IGNORECASE)

        for i, title in enumerate(titles[:count]):
            suggestions.append({
                "title": title,
                "heat_score": max(60, 90 - i * 5),
                "reason": "基于热点分析推荐",
                "style": "专业",
                "target_audience": "科技爱好者",
                "keywords": ["科技", "热点"],
                "related_hotspots": []
            })

        return suggestions

    async def persist_hotspots(
        self,
        session: AsyncSession,
        results: Dict[str, List[Dict[str, Any]]]
    ) -> Dict[str, Any]:
        """
        将抓取结果落库

        逻辑:
        - 以 (source, title) 为幂等键 upsert 到 Hotspot
          - 命中已有行:更新 heat/rank/url,追加热度历史点并重算趋势,置 is_active=True
          - 未命中:插入新行
        - 本轮某来源下未再出现的旧热点置 is_active=False(保留历史,不物理删除)
        - 按整点聚合写入 HotspotTrend((source, hour) 唯一)

        Args:
            session: 数据库会话
            results: fetch_all_hotspots 返回的按来源分组结果

        Returns:
            {"inserted": int, "updated": int, "deactivated": int, "trends": int}
        """
        from ..models.hotspot import Hotspot

        now = datetime.utcnow()
        inserted = 0
        updated = 0
        deactivated = 0

        for source, items in results.items():
            # 本轮该来源出现的标题集合,用于随后下线消失的旧热点
            seen_titles: set[str] = set()

            # 收集本轮需要 upsert 的 (title -> item)，去重后一次批量查询既有行，
            # 把原先每个 item 一次 SELECT（N+1）收敛为每来源一次 IN 查询，
            # 用内存字典做 (source,title) 哈希索引，命中 O(1)。
            pending: dict[str, Any] = {}
            for item in items:
                title = item.get("title", "").strip()
                if not title:
                    continue
                seen_titles.add(title)
                pending.setdefault(title, item)

            if pending:
                existing_rows = await session.scalars(
                    select(Hotspot).where(
                        Hotspot.source == source,
                        Hotspot.title.in_(list(pending)),
                    )
                )
                by_title = {row.title: row for row in existing_rows}

                for title, item in pending.items():
                    row = by_title.get(title)
                    heat = item.get("heat", 0) or 0
                    rank = item.get("rank", 0) or 0
                    # 归一化后的可比分数(0-100),由 _apply_heat_scores 在抓取后写入
                    heat_score = item.get("heat_score", 0.0) or 0.0
                    # 入库前最终清洗：所有来源(含直连 API fallback 存的第三方 URL)
                    # 统一过安全校验,防伪协议/userinfo 注入进入前端 href
                    url = self._sanitize_external_url(item.get("url"))
                    category = item.get("category")

                    if row is not None:
                        row.rank = rank
                        row.url = url
                        row.category = category
                        row.heat = heat
                        row.heat_score = heat_score
                        row.is_active = True
                        row.updated_at = now
                        # 复用模型内的历史追加逻辑(限长 96 点 + 自动算 heat_trend)
                        row.add_heat_point(heat)
                        updated += 1
                    else:
                        new_row = Hotspot(
                            rank=rank,
                            title=title,
                            url=url,
                            source=source,
                            category=category,
                            heat=heat,
                            heat_score=heat_score,
                            is_active=True,
                            created_at=now,
                            updated_at=now,
                        )
                        # 初始化第一个历史点
                        new_row.add_heat_point(heat)
                        session.add(new_row)
                        inserted += 1

            # 下线本轮未出现的旧热点(仅当该来源本轮确实抓到了数据才执行,
            # 避免某来源整体抓取失败时误将全部历史热点下线)
            if seen_titles:
                stale_rows = await session.scalars(
                    select(Hotspot).where(
                        Hotspot.source == source,
                        Hotspot.is_active == True,  # noqa: E712
                        Hotspot.title.notin_(seen_titles),
                    )
                )
                for stale in stale_rows:
                    stale.is_active = False
                    stale.updated_at = now
                    deactivated += 1

        trend_count = await self._aggregate_trends(session, results, now)

        await session.commit()

        return {
            "inserted": inserted,
            "updated": updated,
            "deactivated": deactivated,
            "trends": trend_count,
        }

    async def _aggregate_trends(
        self,
        session: AsyncSession,
        results: Dict[str, List[Dict[str, Any]]],
        now: datetime,
    ) -> int:
        """
        按整点聚合各来源的热点统计,upsert 到 HotspotTrend

        Args:
            session: 数据库会话
            results: 抓取结果
            now: 本轮统一时间戳

        Returns:
            本轮写入/更新的趋势记录数
        """
        from ..models.hotspot import HotspotTrend

        hour = now.replace(minute=0, second=0, microsecond=0)
        count = 0

        for source, items in results.items():
            if not items:
                continue

            heats = [it.get("heat", 0) or 0 for it in items]
            category_dist: Dict[str, int] = {}
            for it in items:
                cat = it.get("category") or "general"
                category_dist[cat] = category_dist.get(cat, 0) + 1

            total = len(items)
            avg_heat = sum(heats) / total if total else 0.0
            max_heat = max(heats) if heats else 0
            min_heat = min(heats) if heats else 0

            trend = await session.scalar(
                select(HotspotTrend).where(
                    HotspotTrend.source == source,
                    HotspotTrend.hour == hour,
                )
            )

            if trend is not None:
                # 同一小时内多次抓取:以最新一轮统计覆盖
                trend.total_hotspots = total
                trend.avg_heat = avg_heat
                trend.max_heat = max_heat
                trend.min_heat = min_heat
                trend.category_distribution = json.dumps(category_dist, ensure_ascii=False)
            else:
                session.add(HotspotTrend(
                    source=source,
                    hour=hour,
                    total_hotspots=total,
                    avg_heat=avg_heat,
                    max_heat=max_heat,
                    min_heat=min_heat,
                    category_distribution=json.dumps(category_dist, ensure_ascii=False),
                    created_at=now,
                ))
            count += 1

        return count

    async def close(self):
        """释放常驻资源:HTTP 客户端与 RSS 解析线程池。

        由 FastAPI lifespan 关闭钩子统一调用,避免单例持有的连接/线程泄漏。
        """
        await self.http_client.aclose()
        await self.external_http_client.aclose()
        if self._executor is not None:
            self._executor.shutdown(wait=False)
            self._executor = None


# 全局实例
hotspot_service = HotspotService()
