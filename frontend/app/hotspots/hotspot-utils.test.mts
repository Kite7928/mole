import assert from 'node:assert/strict'
import test from 'node:test'
import {
  CAT_FEED_MIN_WRITE_SCORE,
  computeWriteScore,
  filterAndSortHotspots,
  formatRelativeTime,
  getWritingRecommendation,
  isForbiddenTopic,
  mapCanonicalHotspot,
  mapNewsItem,
  scoreClassicFit,
} from './hotspot-utils.ts'

const NOW = Date.parse('2026-07-20T12:00:00Z')

test('按可写分给出克制的写作建议', () => {
  assert.equal(getWritingRecommendation(85).level, 'priority')
  assert.equal(getWritingRecommendation(70).level, 'consider')
  assert.equal(getWritingRecommendation(30).level, 'watch')
})

test('格式化相对时间并对无效时间保持诚实', () => {
  assert.equal(formatRelativeTime('2026-07-20T10:00:00Z', NOW), '2小时前')
  assert.equal(formatRelativeTime('2026-07-20T11:45:00Z', NOW), '15分钟前')
  assert.equal(formatRelativeTime(null, NOW), '时间未知')
  assert.equal(formatRelativeTime('not-a-date', NOW), '时间未知')
})

test('将未知新闻 JSON 映射为含可写分的稳定类型', () => {
  const item = mapNewsItem({
    id: 1,
    title: '  示例  ',
    summary: '<p>摘要内容</p>',
    url: 'https://example.com',
    source: 'rss',
    source_name: '示例来源',
    hot_score: 82,
    published_at: '2026-07-20T10:00:00Z',
    created_at: '2026-07-20T10:05:00Z',
  }, NOW)

  assert.equal(item?.title, '示例')
  assert.equal(item?.summary, '摘要内容')
  assert.equal(item?.sourceName, '示例来源')
  assert.equal(item?.hotScore, 82)
  assert.equal(typeof item?.writeScore, 'number')
  assert.equal(typeof item?.classicScore, 'number')
  assert.ok(Array.isArray(item?.classicTags))
  assert.equal(item?.publishedAt, '2026-07-20T10:00:00Z')
  assert.equal(mapNewsItem({ title: '', url: '' }), null)
})

test('mapCanonicalHotspot 读取 heat_score/origin/stable_key', () => {
  const item = mapCanonicalHotspot({
    id: 9,
    title: 'Canonical 条目',
    url: 'https://example.com/c',
    source: 'weibo',
    source_name: '微博热搜',
    heat_score: 91,
    heat_raw: 12000,
    origin: 'hotspot_table',
    stable_key: 'abc123',
    summary: '摘要',
    created_at: '2026-07-20T10:00:00Z',
  }, NOW)

  assert.equal(item?.id, 9)
  assert.equal(item?.hotScore, 91)
  assert.equal(item?.heatScore, 91)
  assert.equal(item?.origin, 'hotspot_table')
  assert.equal(item?.stableKey, 'abc123')
  assert.equal(item?.canCreateArticle, true)
  assert.equal(mapCanonicalHotspot({ id: 1 }), null)
})

test('mapCanonicalHotspot 允许 live 无 id 展示但不可成稿', () => {
  const item = mapCanonicalHotspot({
    title: 'Live 条目',
    url: 'https://example.com/live',
    source: 'weibo',
    heat_score: 40,
    origin: 'live',
    stable_key: 'livekey1',
  }, NOW)
  assert.ok(item)
  assert.equal(item?.id, null)
  assert.equal(item?.canCreateArticle, false)
  assert.equal(item?.origin, 'live')
})

test('mapCanonicalHotspot 在仅有 heat 时回退', () => {
  const item = mapCanonicalHotspot({
    id: 3,
    title: '仅 heat',
    url: 'https://example.com/h',
    source: 'zhihu',
    heat: 66,
  }, NOW)
  assert.equal(item?.hotScore, 66)
})

test('平台筛选使用 source id 而非中文 name', () => {
  const items = [
    mapCanonicalHotspot({
      id: 1,
      title: '微博热点',
      url: 'https://example.com/1',
      source: 'weibo',
      source_name: 'weibo',
      heat_score: 80,
    }, NOW),
    mapCanonicalHotspot({
      id: 2,
      title: '知乎热点',
      url: 'https://example.com/2',
      source: 'zhihu',
      source_name: 'zhihu',
      heat_score: 70,
    }, NOW),
  ].filter((item): item is NonNullable<typeof item> => item !== null)

  const byId = filterAndSortHotspots(items, {
    query: '',
    source: 'weibo',
    minScore: 0,
    maxScore: 100,
    timeRange: 'all',
    sortBy: 'hot',
    feedScope: 'beach',
  }, NOW)
  assert.equal(byId.length, 1)
  assert.equal(byId[0].source, 'weibo')

  const byChineseName = filterAndSortHotspots(items, {
    query: '',
    source: '微博热搜',
    minScore: 0,
    maxScore: 100,
    timeRange: 'all',
    sortBy: 'hot',
    feedScope: 'beach',
  }, NOW)
  assert.equal(byChineseName.length, 0)
})

test('制度/人物类标题古典分高于纯科技标题', () => {
  const classic = scoreClassicFit('王安石变法与当代监管改革的对照', '制度兴衰与政策取舍')
  const plain = scoreClassicFit('某芯片厂商发布新驱动', '驱动更新日志')
  assert.ok(classic.classicScore > plain.classicScore)
  assert.ok(classic.classicTags.includes('制度兴衰') || classic.classicTags.includes('人物对照'))
})

test('可写分对过旧与敏感题降权', () => {
  const fresh = computeWriteScore(90, 80, '2026-07-20T10:00:00Z', null, '改革争议', '', NOW)
  const old = computeWriteScore(90, 80, '2026-07-16T10:00:00Z', null, '改革争议', '', NOW)
  const sensitive = computeWriteScore(90, 80, '2026-07-20T10:00:00Z', null, '爆炸事故', '', NOW)
  assert.ok(fresh > old)
  assert.ok(sensitive < fresh)
})

test('默认按可写分排序，不修改原数组', () => {
  const items = [
    mapNewsItem({ id: 1, title: 'AI 芯片发布', url: 'https://a.example', source: 'a', source_name: '来源 A', hot_score: 95, created_at: '2026-07-20T11:30:00Z' }, NOW),
    mapNewsItem({ id: 2, title: '王安石变法与当代监管改革', url: 'https://b.example', source: 'b', source_name: '来源 B', hot_score: 70, created_at: '2026-07-20T11:00:00Z' }, NOW),
  ].filter((item): item is NonNullable<typeof item> => item !== null)
  const originalIds = items.map((item) => item.id)

  const result = filterAndSortHotspots(items, {
    query: '',
    source: 'all',
    minScore: 0,
    maxScore: 100,
    timeRange: 'all',
    sortBy: 'writable',
    feedScope: 'beach',
  }, NOW)

  assert.equal(result.length, 2)
  // 制度类虽热度更低，可写分应不低于纯芯片题或至少排序可预测
  assert.ok(result[0].writeScore >= result[1].writeScore)
  assert.deepEqual(items.map((item) => item.id), originalIds)
})

test('按搜索、来源、时间和分数筛选', () => {
  const items = [
    mapNewsItem({ id: 1, title: 'AI 芯片发布', url: 'https://a.example', source: 'a', source_name: '来源 A', hot_score: 70, created_at: '2026-07-20T11:30:00Z' }, NOW),
    mapNewsItem({ id: 2, title: 'AI 应用更新', url: 'https://b.example', source: 'b', source_name: '来源 B', hot_score: 90, created_at: '2026-07-20T08:00:00Z' }, NOW),
    mapNewsItem({ id: 3, title: '其他消息', url: 'https://c.example', source: 'a', source_name: '来源 A', hot_score: 95, created_at: '2026-07-19T08:00:00Z' }, NOW),
  ].filter((item): item is NonNullable<typeof item> => item !== null)

  const result = filterAndSortHotspots(items, {
    query: 'AI',
    source: 'a',
    minScore: 0,
    maxScore: 100,
    timeRange: '24h',
    sortBy: 'hot',
    feedScope: 'beach',
  }, NOW)

  assert.deepEqual(result.map((item) => item.id), [1])
})

test('相关度排序优先标题命中，再参考可写分', () => {
  const items = [
    mapNewsItem({ id: 1, title: '普通摘要', summary: 'AI 出现在摘要', url: 'https://a.example', source: 'a', hot_score: 95 }, NOW),
    mapNewsItem({ id: 2, title: 'AI 出现在标题', summary: '普通摘要', url: 'https://b.example', source: 'a', hot_score: 60 }, NOW),
  ].filter((item): item is NonNullable<typeof item> => item !== null)

  const result = filterAndSortHotspots(items, {
    query: 'AI',
    source: 'all',
    minScore: 0,
    maxScore: 100,
    timeRange: 'all',
    sortBy: 'relevance',
    feedScope: 'beach',
  }, NOW)

  assert.deepEqual(result.map((item) => item.id), [2, 1])
})

test('禁写清单拦住无结构灾难和纯盘面，放过人设翻车', () => {
  assert.equal(isForbiddenTopic('矿难遇难人数上升', ''), true)
  assert.equal(isForbiddenTopic('北向资金今日净流入', '收盘点位创新高'), true)
  assert.equal(isForbiddenTopic('明星人设翻车后致歉', '评论区两难'), false)
})

test('猫日更池默认丢掉禁写题和低可写分', () => {
  const items = [
    mapNewsItem({
      id: 1,
      title: '王安石变法与当代监管改革',
      url: 'https://a.example',
      source: 'zhihu',
      hot_score: 88,
      created_at: '2026-07-20T11:00:00Z',
    }, NOW),
    mapNewsItem({
      id: 2,
      title: '北向资金今日净流入与收盘点位',
      url: 'https://b.example',
      source: 'weibo',
      hot_score: 99,
      created_at: '2026-07-20T11:30:00Z',
    }, NOW),
  ].filter((item): item is NonNullable<typeof item> => item !== null)

  const catFeed = filterAndSortHotspots(items, {
    query: '',
    source: 'all',
    minScore: 0,
    maxScore: 100,
    timeRange: '24h',
    sortBy: 'writable',
    feedScope: 'cat',
  }, NOW)
  const beach = filterAndSortHotspots(items, {
    query: '',
    source: 'all',
    minScore: 0,
    maxScore: 100,
    timeRange: '24h',
    sortBy: 'hot',
    feedScope: 'beach',
  }, NOW)

  assert.ok(catFeed.every((item) => item.writeScore >= CAT_FEED_MIN_WRITE_SCORE))
  assert.equal(catFeed.some((item) => item.id === 2), false)
  assert.ok(beach.some((item) => item.id === 2))
})
