'use client'

import { apiFetch, API_URL } from '@/lib/api'

import { useState, useEffect } from 'react'
import {
  Flame,
  RefreshCw,
  Search,
  Sparkles,
  Loader2,
  Grid3x3,
  List,
  ExternalLink,
  Wand2,
  X,
  Layers,
  Newspaper,
  Check,
  ArrowRight,
  PenTool,
  FileText,
  SlidersHorizontal,
  TrendingUp,
  ArrowUpDown,
  Zap,
  Target,
  Bookmark,
  BookmarkCheck
} from 'lucide-react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import type { HotNewsItem, HotspotFilters, HotspotSortBy, HotspotTimeRange } from './hotspot-types'
import { filterAndSortHotspots, formatRelativeTime, getWritingRecommendation, mapCanonicalHotspot, mapNewsItem } from './hotspot-utils'
import {
  buildClassicAngleOptions,
  createHotspotOutlineHandoff,
  HOTSPOT_OUTLINE_HANDOFF_KEY,
  type ClassicAngleOption,
} from '../articles/create/article-create-utils'
import {
  loadLaterWriteList,
  saveLaterWriteList,
  toggleLaterWriteItem,
  isInLaterWriteList,
  type LaterWriteItem,
} from './later-write'
import {
  CAT_MOODS,
  buildYiZhaoPreview,
  displayClassicTag,
  recommendCatMood,
  type CatMood,
} from '@/lib/shibeimao'

interface PlatformOption {
  id: string
  name: string
}

interface GeneratedOutline {
  angle: string
  title: string
  points: string[]
}

interface CreatedArticle {
  id: number
  title?: string
  word_count?: number
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function getErrorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function getResponseMessage(value: unknown, fallback: string): string {
  if (!isRecord(value)) return fallback
  const message = value.detail ?? value.message
  return typeof message === 'string' && message.trim() ? message : fallback
}

async function readJsonSafe(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text.trim()) return null
  try {
    return JSON.parse(text) as unknown
  } catch {
    return { message: text.slice(0, 200) }
  }
}

type AiProviderOption = {
  provider: string
  name: string
  model: string
  configured: boolean
  is_default: boolean
}

function isGeneratedOutline(value: unknown): value is GeneratedOutline {
  if (!isRecord(value) || typeof value.angle !== 'string' || typeof value.title !== 'string') return false
  return Array.isArray(value.points) && value.points.every((point) => typeof point === 'string')
}

function mapCreatedArticle(value: unknown): CreatedArticle | null {
  if (!isRecord(value) || typeof value.id !== 'number' || !Number.isFinite(value.id)) return null
  return {
    id: value.id,
    title: typeof value.title === 'string' ? value.title : undefined,
    word_count: typeof value.word_count === 'number' ? value.word_count : undefined,
  }
}

export default function HotspotsPage() {
  const router = useRouter()
  const [selectedPlatform, setSelectedPlatform] = useState('all')
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('grid')
  const [platforms, setPlatforms] = useState<PlatformOption[]>([{ id: 'all', name: '全部' }])
  const [platformsLoading, setPlatformsLoading] = useState(true)
  const [hotNews, setHotNews] = useState<HotNewsItem[]>([])
  const [newsLoading, setNewsLoading] = useState(true)
  const [refreshStatus, setRefreshStatus] = useState<{
    type: 'success' | 'warning' | 'error'
    message: string
  } | null>(null)

  // 草稿生成相关状态
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [creatingNews, setCreatingNews] = useState<HotNewsItem | null>(null)
  const [createStep, setCreateStep] = useState<'options' | 'creating' | 'success'>('options')
  const [createProgress, setCreateProgress] = useState(0)
  const [createStyle, setCreateStyle] = useState('classic')
  const [createClassicAngleId, setCreateClassicAngleId] = useState<string>('person')
  const [classicAngleOptions, setClassicAngleOptions] = useState<ClassicAngleOption[]>([])
  const [createCatMood, setCreateCatMood] = useState<CatMood>(CAT_MOODS[0])
  const [createAudience, setCreateAudience] = useState<'general' | 'creator' | 'professional'>('creator')
  const [createGoal, setCreateGoal] = useState<'insight' | 'growth' | 'conversion'>('insight')
  const [createEvidenceLevel, setCreateEvidenceLevel] = useState(4)
  const [createStyleCard, setCreateStyleCard] = useState(true)
  const [aiProviders, setAiProviders] = useState<AiProviderOption[]>([])
  const [createAiProvider, setCreateAiProvider] = useState('')
  const [createAiModel, setCreateAiModel] = useState('')
  const [createAiModelOptions, setCreateAiModelOptions] = useState<Array<{ id: string; name: string }>>([])
  const [createAiModelsLoading, setCreateAiModelsLoading] = useState(false)
  const [createdArticle, setCreatedArticle] = useState<CreatedArticle | null>(null)
  const [newsError, setNewsError] = useState<string | null>(null)
  const [outlineError, setOutlineError] = useState<string | null>(null)
  const [createError, setCreateError] = useState<string | null>(null)
  const [showCreateAdvanced, setShowCreateAdvanced] = useState(false)
  const [laterWriteItems, setLaterWriteItems] = useState<LaterWriteItem[]>([])
  const [listMode, setListMode] = useState<'feed' | 'later'>('feed')

  // AI大纲相关状态
  const [showOutlineModal, setShowOutlineModal] = useState(false)
  const [isGeneratingOutline, setIsGeneratingOutline] = useState(false)
  const [generatedOutlines, setGeneratedOutlines] = useState<GeneratedOutline[]>([])
  const [selectedOutlineIndex, setSelectedOutlineIndex] = useState<number | null>(null)
  const [selectedNewsForOutline, setSelectedNewsForOutline] = useState<HotNewsItem | null>(null)

  // 高级筛选状态
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false)
  const [minHeatScore, setMinHeatScore] = useState(0)
  const [maxHeatScore, setMaxHeatScore] = useState(100)
  const [timeRange, setTimeRange] = useState<HotspotTimeRange>('24h')
  const [sortBy, setSortBy] = useState<HotspotSortBy>('writable')
  const [feedScope, setFeedScope] = useState<'cat' | 'beach'>('cat')

  useEffect(() => {
    fetchNews()
  }, [selectedPlatform])

  useEffect(() => {
    fetchPlatforms()
    void loadAiProviders()
  }, [])

  useEffect(() => {
    if (createAiProvider) {
      void loadCreateProviderModels(createAiProvider, createAiModel)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [createAiProvider])

  useEffect(() => {
    setLaterWriteItems(loadLaterWriteList())
  }, [])

  const loadAiProviders = async () => {
    try {
      const [configResponse, providersResponse] = await Promise.all([
        fetchWithTimeout(`${API_URL}/api/config/`, {}, 10000),
        fetchWithTimeout(`${API_URL}/api/config/providers`, {}, 10000),
      ])
      const configData = configResponse.ok ? await readJsonSafe(configResponse) : null
      const providersData = providersResponse.ok ? await readJsonSafe(providersResponse) : null
      const providers = isRecord(providersData) && Array.isArray(providersData.providers)
        ? providersData.providers.flatMap((item): AiProviderOption[] => {
            if (!isRecord(item) || typeof item.provider !== 'string' || typeof item.name !== 'string') return []
            if (item.configured !== true) return []
            return [{
              provider: item.provider,
              name: item.name,
              model: typeof item.model === 'string' ? item.model : '',
              configured: true,
              is_default: item.is_default === true,
            }]
          })
        : []
      setAiProviders(providers)
      const config = isRecord(configData) && isRecord(configData.config) ? configData.config : null
      const preferredProvider = typeof config?.ai_provider === 'string' ? config.ai_provider : ''
      const preferredModel = typeof config?.model === 'string' ? config.model : ''
      const fallback = providers.find((item) => item.is_default) || providers[0]
      setCreateAiProvider(preferredProvider || fallback?.provider || '')
      setCreateAiModel(preferredModel || fallback?.model || '')
    } catch {
      setAiProviders([])
    }
  }

  const loadCreateProviderModels = async (providerId: string, preferredModel = '') => {
    if (!providerId) {
      setCreateAiModelOptions([])
      return
    }
    setCreateAiModelsLoading(true)
    try {
      const response = await fetchWithTimeout(`${API_URL}/api/config/providers/${encodeURIComponent(providerId)}/models`, {}, 15000)
      const data = await readJsonSafe(response)
      const payload = isRecord(data) ? data : {}
      if (!response.ok) {
        setCreateAiModelOptions([])
        return
      }
      const raw = Array.isArray(payload.models) ? payload.models : []
      const options = raw.flatMap((item) => {
        if (!isRecord(item) || typeof item.id !== 'string' || !item.id.trim()) return []
        const id = item.id.trim()
        return [{ id, name: typeof item.name === 'string' && item.name.trim() ? item.name : id }]
      })
      setCreateAiModelOptions(options)
      setCreateAiModel((current) => {
        if (current && options.some((item) => item.id === current)) return current
        if (preferredModel && options.some((item) => item.id === preferredModel)) return preferredModel
        return options[0]?.id || current
      })
    } catch {
      setCreateAiModelOptions([])
    } finally {
      setCreateAiModelsLoading(false)
    }
  }

  const fetchWithTimeout = async (url: string, options: RequestInit = {}, timeout = 10000) => {
    const controller = new AbortController()
    const timeoutId = setTimeout(() => controller.abort(), timeout)
    try {
      const response = await apiFetch(url, { ...options, signal: controller.signal })
      clearTimeout(timeoutId)
      return response
    } catch (error) {
      clearTimeout(timeoutId)
      // AbortError 可能来自超时或组件卸载，转为用户可读的提示
      if (error instanceof DOMException && error.name === 'AbortError') {
        throw new Error('请求超时，请稍后重试')
      }
      throw error
    }
  }

  const fetchPlatforms = async () => {
    try {
      setPlatformsLoading(true)
      const response = await fetchWithTimeout(`${API_URL}/api/hotspots/sources`, {}, 15000)
      const data: unknown = await response.json()
      if (isRecord(data) && Array.isArray(data.sources)) {
        const options = data.sources
          .filter(isRecord)
          .map((source): PlatformOption | null => {
            const id = typeof source.value === 'string' ? source.value : ''
            const name = typeof source.name === 'string' ? source.name : ''
            return id && name ? { id, name } : null
          })
          .filter((source): source is PlatformOption => source !== null)
        setPlatforms([{ id: 'all', name: '全部' }, ...options])
      }
    } catch {
      setPlatforms([{ id: 'all', name: '全部' }])
    } finally {
      setPlatformsLoading(false)
    }
  }

  const fetchNews = async () => {
    try {
      setNewsLoading(true)
      setNewsError(null)
      const params = new URLSearchParams({ limit: '50' })
      // 服务端按源过滤，避免只拉 50 条再本地滤导致漏数据
      if (selectedPlatform && selectedPlatform !== 'all') {
        params.set('source', selectedPlatform)
      }

      const response = await fetchWithTimeout(`${API_URL}/api/hotspots?${params.toString()}`, {}, 20000)
      if (!response.ok) throw new Error('热点加载失败，请稍后重试')
      const data: unknown = await response.json()
      const newsItems = Array.isArray(data)
        ? data
        : isRecord(data) && Array.isArray(data.items)
          ? data.items
          : []
      setHotNews(
        newsItems
          .map((item) => mapCanonicalHotspot(item) ?? mapNewsItem(item))
          .filter((item): item is HotNewsItem => item !== null),
      )
    } catch (error) {
      setHotNews([])
      setNewsError(getErrorMessage(error, '热点加载失败，请稍后重试'))
    } finally {
      setNewsLoading(false)
    }
  }

  const handleRefresh = async () => {
    setIsRefreshing(true)
    setRefreshStatus(null)
    try {
      const response = await fetchWithTimeout(`${API_URL}/api/hotspots/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      }, 60000)

      const data: unknown = await response.json().catch(() => ({}))
      if (!response.ok || (isRecord(data) && data.success === false)) {
        throw new Error(getResponseMessage(data, '刷新失败，请稍后重试'))
      }

      if (isRecord(data) && (data.status === 'queued' || data.job_id)) {
        setRefreshStatus({
          type: 'success',
          message: getResponseMessage(data, '热点刷新任务已入队，稍后自动更新列表'),
        })
      } else if (isRecord(data) && data.fallback === 'cache') {
        setRefreshStatus({
          type: 'warning',
          message: getResponseMessage(data, '本次抓取未命中新数据，已保留历史缓存')
        })
      } else {
        setRefreshStatus({
          type: 'success',
          message: getResponseMessage(data, '热点刷新成功')
        })
      }

      await fetchNews()
    } catch (error) {
      setRefreshStatus({
        type: 'error',
        message: getErrorMessage(error, '刷新失败，请检查网络后重试')
      })
    } finally {
      setIsRefreshing(false)
    }
  }

  const handleGenerateOutline = async (news: HotNewsItem) => {
    setSelectedNewsForOutline(news)
    setShowOutlineModal(true)
    setIsGeneratingOutline(true)
    setOutlineError(null)
    setGeneratedOutlines([])
    setSelectedOutlineIndex(null)
    try {
      const response = await fetchWithTimeout(`${API_URL}/api/articles/generate-outlines`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic: news.title, source_url: news.url || undefined })
      }, 90000)
      const data: unknown = await response.json().catch(() => null)
      const outlines = isRecord(data) && Array.isArray(data.outlines)
        ? data.outlines.filter(isGeneratedOutline)
        : []
      if (!response.ok || !isRecord(data) || data.success !== true || outlines.length === 0) {
        const backendError =
          isRecord(data) && typeof data.error === 'string' && data.error.trim()
            ? data.error.trim()
            : ''
        throw new Error(backendError || getResponseMessage(data, '大纲生成失败，请重试'))
      }
      setGeneratedOutlines(outlines)
      setSelectedOutlineIndex(0)
    } catch (error) {
      setOutlineError(getErrorMessage(error, '大纲生成失败，请重试'))
    } finally {
      setIsGeneratingOutline(false)
    }
  }

  const handleOutlineHandoff = () => {
    if (selectedOutlineIndex === null || !selectedNewsForOutline) return
    const outline = generatedOutlines[selectedOutlineIndex]
    if (!outline) return
    try {
      window.sessionStorage.setItem(
        HOTSPOT_OUTLINE_HANDOFF_KEY,
        JSON.stringify(createHotspotOutlineHandoff({
          hotspotTitle: selectedNewsForOutline.title,
          sourceName: selectedNewsForOutline.sourceName || selectedNewsForOutline.source,
          sourceUrl: selectedNewsForOutline.url,
          outlineTitle: outline.title,
          angle: outline.angle,
          points: outline.points,
        })),
      )
    } catch {
      // sessionStorage 不可用时仍跳转，写作台按普通新建处理
    }
    setShowOutlineModal(false)
    router.push('/articles/create?from=hotspot-outline')
  }

  // 打开草稿生成弹窗
  const openCreateModal = (news: HotNewsItem) => {
    if (news.id == null || news.canCreateArticle === false) {
      setNewsError('该热点尚未落库，请先刷新等待入库后再一键全稿')
      return
    }
    setCreatingNews(news)
    setCreateStep('options')
    setCreateProgress(0)
    setCreatedArticle(null)
    setCreateError(null)
    setShowCreateAdvanced(false)
    const angles = buildClassicAngleOptions(
      news.title,
      news.classicTags,
      news.summary || '',
    )
    setClassicAngleOptions(angles)
    setCreateClassicAngleId(angles[0]?.id || 'person')
    setCreateCatMood(recommendCatMood(news.title, news.summary || ''))
    setCreateStyle('classic')
    setShowCreateModal(true)
  }

  const handleToggleLaterWrite = (news: HotNewsItem) => {
    if (news.id == null) {
      setNewsError('未落库热点暂不支持「稍后写」，请刷新入库后再收藏')
      return
    }
    setLaterWriteItems((prev) => {
      const next = toggleLaterWriteItem(prev, {
        id: news.id as number,
        title: news.title,
        source: news.source,
        sourceName: news.sourceName,
        url: news.url,
        writeScore: news.writeScore,
        classicTags: news.classicTags,
      })
      saveLaterWriteList(next)
      return next
    })
  }

  const laterAsHotNews = (item: LaterWriteItem): HotNewsItem => ({
    id: item.id,
    title: item.title,
    summary: item.title,
    url: item.url || 'https://local.later-write',
    source: item.source,
    sourceName: item.sourceName,
    sourceLogo: '📌',
    hotScore: item.writeScore,
    classicScore: item.writeScore,
    writeScore: item.writeScore,
    classicTags: (item.classicTags as HotNewsItem['classicTags']) || ['一般可写'],
    publishedAt: item.savedAt,
    createdAt: item.savedAt,
    canCreateArticle: true,
  })


  // 执行草稿生成
  const executeQuickCreate = async () => {
    if (!creatingNews || creatingNews.id == null) return

    setCreateStep('creating')
    setCreateProgress(10)
    setCreateError(null)

    try {
      setCreateProgress(15)
      const createResponse = await apiFetch(
        `${API_URL}/api/hotspots/${creatingNews.id}/create-article`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            style: createStyle,
            audience: createAudience,
            goal: createGoal,
            evidence_level: createEvidenceLevel,
            style_card: createStyleCard,
            classic_angle: (classicAngleOptions.find((item) => item.id === createClassicAngleId)
              || classicAngleOptions[0])?.description,
            cat_mood: createCatMood.id,
            ai_provider: createAiProvider || undefined,
            model: createAiModel.trim() || undefined,
          }),
        }
      )

      setCreateProgress(30)
      const data: unknown = await readJsonSafe(createResponse)
      const article = isRecord(data) && data.success === true ? mapCreatedArticle(data.article) : null
      if (!createResponse.ok || article === null) {
        throw new Error(getResponseMessage(data, `全稿生成失败（HTTP ${createResponse.status}）`))
      }

      setCreatedArticle(article)
      setCreateProgress(100)
      setTimeout(() => setCreateStep('success'), 500)
    } catch (error) {
      setCreateError(getErrorMessage(error, '全稿生成失败，请重试'))
      setCreateStep('options')
    }
  }

  // 跳转到编辑页面
  const goToEdit = () => {
    if (createdArticle?.id) {
      router.push(`/articles/create?article_id=${createdArticle.id}`)
    }
    setShowCreateModal(false)
  }

  // 筛选必须用平台 id（如 weibo），不能用中文 name，否则与 Canonical source 对不上
  const activeSource = selectedPlatform === 'all' ? 'all' : selectedPlatform
  const filterState: HotspotFilters = {
    query: searchQuery,
    source: activeSource,
    minScore: minHeatScore,
    maxScore: maxHeatScore,
    timeRange,
    sortBy,
    feedScope,
  }
  const filteredNews = filterAndSortHotspots(hotNews, filterState)
  const displayNews: HotNewsItem[] = listMode === 'later'
    ? laterWriteItems.map(laterAsHotNews)
    : filteredNews

  // 公众号创作者专属写作风格
  const createStyles = [
    { id: 'classic', name: '古典滤镜', icon: '📜', desc: '典故切入·有趣有观点', highlight: true },
    { id: 'hot', name: '吸睛表达', icon: '🔥', desc: '突出开头与节奏', highlight: false },
    { id: 'story', name: '故事叙述', icon: '📖', desc: '增强叙事连贯' },
    { id: 'professional', name: '专业深度', icon: '📊', desc: '加强结构与论证' },
    { id: 'casual', name: '轻松解读', icon: '💬', desc: '降低阅读门槛' },
  ]

  return (
    <div className="min-h-screen bg-slate-50">
      {/* 头部 */}
      <div className="bg-white border-b border-slate-200 sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-orange-500 to-red-500 flex items-center justify-center">
                <Flame className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-semibold text-slate-900">今日可写</h1>
                <p className="text-sm text-slate-500">拾贝猫日更池 · 24 小时内 · 猫不叼的不进榜</p>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <span className="hidden sm:inline-flex px-3 py-1.5 rounded-lg bg-slate-100 text-xs text-slate-600">
                已接入 {Math.max(platforms.length - 1, 0)} 个来源
              </span>
              <Link
                href="/settings/rss-sources"
                className="flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-100 text-slate-700 text-sm font-medium hover:bg-slate-200 transition-colors"
              >
                <Layers className="w-4 h-4" />
                自定义源
              </Link>
              <div className="flex items-center rounded-xl border border-slate-200 bg-white p-1">
                <button
                  type="button"
                  onClick={() => setListMode('feed')}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium ${
                    listMode === 'feed' ? 'bg-night text-white' : 'text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  今日可写
                </button>
                <button
                  type="button"
                  onClick={() => setListMode('later')}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-1 ${
                    listMode === 'later' ? 'bg-night text-white' : 'text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  <Bookmark className="w-3.5 h-3.5" />
                  稍后写
                  {laterWriteItems.length > 0 && (
                    <span className={`px-1.5 rounded-full text-[10px] ${
                      listMode === 'later' ? 'bg-white/20' : 'bg-slate-100 text-slate-600'
                    }`}>{laterWriteItems.length}</span>
                  )}
                </button>
              </div>
              <button
                onClick={handleRefresh}
                disabled={isRefreshing || listMode === 'later'}
                className="flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-orange-500 to-red-500 text-white text-sm font-medium hover:opacity-90 transition-opacity disabled:opacity-50"
              >
                {isRefreshing ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
                {isRefreshing ? '刷新中' : '刷新热点'}
              </button>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-6 space-y-6">
        {refreshStatus && (
          <div className={`rounded-xl border px-4 py-3 text-sm ${
            refreshStatus.type === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
              : refreshStatus.type === 'warning'
              ? 'border-amber-200 bg-amber-50 text-amber-700'
              : 'border-red-200 bg-red-50 text-red-700'
          }`}>
            {refreshStatus.message}
          </div>
        )}

        {/* 搜索和基础筛选 */}
        <div className="flex flex-col gap-4">
          <div className="flex flex-col md:flex-row gap-4">
            <div className="relative flex-1 max-w-md">
              <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
              <input
                type="text"
                placeholder="搜索热点话题、关键词..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-white border border-slate-200 text-sm focus:outline-none focus:border-night/40 focus:ring-2 focus:ring-starlight/25"
              />
            </div>

            <div className="flex items-center gap-3">
              <div className="flex items-center rounded-xl border border-slate-200 bg-white p-1">
                <button
                  type="button"
                  onClick={() => setFeedScope('cat')}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium ${
                    feedScope === 'cat' ? 'bg-night text-white' : 'text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  猫只看这些
                </button>
                <button
                  type="button"
                  onClick={() => setFeedScope('beach')}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium ${
                    feedScope === 'beach' ? 'bg-night text-white' : 'text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  全海滩
                </button>
              </div>
              <div className="flex bg-white border border-slate-200 rounded-xl p-1 gap-1 overflow-x-auto max-w-full">
                {platformsLoading ? (
                  <div className="px-3 py-1.5 text-sm text-slate-400">加载中...</div>
                ) : (
                  platforms.map((platform) => (
                    <button
                      key={platform.id}
                      onClick={() => setSelectedPlatform(platform.id)}
                      className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${
                        selectedPlatform === platform.id
                          ? 'bg-night text-white'
                          : 'text-slate-600 hover:bg-slate-100'
                      }`}
                    >
                      {platform.name}
                    </button>
                  ))
                )}
              </div>

              <div className="flex items-center gap-1 rounded-xl bg-white border border-slate-200 p-1 overflow-x-auto">
                {[
                  { id: '24h', name: '24小时' },
                  { id: '6h', name: '6小时' },
                  { id: '1h', name: '1小时' },
                  { id: 'all', name: '全部时间' },
                ].map((time) => (
                  <button
                    key={time.id}
                    onClick={() => setTimeRange(time.id as HotspotTimeRange)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors ${
                      timeRange === time.id
                        ? 'bg-blue-50 text-blue-700'
                        : 'text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    {time.name}
                  </button>
                ))}
              </div>

              <button
                onClick={() => setShowAdvancedFilters(!showAdvancedFilters)}
                className={`flex items-center gap-2 px-4 py-2 rounded-xl border text-sm font-medium transition-colors ${
                  showAdvancedFilters
                    ? 'bg-brand-soft border-night/30 text-night'
                    : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                }`}
              >
                <SlidersHorizontal className="w-4 h-4" />
                高级筛选
                {(minHeatScore > 0 || maxHeatScore < 100 || timeRange !== '24h' || sortBy !== 'writable' || feedScope !== 'cat') && (
                  <span className="w-2 h-2 rounded-full bg-night"></span>
                )}
              </button>

              <div className="flex bg-white border border-slate-200 rounded-xl p-1">
                <button
                  onClick={() => setViewMode('grid')}
                  aria-label="网格视图"
                  className={`p-1.5 rounded-lg ${viewMode === 'grid' ? 'bg-slate-100' : ''}`}
                >
                  <Grid3x3 className="w-4 h-4 text-slate-600" />
                </button>
                <button
                  onClick={() => setViewMode('list')}
                  aria-label="列表视图"
                  className={`p-1.5 rounded-lg ${viewMode === 'list' ? 'bg-slate-100' : ''}`}
                >
                  <List className="w-4 h-4 text-slate-600" />
                </button>
              </div>
            </div>
          </div>

          {/* 高级筛选面板 */}
          {showAdvancedFilters && (
            <div className="bg-white rounded-2xl border border-slate-200 p-6 space-y-6">
              {/* 热度范围 */}
              <div>
                <div className="flex items-center justify-between mb-3">
                  <label className="text-sm font-medium text-slate-700 flex items-center gap-2">
                    <TrendingUp className="w-4 h-4 text-orange-500" />
                    热度范围
                  </label>
                  <span className="text-sm text-slate-500">
                    {minHeatScore} - {maxHeatScore} 分
                  </span>
                </div>
                <div className="flex items-center gap-4">
                  <input
                    type="range"
                    min="0"
                    max="100"
                    value={minHeatScore}
                    onChange={(e) => setMinHeatScore(Math.min(Number(e.target.value), maxHeatScore - 10))}
                    className="flex-1 accent-night"
                  />
                  <input
                    type="range"
                    min="0"
                    max="100"
                    value={maxHeatScore}
                    onChange={(e) => setMaxHeatScore(Math.max(Number(e.target.value), minHeatScore + 10))}
                    className="flex-1 accent-night"
                  />
                </div>
                <div className="flex justify-between mt-1 text-xs text-slate-400">
                  <span>0分</span>
                  <span>50分</span>
                  <span>100分</span>
                </div>
              </div>

              {/* 排序方式 */}
              <div>
                <label className="text-sm font-medium text-slate-700 flex items-center gap-2 mb-3">
                  <ArrowUpDown className="w-4 h-4 text-star-trail" />
                  排序方式
                </label>
                <div className="flex gap-2">
                  {[
                    { id: 'writable', name: '可写分优先', icon: '✍️', desc: '热度×古典适配' },
                    { id: 'hot', name: '热度优先', icon: '🔥', desc: '按热度分数排序' },
                    { id: 'time', name: '最新优先', icon: '⏱️', desc: '按发布时间排序' },
                    { id: 'relevance', name: '相关度优先', icon: '🎯', desc: '按搜索匹配度排序' },
                  ].map((sort) => (
                    <button
                      key={sort.id}
                      onClick={() => setSortBy(sort.id as HotspotSortBy)}
                      className={`flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition-colors ${
                        sortBy === sort.id
                          ? 'bg-brand-soft border border-night/20 text-night'
                          : 'bg-slate-50 border border-slate-200 text-slate-600 hover:bg-slate-100'
                      }`}
                      title={sort.desc}
                    >
                      <span>{sort.icon}</span>
                      {sort.name}
                    </button>
                  ))}
                </div>
              </div>

              {/* 操作按钮 */}
              <div className="flex items-center justify-between pt-4 border-t border-slate-100">
                <button
                  onClick={() => {
                    setMinHeatScore(0)
                    setMaxHeatScore(100)
                    setTimeRange('24h')
                    setSortBy('writable')
                    setFeedScope('cat')
                  }}
                  className="text-sm text-slate-500 hover:text-slate-700 flex items-center gap-1"
                >
                  <X className="w-4 h-4" />
                  重置筛选
                </button>
                <button
                  onClick={() => setShowAdvancedFilters(false)}
                  className="px-6 py-2 rounded-xl bg-night text-white text-sm font-medium hover:bg-night transition-colors"
                >
                  收起
                </button>
              </div>
            </div>
          )}
        </div>

        {/* 统计与快捷标签 */}
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <span className="text-slate-500">
            共 <span className="font-semibold text-slate-900">{displayNews.length}</span> 条
            {listMode === 'later' ? '稍后写' : feedScope === 'cat' ? '可叼' : '海滩'}
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-500">
            高可写 <span className="font-semibold text-orange-500">{filteredNews.filter(n => n.writeScore >= 80).length}</span> 条
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-500">
            平均可写分 <span className="font-semibold text-blue-500">
              {filteredNews.length > 0 ? Math.round(filteredNews.reduce((acc, n) => acc + n.writeScore, 0) / filteredNews.length) : 0}
            </span>
          </span>

          {/* 活跃筛选标签 */}
          <div className="flex items-center gap-2 ml-auto">
            {minHeatScore > 0 && (
              <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-orange-50 text-orange-700 text-xs">
                热度 ≥ {minHeatScore}
                <button onClick={() => setMinHeatScore(0)}><X className="w-3 h-3" /></button>
              </span>
            )}
            {maxHeatScore < 100 && (
              <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-orange-50 text-orange-700 text-xs">
                热度 ≤ {maxHeatScore}
                <button onClick={() => setMaxHeatScore(100)}><X className="w-3 h-3" /></button>
              </span>
            )}
            {timeRange !== '24h' && (
              <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-blue-50 text-blue-700 text-xs">
                {timeRange === '1h' ? '1小时内' : timeRange === '6h' ? '6小时内' : timeRange === 'all' ? '全部时间' : '7天内'}
                <button onClick={() => setTimeRange('24h')}><X className="w-3 h-3" /></button>
              </span>
            )}
            {feedScope === 'beach' && (
              <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-amber-50 text-amber-800 text-xs">
                全海滩（含不宜写）
                <button onClick={() => setFeedScope('cat')}><X className="w-3 h-3" /></button>
              </span>
            )}
          </div>
        </div>

        {/* 内容区 */}
        {newsLoading ? (
          <div className="flex items-center justify-center py-20">
            <Loader2 className="w-8 h-8 animate-spin text-star-trail" />
          </div>
        ) : newsError ? (
          <div className="text-center py-16 bg-white rounded-2xl border border-red-100">
            <p className="text-red-600 font-medium">{newsError}</p>
            <button
              onClick={fetchNews}
              className="mt-4 px-4 py-2 rounded-xl bg-red-50 text-red-700 text-sm font-medium hover:bg-red-100"
            >
              重试加载
            </button>
          </div>
        ) : displayNews.length === 0 ? (
          <div className="text-center py-16 bg-white rounded-2xl border border-slate-200">
            <Newspaper className="w-12 h-12 text-slate-300 mx-auto mb-4" />
            <p className="text-slate-500 font-medium">
              {listMode === 'later' ? '稍后写列表是空的' : feedScope === 'cat' ? '这潮里没有猫看得上的' : '暂无符合条件的热点'}
            </p>
            <p className="text-sm text-slate-400 mt-1">
              {listMode === 'later'
                ? '在今日可写卡片上点「稍后」收藏选题'
                : feedScope === 'cat'
                  ? '可切「全海滩」看被滤掉的题，或刷新后再捡'
                  : '尝试调整筛选条件或刷新获取最新热点'}
            </p>
          </div>
        ) : (
          <div className={`grid gap-4 ${viewMode === 'grid' ? 'grid-cols-1 md:grid-cols-2 lg:grid-cols-3' : 'grid-cols-1'}`}>
            {displayNews.map((news, index) => {
              const isHot = news.writeScore >= 80
              const isSuperHot = news.writeScore >= 90
              const heatLevel = news.writeScore >= 90 ? 'super' : news.writeScore >= 70 ? 'high' : news.writeScore >= 40 ? 'medium' : 'low'

              const recommendation = getWritingRecommendation(news.writeScore)

              // 列表视图渲染
              if (viewMode === 'list') {
                return (
                  <div
                    key={news.id}
                    className="group relative bg-white rounded-2xl border border-slate-200 hover:border-night/30 hover:shadow-lg transition-all duration-300 overflow-hidden"
                  >
                    <div className="flex items-stretch">
                      {/* 热度指示条 - 左侧 */}
                      <div className={`w-1.5 ${
                        isSuperHot ? 'bg-gradient-to-b from-red-500 via-orange-500 to-yellow-500' :
                        isHot ? 'bg-gradient-to-b from-orange-500 to-red-500' :
                        heatLevel === 'medium' ? 'bg-gradient-to-b from-yellow-400 to-orange-400' :
                        'bg-slate-300'
                      }`} />

                      <div className="flex-1 p-4 flex items-center gap-4">
                        {/* 排名序号 */}
                        <div className="flex-shrink-0 w-10 h-10 rounded-xl bg-slate-50 flex items-center justify-center">
                          <span className={`text-lg font-bold ${
                            index < 3 ? 'text-orange-500' : 'text-slate-400'
                          }`}>{index + 1}</span>
                        </div>

                        {/* 内容区 */}
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2 mb-1">
                            <span className="text-base">{news.sourceLogo}</span>
                            <span className="text-sm text-slate-500">{news.sourceName}</span>
                            <span className="text-slate-300">·</span>
                            <span className="text-xs text-slate-400">
                              {formatRelativeTime(news.publishedAt || news.createdAt)}
                            </span>

                          </div>

                          <h3 className="font-medium text-slate-900 truncate group-hover:text-night transition-colors">
                            {news.title}
                          </h3>
                        </div>

                        {/* 可写分 */}
                        <div className="hidden md:flex flex-col items-end gap-1 min-w-[5.5rem]">
                          <div className="flex items-center gap-1">
                            <span className={`text-lg font-bold ${
                              heatLevel === 'super' ? 'text-red-600' :
                              heatLevel === 'high' ? 'text-orange-600' :
                              heatLevel === 'medium' ? 'text-yellow-600' :
                              'text-slate-500'
                            }`}>{news.writeScore}</span>
                          </div>
                          <span className="text-xs text-slate-400">可写 · 热{news.hotScore}</span>
                          <div className="flex flex-wrap justify-end gap-1 max-w-[9rem]">
                            {news.classicTags.slice(0, 2).map((tag) => (
                              <span key={tag} className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 text-[10px]">{displayClassicTag(tag)}</span>
                            ))}
                          </div>
                        </div>

                        {/* 操作按钮 */}
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => openCreateModal(news)}
                            disabled={news.id == null || news.canCreateArticle === false}
                            title={news.id == null ? '未落库，请先刷新入库' : '一键全稿'}
                            className={`hidden sm:flex items-center gap-2 px-4 py-2 rounded-xl text-white text-sm font-medium transition-all disabled:opacity-50 disabled:cursor-not-allowed ${
                              isHot
                                ? 'bg-gradient-to-r from-orange-500 to-red-500 hover:from-orange-600 hover:to-red-600'
                                : 'bg-gradient-to-r from-night to-night-elevated hover:brightness-110'
                            }`}
                          >
                            <Sparkles className="w-4 h-4" />
                            一键全稿
                          </button>
                          <button
                            onClick={() => handleToggleLaterWrite(news)}
                            disabled={news.id == null}
                            className={`p-2 rounded-xl transition-colors disabled:opacity-50 ${
                              news.id != null && isInLaterWriteList(laterWriteItems, news.id)
                                ? 'bg-amber-50 text-amber-700'
                                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                            }`}
                            title={
                              news.id == null
                                ? '未落库，暂不支持稍后写'
                                : isInLaterWriteList(laterWriteItems, news.id)
                                  ? '取消稍后写'
                                  : '稍后写'
                            }
                            aria-label={isInLaterWriteList(laterWriteItems, news.id) ? '取消稍后写' : '稍后写'}
                          >
                            {isInLaterWriteList(laterWriteItems, news.id)
                              ? <BookmarkCheck className="w-4 h-4" />
                              : <Bookmark className="w-4 h-4" />}
                          </button>
                          <button
                            onClick={() => handleGenerateOutline(news)}
                            className="p-2 rounded-xl bg-slate-100 text-slate-600 hover:bg-slate-200 transition-colors"
                            title="生成大纲" aria-label="生成大纲"
                          >
                            <Wand2 className="w-4 h-4" />
                          </button>
                          <a
                            href={news.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label="查看原文"
                            className="p-2 rounded-xl bg-slate-100 text-slate-500 hover:bg-slate-200 transition-colors"
                          >
                            <ExternalLink className="w-4 h-4" />
                          </a>
                        </div>
                      </div>
                    </div>
                  </div>
                )
              }

              // 网格视图渲染
              return (
                <div
                  key={news.id}
                  className="group relative bg-white rounded-2xl border border-slate-200 hover:border-night/30 hover:shadow-xl transition-all duration-300 overflow-hidden"
                >
                  {/* 热度指示条 */}
                  <div className={`h-1.5 ${
                    isSuperHot ? 'bg-gradient-to-r from-red-500 via-orange-500 to-yellow-500' :
                    isHot ? 'bg-gradient-to-r from-orange-500 to-red-500' :
                    heatLevel === 'medium' ? 'bg-gradient-to-r from-yellow-400 to-orange-400' :
                    'bg-gradient-to-r from-slate-300 to-slate-400'
                  }`} />

                  {/* 超高热度徽章 */}
                  {isSuperHot && (
                    <div className="absolute top-3 right-3 z-10">
                      <span className="flex items-center gap-1 px-2 py-1 rounded-full bg-orange-50 text-orange-700 text-xs font-medium">
                        <Zap className="w-3 h-3" />
                        高热
                      </span>
                    </div>
                  )}

                  <div className="p-5">
                    {/* 头部：来源 + 时间 + 热度 */}
                    <div className="flex items-center justify-between mb-3">
                      <div className="flex items-center gap-2">
                        <span className="text-lg">{news.sourceLogo}</span>
                        <span className="text-sm font-medium text-slate-600">{news.sourceName}</span>
                        <span className="text-slate-300">·</span>
                        <span className="text-xs text-slate-400">
                          {formatRelativeTime(news.publishedAt || news.createdAt)}
                        </span>
                      </div>
                    </div>

                    {/* 标题 */}
                    <h3 className="font-semibold text-slate-900 mb-2 line-clamp-2 group-hover:text-night transition-colors text-base leading-relaxed">
                      {news.title}
                    </h3>

                    {/* 摘要 */}
                    <p className="text-sm text-slate-500 mb-3 line-clamp-2 leading-relaxed">{news.summary}</p>

                    {/* 写作判断 */}
                    <div className="flex flex-wrap items-center gap-2 mb-4">
                      <span className={`px-2 py-0.5 rounded-md text-xs font-medium ${
                        recommendation.level === 'priority'
                          ? 'bg-orange-100 text-orange-700'
                          : recommendation.level === 'consider'
                            ? 'bg-blue-100 text-blue-700'
                            : 'bg-slate-100 text-slate-600'
                      }`}>
                        {recommendation.label}
                      </span>
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 text-xs">
                        <Flame className="w-3 h-3" />
                        可写 {news.writeScore}
                      </span>
                    </div>

                    {/* 热度趋势条 */}
                    <div className="mb-4">
                      <div className="flex items-center justify-between text-xs mb-1">
                        <span className="text-slate-400">热度指数</span>
                        <span className={`font-medium ${
                          heatLevel === 'super' ? 'text-red-600' :
                          heatLevel === 'high' ? 'text-orange-600' :
                          heatLevel === 'medium' ? 'text-yellow-600' :
                          'text-slate-500'
                        }`}>
                          {heatLevel === 'super' ? '🔥 极高' : heatLevel === 'high' ? '🔥 高' : heatLevel === 'medium' ? '⚡ 中' : '📊 低'}
                        </span>
                      </div>
                      <div className="h-2 bg-slate-100 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-all duration-1000 ${
                            heatLevel === 'super' ? 'bg-gradient-to-r from-red-500 to-orange-500 w-full' :
                            heatLevel === 'high' ? 'bg-gradient-to-r from-orange-400 to-red-400' :
                            heatLevel === 'medium' ? 'bg-gradient-to-r from-yellow-400 to-orange-300' :
                            'bg-slate-300'
                          }`}
                          style={{ width: `${news.writeScore}%` }}
                        />
                      </div>
                    </div>

                    {/* 操作按钮组 */}
                    <div className="flex gap-2">
                      <button
                        onClick={() => openCreateModal(news)}
                        disabled={news.id == null || news.canCreateArticle === false}
                        title={news.id == null ? '未落库，请先刷新入库' : '一键全稿'}
                        className={`flex-1 flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl text-white text-sm font-medium transition-all disabled:opacity-50 disabled:cursor-not-allowed ${
                          isHot
                            ? 'bg-gradient-to-r from-orange-500 to-red-500 hover:from-orange-600 hover:to-red-600 shadow-lg shadow-orange-200'
                            : 'bg-gradient-to-r from-night to-night-elevated hover:brightness-110 shadow-lg shadow-night/20'
                        }`}
                      >
                        <Sparkles className="w-4 h-4" />
                        一键全稿
                      </button>
                      <button
                        onClick={() => handleToggleLaterWrite(news)}
                        disabled={news.id == null}
                        className={`px-3 py-2.5 rounded-xl text-sm font-medium transition-colors disabled:opacity-50 ${
                          news.id != null && isInLaterWriteList(laterWriteItems, news.id)
                            ? 'bg-amber-50 text-amber-700'
                            : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                        }`}
                        title={
                          news.id == null
                            ? '未落库，暂不支持稍后写'
                            : isInLaterWriteList(laterWriteItems, news.id)
                              ? '取消稍后写'
                              : '稍后写'
                        }
                        aria-label={
                          news.id == null
                            ? '未落库，暂不支持稍后写'
                            : isInLaterWriteList(laterWriteItems, news.id)
                              ? '取消稍后写'
                              : '稍后写'
                        }
                      >
                        {news.id != null && isInLaterWriteList(laterWriteItems, news.id)
                          ? <BookmarkCheck className="w-4 h-4" />
                          : <Bookmark className="w-4 h-4" />}
                      </button>
                      <button
                        onClick={() => handleGenerateOutline(news)}
                        className="px-3 py-2.5 rounded-xl bg-slate-100 text-slate-700 text-sm font-medium hover:bg-slate-200 transition-colors"
                        title="生成大纲" aria-label="生成大纲"
                      >
                        <Wand2 className="w-4 h-4" />
                      </button>
                      <a
                        href={news.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label="查看原文"
                        className="p-2.5 rounded-xl bg-slate-100 text-slate-500 hover:bg-slate-200 hover:text-slate-700 transition-colors"
                      >
                        <ExternalLink className="w-4 h-4" />
                      </a>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* 草稿生成弹窗 */}
      {showCreateModal && creatingNews && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => createStep !== 'creating' && setShowCreateModal(false)} />
          <div className="relative w-full max-w-md bg-white rounded-2xl shadow-2xl overflow-hidden">

            {/* 选项步骤 */}
            {createStep === 'options' && (
              <>
                <div className="px-6 py-5 border-b border-slate-100">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-night to-night-elevated flex items-center justify-center">
                      <Sparkles className="w-5 h-5 text-white" />
                    </div>
                    <div>
                      <h3 className="text-lg font-semibold text-slate-900">拾贝猫一键全稿</h3>
                      <p className="text-sm text-slate-500">今天海滩上这些，猫只叼这一枚。典故是刺，不是盔甲。</p>
                    </div>
                  </div>
                </div>

                <div className="px-6 py-5">
                  {/* 热点标题 */}
                  <div className="mb-5 p-3 rounded-xl bg-slate-50">
                    <p className="text-xs text-slate-500 mb-1">创作主题</p>
                    <p className="font-medium text-slate-900 text-sm line-clamp-2">{creatingNews.title}</p>
                    {creatingNews.classicTags?.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {creatingNews.classicTags.map((tag) => (
                          <span key={tag} className="px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 text-[10px]">{displayClassicTag(tag)}</span>
                        ))}
                      </div>
                    )}
                  </div>

                  {createStyle === 'classic' && (
                    <div className="mb-5">
                      <label className="text-sm font-medium text-slate-700 mb-2 block">今日猫态</label>
                      <p className="mb-2 text-[11px] leading-4 text-slate-500">一篇只用一个声音。蹭腿的留给最假的那条热。</p>
                      <div className="grid grid-cols-2 gap-2">
                        {CAT_MOODS.map((mood) => (
                          <button
                            key={mood.id}
                            type="button"
                            onClick={() => setCreateCatMood(mood)}
                            className={`w-full text-left p-3 rounded-xl border-2 transition-all ${
                              createCatMood.id === mood.id
                                ? 'border-night bg-brand-soft'
                                : 'border-slate-100 hover:border-slate-200'
                            }`}
                          >
                            <div className="text-sm font-medium text-slate-900">{mood.label}</div>
                            <div className="text-xs text-slate-500 mt-0.5">{mood.hint}</div>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {createStyle === 'classic' && classicAngleOptions.length > 0 && (
                    <div className="mb-5">
                      <label className="text-sm font-medium text-slate-700 mb-2 block">写法</label>
                      <div className="space-y-2">
                        {classicAngleOptions.map((angle) => (
                          <button
                            key={angle.id}
                            type="button"
                            onClick={() => setCreateClassicAngleId(angle.id)}
                            className={`w-full text-left p-3 rounded-xl border-2 transition-all ${
                              createClassicAngleId === angle.id
                                ? 'border-night bg-brand-soft'
                                : 'border-slate-100 hover:border-slate-200'
                            }`}
                          >
                            <div className="text-sm font-medium text-slate-900">{angle.label}</div>
                            <div className="text-xs text-slate-500 mt-0.5">{angle.description}</div>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="mb-5 rounded-xl border border-brand-muted bg-brand-soft/80 p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-sm font-medium text-night">这一照</p>
                        <pre className="mt-1 whitespace-pre-wrap text-xs leading-5 text-night font-sans">
                          {buildYiZhaoPreview({
                            mood: createCatMood,
                            angleLabel: classicAngleOptions.find((item) => item.id === createClassicAngleId)?.label || '像谁',
                            newsTitle: creatingNews.title,
                          })}
                        </pre>
                        <p className="mt-1.5 text-[11px] leading-4 text-slate-500">
                          拾贝猫 · 一个猫态 + 一个写法 · 典故点到为止
                          {createAiProvider ? ` · AI：${aiProviders.find((item) => item.provider === createAiProvider)?.name || createAiProvider}${createAiModel ? ` / ${createAiModel}` : ''}` : ''}
                        </p>
                      </div>
                      <button
                        onClick={() => setShowCreateAdvanced((value) => !value)}
                        className="text-xs font-medium text-night hover:text-night"
                      >
                        {showCreateAdvanced ? '收起设置' : '高级设置'}
                      </button>
                    </div>
                  </div>

                  {showCreateAdvanced && (
                    <div className="mb-5 rounded-xl border border-slate-200 p-4">
                      {/* 风格选择 */}
                      <div className="mb-5">
                        <label className="text-sm font-medium text-slate-700 mb-3 block">写作风格</label>
                        <div className="grid grid-cols-2 gap-2">
                          {createStyles.map((style) => (
                            <button
                              key={style.id}
                              onClick={() => setCreateStyle(style.id)}
                              className={`relative p-3 rounded-xl border-2 text-left transition-all ${
                                createStyle === style.id
                                  ? 'border-night bg-brand-soft'
                                  : 'border-slate-100 hover:border-slate-200'
                              }`}
                            >
                              {style.highlight && (
                                <span className="absolute -top-2 -right-2 px-2 py-0.5 rounded-full bg-orange-500 text-white text-xs font-medium">
                                  推荐
                                </span>
                              )}
                              <div className="flex items-center gap-2 mb-1">
                                <span className="text-xl">{style.icon}</span>
                                <span className="text-sm font-medium text-slate-900">{style.name}</span>
                              </div>
                              <div className="text-xs text-slate-400">{style.desc}</div>
                            </button>
                          ))}
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-3 mb-5">
                        <div>
                          <label className="text-sm font-medium text-slate-700 mb-2 block">目标受众</label>
                          <select
                            value={createAudience}
                            onChange={(e) => setCreateAudience(e.target.value as 'general' | 'creator' | 'professional')}
                            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm text-slate-700 bg-white"
                          >
                            <option value="general">大众读者</option>
                            <option value="creator">自媒体创作者</option>
                            <option value="professional">行业从业者</option>
                          </select>
                        </div>
                        <div>
                          <label className="text-sm font-medium text-slate-700 mb-2 block">内容目标</label>
                          <select
                            value={createGoal}
                            onChange={(e) => setCreateGoal(e.target.value as 'insight' | 'growth' | 'conversion')}
                            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm text-slate-700 bg-white"
                          >
                            <option value="insight">洞察输出</option>
                            <option value="growth">互动增长</option>
                            <option value="conversion">行动转化</option>
                          </select>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-3 mb-5">
                        <div>
                          <label className="text-sm font-medium text-slate-700 mb-2 block">AI 提供商</label>
                          <select
                            value={createAiProvider}
                            onChange={(e) => {
                              const next = e.target.value
                              setCreateAiProvider(next)
                              const matched = aiProviders.find((item) => item.provider === next)
                              if (matched?.model) setCreateAiModel(matched.model)
                            }}
                            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm text-slate-700 bg-white"
                          >
                            {aiProviders.length === 0 ? (
                              <option value="">暂无已配置提供商</option>
                            ) : (
                              aiProviders.map((provider) => (
                                <option key={provider.provider} value={provider.provider}>
                                  {provider.name}
                                </option>
                              ))
                            )}
                          </select>
                        </div>
                        <div>
                          <label className="text-sm font-medium text-slate-700 mb-2 block">模型</label>
                          <select
                            value={createAiModelOptions.some((item) => item.id === createAiModel) ? createAiModel : ''}
                            onChange={(e) => setCreateAiModel(e.target.value)}
                            disabled={createAiModelsLoading || createAiModelOptions.length === 0}
                            className="w-full px-3 py-2 rounded-xl border border-slate-200 text-sm text-slate-700 bg-white disabled:bg-slate-100"
                          >
                            <option value="">
                              {createAiModelsLoading ? '正在获取模型…' : createAiModelOptions.length === 0 ? '未获取到模型' : '请选择模型'}
                            </option>
                            {createAiModelOptions.map((item) => (
                              <option key={item.id} value={item.id}>{item.id}</option>
                            ))}
                          </select>
                        </div>
                      </div>

                      <div className="mb-5">
                        <div className="flex items-center justify-between mb-2">
                          <label className="text-sm font-medium text-slate-700">证据强度</label>
                          <span className="text-xs text-slate-500">{createEvidenceLevel}/5</span>
                        </div>
                        <input
                          type="range"
                          min={1}
                          max={5}
                          value={createEvidenceLevel}
                          onChange={(e) => setCreateEvidenceLevel(Number(e.target.value))}
                          className="w-full"
                        />
                        <label className="mt-2 flex items-center gap-2 text-sm text-slate-600">
                          <input
                            type="checkbox"
                            checked={createStyleCard}
                            onChange={(e) => setCreateStyleCard(e.target.checked)}
                            className="rounded border-slate-300"
                          />
                          启用风格卡（强化结构与表达）
                        </label>
                      </div>

                    </div>
                  )}

                  {createError && (
                    <div className="mb-4 rounded-xl border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
                      {createError}
                    </div>
                  )}

                  {/* 提示 */}
                  <div className="p-3 rounded-xl bg-brand-soft text-sm text-night">
                    <p>AI 将自动为您：</p>
                    <ul className="mt-2 space-y-1 text-xs">
                      <li className="flex items-center gap-2">
                        <Check className="w-3 h-3" />
                        生成吸引人的标题
                      </li>
                      <li className="flex items-center gap-2">
                        <Check className="w-3 h-3" />
                        创作完整文章内容
                      </li>
                      <li className="flex items-center gap-2">
                        <Check className="w-3 h-3" />
                        保存为可编辑草稿
                      </li>
                    </ul>
                  </div>
                </div>

                <div className="flex gap-3 px-6 py-4 border-t border-slate-100 bg-slate-50">
                  <button
                    onClick={() => setShowCreateModal(false)}
                    className="flex-1 px-4 py-2.5 rounded-xl bg-white border border-slate-200 text-slate-700 font-medium hover:bg-slate-100"
                  >
                    取消
                  </button>
                  <button
                    onClick={executeQuickCreate}
                    className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-night to-night-elevated text-white font-medium hover:opacity-90"
                  >
                    <Sparkles className="w-4 h-4" />
                    一键全稿
                  </button>
                </div>
              </>
            )}

            {/* 创作中步骤 */}
            {createStep === 'creating' && (
              <div className="px-6 py-10">
                <div className="text-center">
                  <div className="relative w-20 h-20 mx-auto mb-6">
                    <div className="absolute inset-0 rounded-full border-4 border-slate-100" />
                    <div
                      className="absolute inset-0 rounded-full border-4 border-night transition-all duration-500"
                      style={{
                        clipPath: `polygon(50% 0%, 100% 0%, 100% 100%, 50% 100%, 50% ${100 - createProgress}%, ${50 + createProgress/2}% ${100 - createProgress}%, ${50 - createProgress/2}% ${100 - createProgress}%)`
                      }}
                    />
                    <div className="absolute inset-0 flex items-center justify-center">
                      <span className="text-lg font-bold text-night">{createProgress}%</span>
                    </div>
                  </div>

                  <h3 className="text-lg font-semibold text-slate-900 mb-2">
                    AI 正在创作中...
                  </h3>
                  <p className="text-sm text-slate-500">
                    {createProgress < 30 && '正在分析热点内容...'}
                    {createProgress >= 30 && createProgress < 60 && '正在构思文章结构...'}
                    {createProgress >= 60 && createProgress < 90 && '正在生成正文内容...'}
                    {createProgress >= 90 && '正在优化排版格式...'}
                  </p>
                </div>

                {/* 进度步骤 */}
                <div className="mt-8 space-y-3">
                  {[
                    { label: '分析热点', progress: 25 },
                    { label: '生成标题', progress: 50 },
                    { label: '创作内容', progress: 75 },
                    { label: '生成封面', progress: 100 },
                  ].map((step, idx) => (
                    <div key={idx} className="flex items-center gap-3">
                      <div className={`w-6 h-6 rounded-full flex items-center justify-center ${
                        createProgress >= step.progress
                          ? 'bg-night text-white'
                          : 'bg-slate-100 text-slate-400'
                      }`}>
                        {createProgress >= step.progress ? (
                          <Check className="w-3 h-3" />
                        ) : (
                          <span className="text-xs">{idx + 1}</span>
                        )}
                      </div>
                      <span className={`text-sm ${
                        createProgress >= step.progress ? 'text-slate-900' : 'text-slate-400'
                      }`}>
                        {step.label}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 成功步骤 */}
            {createStep === 'success' && (
              <div className="px-6 py-8">
                <div className="text-center">
                  <div className="w-16 h-16 rounded-full bg-emerald-100 flex items-center justify-center mx-auto mb-4">
                    <Check className="w-8 h-8 text-emerald-600" />
                  </div>
                  <h3 className="text-xl font-semibold text-slate-900 mb-2">创作完成！</h3>
                  <p className="text-sm text-slate-500 mb-6">全稿已生成，进入写作台润色后可推微信草稿</p>

                  {createdArticle && (
                    <div className="p-4 rounded-xl bg-slate-50 text-left mb-6">
                      <div className="flex items-center gap-2 mb-2">
                        <FileText className="w-4 h-4 text-slate-400" />
                        <span className="text-sm font-medium text-slate-900 line-clamp-1">
                          {createdArticle.title || creatingNews.title}
                        </span>
                      </div>
                      <div className="flex items-center gap-4 text-xs text-slate-500">
                        <span className="flex items-center gap-1">
                          <PenTool className="w-3 h-3" />
                          {createdArticle.word_count || '约1000'} 字
                        </span>
                        <span className="flex items-center gap-1">
                          <Sparkles className="w-3 h-3" />
                          AI 创作
                        </span>
                      </div>
                    </div>
                  )}
                </div>

                <div className="flex flex-col gap-2">
                  <button
                    onClick={goToEdit}
                    className="flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-gradient-to-r from-night to-night-elevated text-white font-medium hover:opacity-90"
                  >
                    <PenTool className="w-4 h-4" />
                    继续编辑
                    <ArrowRight className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => setShowCreateModal(false)}
                    className="px-4 py-2.5 rounded-xl bg-slate-100 text-slate-700 font-medium hover:bg-slate-200"
                  >
                    留在当前页
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* AI大纲弹窗 */}
      {showOutlineModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => setShowOutlineModal(false)} />
          <div className="relative w-full max-w-2xl bg-white rounded-2xl shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-100">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-orange-400 to-pink-500 flex items-center justify-center">
                  <Wand2 className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h3 className="text-lg font-semibold text-slate-900">AI 智能大纲</h3>
                  <p className="text-sm text-slate-500">基于热点生成创作大纲</p>
                </div>
              </div>
              <button onClick={() => setShowOutlineModal(false)} aria-label="关闭大纲弹窗" className="p-2 rounded-lg hover:bg-slate-100">
                <X className="w-5 h-5 text-slate-500" />
              </button>
            </div>

            <div className="px-6 py-6 max-h-[60vh] overflow-y-auto">
              {selectedNewsForOutline && (
                <div className="mb-4 p-3 rounded-xl bg-slate-50">
                  <p className="text-xs text-slate-500 mb-1">参考热点</p>
                  <p className="font-medium text-slate-900 text-sm">{selectedNewsForOutline.title}</p>
                </div>
              )}

              {outlineError ? (
                <div className="flex flex-col items-center py-12 text-center">
                  <p className="text-red-600 font-medium">{outlineError}</p>
                  <button
                    onClick={() => selectedNewsForOutline && handleGenerateOutline(selectedNewsForOutline)}
                    className="mt-4 px-4 py-2 rounded-xl bg-red-50 text-red-700 text-sm font-medium hover:bg-red-100"
                  >
                    重新生成
                  </button>
                </div>
              ) : isGeneratingOutline ? (
                <div className="flex flex-col items-center py-12">
                  <Loader2 className="w-8 h-8 animate-spin text-star-trail mb-4" />
                  <p className="text-slate-600 font-medium">AI 正在构思大纲...</p>
                </div>
              ) : generatedOutlines.length > 0 ? (
                <div className="space-y-3">
                  {generatedOutlines.map((outline, index) => (
                    <button
                      key={index}
                      type="button"
                      onClick={() => setSelectedOutlineIndex(index)}
                      aria-pressed={selectedOutlineIndex === index}
                      className={`w-full text-left p-4 rounded-xl border transition-all ${
                        selectedOutlineIndex === index
                          ? 'bg-brand-soft border-night/40 ring-2 ring-starlight/25'
                          : 'bg-slate-50 border-transparent hover:bg-brand-soft hover:border-night/20'
                      }`}
                    >
                      <div className="flex items-center gap-3 mb-2">
                        <span className={`w-6 h-6 rounded-lg text-white text-xs font-semibold flex items-center justify-center ${
                          selectedOutlineIndex === index ? 'bg-night' : 'bg-night'
                        }`}>
                          {selectedOutlineIndex === index ? <Check className="w-3.5 h-3.5" /> : index + 1}
                        </span>
                        <h4 className="font-medium text-slate-900">{outline.angle}</h4>
                      </div>
                      <p className="text-sm text-slate-600 mb-2 ml-9">{outline.title}</p>
                      <ul className="space-y-1 ml-9">
                        {outline.points.slice(0, 3).map((point, pIndex) => (
                          <li key={pIndex} className="flex items-start gap-2 text-sm text-slate-500">
                            <div className="w-1 h-1 rounded-full bg-star-trail mt-2 flex-shrink-0" />
                            {point}
                          </li>
                        ))}
                      </ul>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12">
                  <Sparkles className="w-10 h-10 text-slate-300 mx-auto mb-4" />
                  <p className="text-slate-500">生成中...</p>
                </div>
              )}
            </div>

            <div className="flex justify-end gap-3 px-6 py-4 border-t border-slate-100 bg-slate-50">
              <button
                onClick={() => setShowOutlineModal(false)}
                className="px-4 py-2 rounded-xl text-slate-600 hover:bg-slate-200 font-medium"
              >
                取消
              </button>
              {generatedOutlines.length > 0 && (
                <button
                  type="button"
                  onClick={handleOutlineHandoff}
                  disabled={selectedOutlineIndex === null}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-900 text-white font-medium hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  前往创作
                  <ArrowRight className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
