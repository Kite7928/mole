"""
热点持久化 persist_hotspots / _aggregate_trends 单元测试

覆盖点:
1. 首次插入:新建行,热度历史含 1 个点
2. 二次同标题:同一行更新,历史含 2 个点,heat_trend 已计算
3. 消失的旧热点:置 is_active=False(不物理删除)
4. 趋势聚合:(source, hour) 仅 1 行,avg/max/min 正确
5. 幂等:同一批数据连跑两次不产生重复行
"""

import pytest
from datetime import datetime
from sqlalchemy import select, func

from app.services.hotspot_service import hotspot_service
from app.models.hotspot import Hotspot, HotspotTrend


def _make_results(weibo_items):
    """构造 fetch_all_hotspots 风格的分组结果"""
    return {"weibo": weibo_items}


def _item(rank, title, heat, category="social", url=None):
    return {
        "rank": rank,
        "title": title,
        "url": url or f"https://example.com/{rank}",
        "heat": heat,
        "source": "weibo",
        "category": category,
        "tags": [],
        "created_at": datetime.utcnow().isoformat(),
    }


@pytest.mark.asyncio
async def test_first_insert_creates_rows_with_one_history_point(db_session):
    """首次插入:新建行,热度历史含 1 个点"""
    results = _make_results([
        _item(1, "话题A", 100000),
        _item(2, "话题B", 50000),
    ])

    stat = await hotspot_service.persist_hotspots(db_session, results)

    assert stat["inserted"] == 2
    assert stat["updated"] == 0

    rows = (await db_session.scalars(select(Hotspot))).all()
    assert len(rows) == 2

    row_a = next(r for r in rows if r.title == "话题A")
    assert row_a.heat == 100000
    assert row_a.is_active is True
    import json
    hist = json.loads(row_a.heat_history)
    assert len(hist) == 1
    assert hist[0]["heat"] == 100000


@pytest.mark.asyncio
async def test_second_run_updates_same_row_and_appends_history(db_session):
    """二次同标题:同一行更新,历史含 2 个点,heat_trend 已计算"""
    import json

    first = _make_results([_item(1, "话题A", 100000)])
    await hotspot_service.persist_hotspots(db_session, first)

    # 第二轮:同标题、热度上升
    second = _make_results([_item(1, "话题A", 150000)])
    stat = await hotspot_service.persist_hotspots(db_session, second)

    assert stat["inserted"] == 0
    assert stat["updated"] == 1

    rows = (await db_session.scalars(select(Hotspot))).all()
    # 关键:未产生重复行
    assert len(rows) == 1

    row = rows[0]
    assert row.heat == 150000
    hist = json.loads(row.heat_history)
    assert len(hist) == 2
    assert hist[-1]["heat"] == 150000


@pytest.mark.asyncio
async def test_disappeared_hotspot_is_deactivated_not_deleted(db_session):
    """消失的旧热点:置 is_active=False,行仍存在"""
    first = _make_results([
        _item(1, "话题A", 100000),
        _item(2, "话题B", 50000),
    ])
    await hotspot_service.persist_hotspots(db_session, first)

    # 第二轮:话题B 消失,只剩话题A
    second = _make_results([_item(1, "话题A", 120000)])
    stat = await hotspot_service.persist_hotspots(db_session, second)

    assert stat["deactivated"] == 1

    rows = (await db_session.scalars(select(Hotspot))).all()
    # 未物理删除:仍是 2 行
    assert len(rows) == 2

    row_b = next(r for r in rows if r.title == "话题B")
    assert row_b.is_active is False

    row_a = next(r for r in rows if r.title == "话题A")
    assert row_a.is_active is True


@pytest.mark.asyncio
async def test_trend_aggregation_single_row_per_source_hour(db_session):
    """趋势聚合:(source, hour) 仅 1 行,统计值正确"""
    import json

    results = _make_results([
        _item(1, "话题A", 100000, category="social"),
        _item(2, "话题B", 50000, category="tech"),
        _item(3, "话题C", 30000, category="social"),
    ])
    stat = await hotspot_service.persist_hotspots(db_session, results)

    assert stat["trends"] == 1

    trends = (await db_session.scalars(select(HotspotTrend))).all()
    assert len(trends) == 1

    t = trends[0]
    assert t.source == "weibo"
    assert t.total_hotspots == 3
    assert t.max_heat == 100000
    assert t.min_heat == 30000
    assert t.avg_heat == pytest.approx((100000 + 50000 + 30000) / 3)

    dist = json.loads(t.category_distribution)
    assert dist["social"] == 2
    assert dist["tech"] == 1


@pytest.mark.asyncio
async def test_trend_same_hour_upserts_not_duplicates(db_session):
    """同一小时内多次抓取:趋势记录被覆盖而非新增"""
    results1 = _make_results([_item(1, "话题A", 100000)])
    await hotspot_service.persist_hotspots(db_session, results1)

    results2 = _make_results([
        _item(1, "话题A", 120000),
        _item(2, "话题B", 60000),
    ])
    await hotspot_service.persist_hotspots(db_session, results2)

    trends = (await db_session.scalars(select(HotspotTrend))).all()
    # 同一小时仍只有 1 行
    assert len(trends) == 1
    # 以最新一轮统计覆盖
    assert trends[0].total_hotspots == 2
    assert trends[0].max_heat == 120000


@pytest.mark.asyncio
async def test_idempotent_no_duplicate_rows(db_session):
    """幂等:同一批数据连跑两次不产生重复行"""
    results = _make_results([
        _item(1, "话题A", 100000),
        _item(2, "话题B", 50000),
    ])

    await hotspot_service.persist_hotspots(db_session, results)
    await hotspot_service.persist_hotspots(db_session, results)

    total = await db_session.scalar(select(func.count()).select_from(Hotspot))
    assert total == 2


@pytest.mark.asyncio
async def test_empty_title_skipped(db_session):
    """空标题项被跳过,不入库"""
    results = _make_results([
        _item(1, "", 100000),
        _item(2, "有效话题", 50000),
    ])
    stat = await hotspot_service.persist_hotspots(db_session, results)

    assert stat["inserted"] == 1
    rows = (await db_session.scalars(select(Hotspot))).all()
    assert len(rows) == 1
    assert rows[0].title == "有效话题"


@pytest.mark.asyncio
async def test_failed_source_does_not_deactivate_history(db_session):
    """某来源本轮抓取为空时,不误将该来源历史热点全部下线"""
    first = _make_results([_item(1, "话题A", 100000)])
    await hotspot_service.persist_hotspots(db_session, first)

    # 第二轮该来源抓取失败(空列表)
    second = {"weibo": []}
    await hotspot_service.persist_hotspots(db_session, second)

    rows = (await db_session.scalars(select(Hotspot))).all()
    assert len(rows) == 1
    # 因本轮无 seen_titles,不执行下线逻辑,话题A 仍 active
    assert rows[0].is_active is True


# ----- P1: 去重算法(字级 bigram) -----

def test_similarity_distinguishes_word_order():
    """字级 bigram 能区分词序:'华为发布'与'发布华为'不应判为重复

    旧的字符集合 Jaccard 会把二者判为 1.0(字符集合完全一致),
    bigram 交集仅 {华为,发布}(相似度 0.5),低于去重阈值 0.6,不判重。
    """
    sim = hotspot_service._similarity("华为发布", "发布华为")
    assert sim < hotspot_service.TITLE_DEDUP_THRESHOLD


def test_similarity_ignores_punctuation_and_case():
    """归一化剔除标点大小写:'iPhone16 发布!'与'iphone16发布'应判为相同"""
    sim = hotspot_service._similarity("iPhone16 发布!", "iphone16发布")
    assert sim == 1.0


def test_similarity_detects_near_duplicates():
    """高度相似标题(仅一字差异)应超过去重阈值被判重

    仅差一字的两个标题,bigram 相似度约 0.73,高于阈值 0.6,
    应判为重复。这正是 bigram 相比旧字符集合 Jaccard 仍能
    捕获近似重复的场景。
    """
    sim = hotspot_service._similarity(
        "某明星官宣结婚引发热议", "某明星官宣结婚引热议"
    )
    assert sim > hotspot_service.TITLE_DEDUP_THRESHOLD


def test_similarity_empty_returns_zero():
    """空标题相似度为 0,不误判"""
    assert hotspot_service._similarity("", "话题") == 0.0
    assert hotspot_service._similarity("话题", "") == 0.0


# ----- P1: 热度归一化(heat_score) -----

def test_apply_heat_scores_rank_based_normalization():
    """按组内排名归一:第 1 名=100 分,末名分数最低,跨源可比"""
    results = {
        "weibo": [_item(1, "微博1", 999), _item(2, "微博2", 500)],
        "bilibili": [
            {"rank": 1, "title": "B1", "heat": 10_000_000, "source": "bilibili",
             "category": "entertainment", "url": "x", "created_at": "t"},
        ],
    }
    scored = hotspot_service._apply_heat_scores(results)

    # 微博组:rank1 -> 100, rank2 -> 50
    assert scored["weibo"][0]["heat_score"] == 100.0
    assert scored["weibo"][1]["heat_score"] == 50.0
    # B站组只有 1 个:rank1 -> 100(与原始 heat 千万级无关,量纲被消除)
    assert scored["bilibili"][0]["heat_score"] == 100.0


def test_apply_heat_scores_empty_source_untouched():
    """空来源不报错,跳过"""
    results = {"weibo": [], "zhihu": [_item(1, "知乎1", 100)]}
    scored = hotspot_service._apply_heat_scores(results)
    assert scored["weibo"] == []
    assert scored["zhihu"][0]["heat_score"] == 100.0


# ----- P1: heat_score 落库 -----

@pytest.mark.asyncio
async def test_persist_stores_heat_score(db_session):
    """persist 应把归一化后的 heat_score 写入库,供跨源排序"""
    results = _make_results([_item(1, "话题A", 100000), _item(2, "话题B", 50000)])
    # 模拟抓取管线:先归一化再落库
    hotspot_service._apply_heat_scores(results)

    await hotspot_service.persist_hotspots(db_session, results)

    rows = (await db_session.scalars(select(Hotspot))).all()
    row_a = next(r for r in rows if r.title == "话题A")
    row_b = next(r for r in rows if r.title == "话题B")
    assert row_a.heat_score == 100.0
    assert row_b.heat_score == 50.0
