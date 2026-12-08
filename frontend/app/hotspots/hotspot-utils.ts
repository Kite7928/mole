import type {
  ClassicAngleTag,
  HotNewsItem,
  HotspotFilters,
  WritingRecommendation,
} from './hotspot-types'

const SOURCE_LOGOS: Record<string, string> = {
  ithome: '🏠',
  baidu: '🔍',
  kr36: '🚀',
  sspai: '⚡',
  huxiu: '🐯',
  tmpost: '💎',
  infoq: '📡',
  juejin: '🔧',
  zhihu_daily: '📚',
  oschina: '🌐',
  zhihu: '📖',
  weibo: '📱',
  bilibili: '📺',
  douyin: '🎵',
  toutiao: '📰',
  reddit: '🟠',
  bluesky: '☁️',
  x_rss: '🐦',
  search_suggest: '🔎',
}

const SOURCE_NAMES: Record<string, string> = {
  weibo: '微博热搜',
  zhihu: '知乎热榜',
  bilibili: 'B站热门',
  douyin: '抖音热点',
  toutiao: '今日头条',
  kr36: '36氪',
  sspai: '少数派',
  reddit: 'Reddit',
  bluesky: 'Bluesky',
  x_rss: 'X/RSSHub',
  search_suggest: '搜索需求',
  ithome: 'IT之家',
  huxiu: '虎嗅',
  infoq: 'InfoQ',
  oschina: '开源中国',
}

export function getSourceName(source: string, fallback?: string | null): string {
  const key = (source || '').trim()
  if (SOURCE_NAMES[key]) return SOURCE_NAMES[key]
  const fb = (fallback || '').trim()
  if (fb && fb !== key) return fb
  return key || '未知来源'
}

const TIME_RANGE_MS: Record<Exclude<HotspotFilters['timeRange'], 'all'>, number> = {
  '1h': 60 * 60 * 1000,
  '6h': 6 * 60 * 60 * 1000,
  '24h': 24 * 60 * 60 * 1000,
  '7d': 7 * 24 * 60 * 60 * 1000,
}

/** 古典滤镜关键词 → 角度标签（规则向，无模型依赖）
 *  定位：博览群书的人写今事——标签只提示「可借哪类古典武器」，
 *  不把消费/体验题误标成制度兴衰。
 */
const CLASSIC_RULES: Array<{ tag: ClassicAngleTag; weight: number; patterns: RegExp[] }> = [
  {
    tag: '人物对照',
    weight: 24,
    patterns: [
      /人物|名将|帝王|皇帝|首相|总统|主席|CEO|老板|创始人|宰相|将军|英雄|奸臣|忠臣|政治家|领袖/,
      /对照|对比|像|如同|仿佛|知音|心声|选手|搭配|体验|开箱|测评|好物|音箱|耳机/,
    ],
  },
  {
    tag: '朝代隐喻',
    weight: 16,
    patterns: [
      // 仅当文本真有兴亡/王朝语义；单独「换代/进化」不够
      /朝代|王朝|帝国|兴亡|更迭|盛世|乱世|崩溃|瓦解|中兴|末世/,
      /秦制|汉唐|两宋|大明|大清|罗马|拜占庭/,
    ],
  },
  {
    tag: '典故直用',
    weight: 18,
    patterns: [
      /典故|成语|古训|箴言|名句|经书|史书|资治通鉴|史记|论语|孟子/,
      /商鞅|王安石|苏轼|岳飞|曹操|诸葛亮|韩信|项羽|刘邦/,
    ],
  },
  {
    tag: '制度兴衰',
    weight: 20,
    patterns: [
      /制度|改革|变法|政策|法规|监管|税|科举|官僚|吏治|腐败|反腐|集权|分权/,
      /治理|行政|体制|法案|合规|牌照|部委/,
    ],
  },
  {
    tag: '道德困境',
    weight: 18,
    patterns: [
      /道德|伦理|正义|公义|忠|义|仁|廉|贪|耻辱|脸面|气节|操守|底线/,
      /争议|两难|取舍|代价|牺牲|良心|人设|翻车/,
    ],
  },
]

const SENSITIVE_PATTERNS = [
  /爆炸|血腥|色情|赌博|毒品|自杀|恐怖袭击/,
  /内幕交易|造假上市|传销/,
]

/** 拾贝猫不叼：无结构热、纯盘面、当天必反转。道德争议/人设翻车不在此列。 */
const FORBIDDEN_TOPIC_PATTERNS = [
  /地震|空难|矿难|遇难|伤亡人数|火灾现场|爆炸事故/,
  /涨停|跌停|北向资金|今日股市|收盘点位|板块轮动/,
  /比分直播|进球集锦|赛后评分/,
  /恋情曝光|复合传闻|出轨|离婚传闻|生子爆料/,
  /网传|疑似|尚未证实|爆料称(?!.*致歉)/,
]

export const CAT_FEED_MIN_WRITE_SCORE = 55

export function isForbiddenTopic(title: string, summary = ''): boolean {
  const text = `${title} ${summary}`
  return FORBIDDEN_TOPIC_PATTERNS.some((pattern) => pattern.test(text))
    || SENSITIVE_PATTERNS.some((pattern) => pattern.test(text))
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function asTrimmedString(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function asNullableString(value: unknown): string | null {
  const result = asTrimmedString(value)
  return result || null
}

function asNumber(value: unknown, fallback = 0): number {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value)
    if (Number.isFinite(parsed)) return parsed
  }
  return fallback
}

function asId(value: unknown): number | null {
  const id = asNumber(value, NaN)
  return Number.isInteger(id) && id > 0 ? id : null
}

function cleanSummary(value: unknown, fallback: string): string {
  const summary = asTrimmedString(value).replace(/<[^>]*>/g, '').trim()
  return (summary || fallback).slice(0, 150)
}

function isValidDate(value: string | null): boolean {
  return value !== null && !Number.isNaN(Date.parse(value))
}

function clampScore(value: number): number {
  return Math.min(100, Math.max(0, Math.round(value)))
}

export function getSourceLogo(source: string): string {
  return SOURCE_LOGOS[source] || '📰'
}

/**
 * 规则向古典适配分：命中人物/制度/道德等模式加分。
 * 无命中时给中性基线 42，避免「纯热度题」完全沉底。
 */
export function scoreClassicFit(title: string, summary = ''): {
  classicScore: number
  classicTags: ClassicAngleTag[]
} {
  const text = `${title} ${summary}`
  const tags: ClassicAngleTag[] = []
  let raw = 28

  for (const rule of CLASSIC_RULES) {
    const hit = rule.patterns.some((pattern) => pattern.test(text))
    if (hit) {
      raw += rule.weight
      if (!tags.includes(rule.tag)) tags.push(rule.tag)
    }
  }

  // 冲突/戏剧性轻微加分，利于「有趣有观点」重写
  if (/冲突|对决|翻车|争议|撕裂|对立|反击/.test(text)) {
    raw += 6
  }

  if (tags.length === 0) tags.push('一般可写')

  return {
    classicScore: clampScore(raw),
    classicTags: tags.slice(0, 3),
  }
}

/**
 * 可写分：0.55 热度 + 0.45 古典 − 时效惩罚 − 敏感惩罚
 */
export function computeWriteScore(
  hotScore: number,
  classicScore: number,
  publishedAt: string | null,
  createdAt: string | null,
  title: string,
  summary = '',
  now = Date.now(),
): number {
  let score = hotScore * 0.55 + classicScore * 0.45

  const timeValue = publishedAt || createdAt
  if (isValidDate(timeValue)) {
    const ageMs = Math.max(0, now - Date.parse(timeValue as string))
    const ageHours = ageMs / (60 * 60 * 1000)
    if (ageHours > 72) score -= 18
    else if (ageHours > 48) score -= 12
    else if (ageHours > 24) score -= 8
    else if (ageHours > 12) score -= 3
  } else {
    score -= 4
  }

  const text = `${title} ${summary}`
  if (SENSITIVE_PATTERNS.some((pattern) => pattern.test(text))) {
    score -= 25
  }
  if (isForbiddenTopic(title, summary)) {
    score -= 30
  }

  return clampScore(score)
}

export function getWritingRecommendation(score: number): WritingRecommendation {
  if (score >= 80) {
    return {
      level: 'priority',
      label: '优先可写',
      description: '可写分较高，适合今日用古典滤镜重写。',
    }
  }

  if (score >= 60) {
    return {
      level: 'consider',
      label: '可以评估',
      description: '有一定可写性，建议看角度是否顺手。',
    }
  }

  return {
    level: 'watch',
    label: '持续观察',
    description: '可写分有限，先观察或换题。',
  }
}

export function formatRelativeTime(value: string | null, now = Date.now()): string {
  if (!isValidDate(value)) return '时间未知'

  const diff = Math.max(0, now - Date.parse(value as string))
  const minutes = Math.floor(diff / (60 * 1000))
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes}分钟前`

  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}小时前`

  return `${Math.floor(hours / 24)}天前`
}

export function mapNewsItem(value: unknown, now = Date.now()): HotNewsItem | null {
  if (!isRecord(value)) return null

  const id = asId(value.id)
  const title = asTrimmedString(value.title)
  const url = asTrimmedString(value.url)
  if (!title || !url) return null

  const source = asTrimmedString(value.source) || 'unknown'
  const sourceName = getSourceName(source, asTrimmedString(value.source_name))
  const hotScore = clampScore(asNumber(value.hot_score, asNumber(value.heat_score, asNumber(value.heat))))
  const publishedAt = asNullableString(value.published_at)
  const createdAt = asNullableString(value.created_at)
  const summary = cleanSummary(value.summary, title)
  const { classicScore, classicTags } = scoreClassicFit(title, summary)
  const writeScore = computeWriteScore(hotScore, classicScore, publishedAt, createdAt, title, summary, now)

  return {
    id,
    title,
    summary,
    url,
    source,
    sourceName,
    sourceLogo: getSourceLogo(source),
    hotScore,
    classicScore,
    writeScore,
    classicTags,
    publishedAt,
    createdAt,
    origin: asTrimmedString(value.origin) || undefined,
    stableKey: asTrimmedString(value.stable_key) || undefined,
    heatScore: clampScore(asNumber(value.heat_score, hotScore)),
    heatRaw: value.heat_raw == null ? null : asNumber(value.heat_raw),
    canCreateArticle: id !== null,
  }
}

/** 将 Canonical Hotspot DTO 映射为页面 HotNewsItem。 */
export function mapCanonicalHotspot(value: unknown, now = Date.now()): HotNewsItem | null {
  if (!isRecord(value)) return null

  const title = asTrimmedString(value.title)
  if (!title) return null

  const id = asId(value.id)
  const stableKey = asTrimmedString(value.stable_key) || undefined
  // live 无库 id 仍展示；成稿需 canCreateArticle=true（有正整数 id）
  const url =
    asTrimmedString(value.url)
    || (id !== null ? `https://local.hotspot/${id}` : (stableKey ? `https://local.hotspot/live/${stableKey}` : 'https://local.hotspot/live'))
  const source = asTrimmedString(value.source) || 'unknown'
  const sourceName = getSourceName(source, asTrimmedString(value.source_name))
  const heatScore = clampScore(
    asNumber(value.heat_score, asNumber(value.hot_score, asNumber(value.heat))),
  )
  const publishedAt = asNullableString(value.published_at)
  const createdAt = asNullableString(value.created_at)
  const summary = cleanSummary(value.summary, title)
  const { classicScore, classicTags } = scoreClassicFit(title, summary)
  const writeScore = computeWriteScore(heatScore, classicScore, publishedAt, createdAt, title, summary, now)
  const origin = asTrimmedString(value.origin) || (id !== null ? 'hotspot_table' : 'live')

  return {
    id,
    title,
    summary,
    url,
    source,
    sourceName,
    sourceLogo: getSourceLogo(source),
    hotScore: heatScore,
    classicScore,
    writeScore,
    classicTags,
    publishedAt,
    createdAt,
    origin,
    stableKey,
    heatScore,
    heatRaw: value.heat_raw == null ? null : asNumber(value.heat_raw),
    canCreateArticle: id !== null,
  }
}

function getNewsTime(item: HotNewsItem): number {
  const value = item.publishedAt || item.createdAt
  return isValidDate(value) ? Date.parse(value as string) : 0
}

function matchesQuery(item: HotNewsItem, query: string): boolean {
  if (!query) return true
  const normalizedQuery = query.toLocaleLowerCase()
  return item.title.toLocaleLowerCase().includes(normalizedQuery)
    || item.summary.toLocaleLowerCase().includes(normalizedQuery)
}

export function filterAndSortHotspots(
  items: HotNewsItem[],
  filters: HotspotFilters,
  now = Date.now(),
): HotNewsItem[] {
  const query = filters.query.trim().toLocaleLowerCase()
  const filtered = items.filter((item) => {
    if (!matchesQuery(item, query)) return false
    if (filters.source !== 'all' && item.source !== filters.source) return false
    // min/max 默认对可写分生效，更贴合「今日可写」
    const scoreForFilter = filters.sortBy === 'hot' ? item.hotScore : item.writeScore
    if (scoreForFilter < filters.minScore || scoreForFilter > filters.maxScore) return false

    if (filters.timeRange !== 'all') {
      const newsTime = getNewsTime(item)
      if (!newsTime || now - newsTime > TIME_RANGE_MS[filters.timeRange] || now - newsTime < 0) return false
    }

    if (filters.feedScope !== 'beach') {
      if (item.canCreateArticle === false) return false
      if (isForbiddenTopic(item.title, item.summary)) return false
      if (item.writeScore < CAT_FEED_MIN_WRITE_SCORE) return false
    }

    return true
  })

  return [...filtered].sort((a, b) => {
    if (filters.sortBy === 'time') return getNewsTime(b) - getNewsTime(a)
    if (filters.sortBy === 'hot') return b.hotScore - a.hotScore
    if (filters.sortBy === 'relevance' && query) {
      const aTitleMatch = a.title.toLocaleLowerCase().includes(query) ? 2 : 0
      const bTitleMatch = b.title.toLocaleLowerCase().includes(query) ? 2 : 0
      return (bTitleMatch + b.writeScore / 100) - (aTitleMatch + a.writeScore / 100)
    }
    // 默认 / writable：可写分
    return b.writeScore - a.writeScore
  })
}
