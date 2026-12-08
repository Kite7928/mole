export type HotspotTimeRange = 'all' | '1h' | '6h' | '24h' | '7d'
export type HotspotSortBy = 'writable' | 'hot' | 'time' | 'relevance'
export type WritingRecommendationLevel = 'priority' | 'consider' | 'watch'
export type ClassicAngleTag = '人物对照' | '朝代隐喻' | '典故直用' | '制度兴衰' | '道德困境' | '一般可写'

export interface HotNewsItem {
  /** 落库 id；live 兜底可能为 null，仅可浏览不可一键成稿 */
  id: number | null
  title: string
  summary: string
  url: string
  source: string
  sourceName: string
  sourceLogo: string
  hotScore: number
  /** 古典角度适配分 0-100 */
  classicScore: number
  /** 可写分 = 热度×0.55 + 古典×0.45 − 衰减/风险 */
  writeScore: number
  classicTags: ClassicAngleTag[]
  publishedAt: string | null
  createdAt: string | null
  /** Canonical 来源：hotspot_table | news_item | live */
  origin?: string
  stableKey?: string
  heatScore?: number
  heatRaw?: number | null
  /** 是否可走 /api/hotspots/{id}/create-article */
  canCreateArticle?: boolean
}

export type HotspotFeedScope = 'cat' | 'beach'

export interface HotspotFilters {
  query: string
  source: string
  minScore: number
  maxScore: number
  timeRange: HotspotTimeRange
  sortBy: HotspotSortBy
  /** cat：拾贝猫日更默认可写池；beach：全源宽榜 */
  feedScope?: HotspotFeedScope
}

export interface WritingRecommendation {
  level: WritingRecommendationLevel
  label: string
  description: string
}