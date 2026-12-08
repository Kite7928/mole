'use client'

import { apiFetch } from '@/lib/api'

import Link from 'next/link'
import { useEffect, useMemo, useState } from 'react'
import { useRouter } from 'next/navigation'
import {
  ArrowRight,
  Bot,
  CalendarDays,
  CircleDashed,
  Compass,
  Flame,
  Home,
  Lightbulb,
  MessageCircleMore,
  RadioTower,
  Settings2,
  SquarePen,
  Stars,
  Wand2,
} from 'lucide-react'

import { API_URL } from '@/lib/api'

interface Article {
  id: number
  title: string
  status: string
  created_at: string
  view_count: number
}

interface HotItem {
  title: string
  source: string
  heat: number
  heat_score?: number
  origin?: string
  stable_key?: string
}

interface ProviderOverview {
  configured_count: number
  enabled_count: number
  recommended_name: string | null
}


const sourceLabelMap: Record<string, string> = {
  baidu: '百度',
  toutiao: '头条',
  zhihu: '知乎',
  wechat: '微信热文',
}

const sourceTabs = [
  { id: 'all', label: '全部' },
  { id: 'baidu', label: '百度' },
  { id: 'toutiao', label: '头条' },
  { id: 'zhihu', label: '知乎' },
  { id: 'wechat', label: '微信热文' },
]

const sourceAliasMap: Record<string, string[]> = {
  all: [],
  baidu: ['baidu'],
  toutiao: ['toutiao'],
  zhihu: ['zhihu'],
  wechat: ['wechat', 'weixin', 'wechat_hot'],
}

const mobileNavItems = [
  { href: '/hotspots', label: '今日可写', icon: Flame },
  { href: '/articles/create', label: '写作台', icon: SquarePen },
  { href: '/articles', label: '草稿箱', icon: Home },
  { href: '/settings', label: '设置', icon: Settings2 },
]

export default function HomePage() {
  const router = useRouter()
  const [articles, setArticles] = useState<Article[]>([])
  const [hotItems, setHotItems] = useState<HotItem[]>([])
  const [loading, setLoading] = useState(true)
  const [selectedSource, setSelectedSource] = useState('all')
  const [hasAiConfig, setHasAiConfig] = useState(false)
  const [hasWechatConfig, setHasWechatConfig] = useState(false)
  const [providerOverview, setProviderOverview] = useState<ProviderOverview>({
    configured_count: 0,
    enabled_count: 0,
    recommended_name: null,
  })

  useEffect(() => {
    const loadDashboard = async () => {
      setLoading(true)
      try {
        await Promise.allSettled([
          loadArticles(),
          loadConfig(),
          loadProviderOverview(),
          loadHotItems(),
                  ])
      } finally {
        setLoading(false)
      }
    }

    void loadDashboard()
  }, [])

  const loadArticles = async () => {
    const response = await apiFetch(`${API_URL}/api/articles?limit=6`)
    if (!response.ok) return

    const data = await response.json()
    const list = Array.isArray(data) ? data : data.articles || []
    setArticles(list)
  }

  const loadConfig = async () => {
    const response = await apiFetch(`${API_URL}/api/config`)
    if (!response.ok) return

    const payload = await response.json()
    const config = payload.config || payload
    const aiConfigured = Boolean(
      config.api_key ||
        config.openai_api_key ||
        config.deepseek_api_key ||
        config.gemini_api_key
    )
    const wechatConfigured = Boolean(config.wechat_app_id && config.wechat_app_secret)

    setHasAiConfig(aiConfigured)
    setHasWechatConfig(wechatConfigured)
  }

  const loadProviderOverview = async () => {
    const response = await apiFetch(`${API_URL}/api/config/providers/status/overview`)
    if (!response.ok) return

    const payload = await response.json()
    const overview = payload.overview || {}
    setProviderOverview({
      configured_count: overview.configured_count || 0,
      enabled_count: overview.enabled_count || 0,
      recommended_name: overview.recommended_name || null,
    })
  }

  const loadHotItems = async () => {
    const response = await apiFetch(`${API_URL}/api/hotspots?limit=12`)
    if (!response.ok) return

    const payload = await response.json()
    const items = Array.isArray(payload.items) ? payload.items : []
    setHotItems(
      items.map((item: Record<string, unknown>) => {
        const heatScore =
          typeof item.heat_score === 'number'
            ? item.heat_score
            : typeof item.heat === 'number'
              ? item.heat
              : 0
        return {
          title: typeof item.title === 'string' ? item.title : '',
          source: typeof item.source === 'string' ? item.source : 'unknown',
          heat: heatScore,
          heat_score: heatScore,
          origin: typeof item.origin === 'string' ? item.origin : undefined,
          stable_key: typeof item.stable_key === 'string' ? item.stable_key : undefined,
        }
      }).filter((item: HotItem) => Boolean(item.title)),
    )
  }

  const filteredHotItems = useMemo(() => {
    if (selectedSource === 'all') return hotItems
    const aliases = sourceAliasMap[selectedSource] || []
    return hotItems.filter((item) => aliases.includes(String(item.source).toLowerCase()))
  }, [hotItems, selectedSource])

  const topHotItems = filteredHotItems.slice(0, 5)
  const publishedCount = articles.filter((item) => item.status === 'published').length
  const totalReads = articles.reduce((sum, item) => sum + (item.view_count || 0), 0)
  const displayedHotItems = topHotItems.length > 0 ? topHotItems : hotItems.slice(0, 5)
  const dateLabel = new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    weekday: 'long',
  }).format(new Date())

  const promptStatusLabel = hasAiConfig ? '已配置' : '未配置'
  const wechatStatusLabel = hasWechatConfig ? '已配置' : '未配置'
  const updateTimeLabel = new Intl.DateTimeFormat('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date())

  const handleWriteFromHot = (title: string, source: string) => {
    const url = `/articles/create?from_news=true&title=${encodeURIComponent(title)}&source=${encodeURIComponent(source)}`
    router.push(url)
  }

  const inspirationItems = [
    {
      title: '热点会思考',
      subtitle: '基于热榜快速提炼观点',
      href: '/hotspots',
      icon: Flame,
    },
    {
      title: '今日可写',
      subtitle: '全源混排 · 可写分 · 古典滤镜全稿',
      href: '/hotspots',
      icon: Lightbulb,
    },
    {
      title: '文章去打磨',
      subtitle: `已有 ${articles.length} 篇，继续完善成品`,
      href: '/articles',
      icon: CalendarDays,
    },
  ]

  const todayEnergy = displayedHotItems.length > 0 ? '灵感充足' : '等待刷新'
  const automationStatus = hasAiConfig && hasWechatConfig ? '就绪' : '待补配置'
  const providerSummary =
    providerOverview.configured_count > 0
      ? `已配置 ${providerOverview.configured_count} 个，启用 ${providerOverview.enabled_count} 个`
      : '暂未完成 AI 提供商配置'

  if (loading) {
    return (
      <div className="min-h-screen bg-[#f4f7fb] px-4 py-8">
        <div className="mx-auto max-w-md animate-pulse space-y-4">
          <div className="h-24 rounded-3xl bg-white/80" />
          <div className="h-28 rounded-3xl bg-[#ffcb55]/40" />
          <div className="grid grid-cols-3 gap-3">
            <div className="h-32 rounded-2xl bg-white/80" />
            <div className="h-32 rounded-2xl bg-white/80" />
            <div className="h-32 rounded-2xl bg-white/80" />
          </div>
          <div className="h-80 rounded-3xl bg-white/80" />
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-[radial-gradient(circle_at_top,_#eef3f9_0%,_#f4f7fb_45%,_#eef1f5_100%)] pb-24">
      <div className="mx-auto w-full max-w-md px-3 py-4 md:max-w-3xl md:px-6">
        <section className="relative overflow-hidden rounded-3xl bg-[linear-gradient(180deg,rgba(238,243,249,0.98),rgba(255,255,255,0.96))] px-4 py-4 shadow-lg">
          <div className="pointer-events-none absolute inset-x-0 top-0 h-24 bg-[radial-gradient(circle_at_top_left,rgba(91,141,239,0.16),transparent_55%),radial-gradient(circle_at_top_right,rgba(245,185,66,0.14),transparent_45%)]" />
          <div className="pointer-events-none absolute -right-5 top-10 h-24 w-24 rounded-full bg-white/40 blur-2xl" />
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium text-slate-500">{dateLabel}</p>
              <h1 className="mt-1.5 text-[2rem] font-semibold leading-none tracking-tight text-slate-900">下午好</h1>
              <p className="mt-2 text-sm text-slate-500">从热点到草稿，一颗星的距离。</p>
            </div>
            <div className="relative h-12 w-12 rounded-full bg-[linear-gradient(135deg,#0B1220,#1a2744)] p-[2px] shadow-lg shadow-night/20">
              <div className="flex h-full w-full items-center justify-center rounded-full bg-white text-[12px] font-bold text-night">
                启
              </div>
              <span className="absolute -bottom-0.5 -right-0.5 h-3.5 w-3.5 rounded-full border-2 border-white bg-starlight" />
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-[11px] font-medium text-slate-700 shadow-sm">
              <span className="h-2 w-2 rounded-full bg-slate-900/90" />
              公众号
              <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">{wechatStatusLabel}</span>
            </span>
            <span className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-[11px] font-medium text-slate-700 shadow-sm">
              <span className="h-2 w-2 rounded-full bg-slate-900/90" />
              提示词
              <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">{promptStatusLabel}</span>
            </span>
            <Link
              href="/hotspots"
              className="ml-auto inline-flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-[11px] font-semibold text-slate-700 shadow-sm"
            >
              热榜
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <div className="mt-4 grid grid-cols-[1.2fr_0.8fr] gap-3">
            <div className="rounded-2xl bg-[linear-gradient(135deg,rgba(11,18,32,0.95),rgba(26,39,68,0.9))] px-4 py-4 text-white shadow-lg">
              <div className="flex items-center gap-2 text-[11px] text-slate-300">
                <Stars className="h-3.5 w-3.5 text-starlight" />
                今日创作引擎
              </div>
              <p className="mt-3 text-2xl font-semibold leading-none">{todayEnergy}</p>
              <p className="mt-2 text-xs text-slate-300">
                热点 {hotItems.length} 条 · 去今日可写开写。
              </p>
            </div>
            <div className="rounded-2xl bg-white/80 px-4 py-4 shadow-md">
              <div className="flex items-center gap-2 text-[11px] text-slate-400">
                <RadioTower className="h-3.5 w-3.5" />
                工作状态
              </div>
              <p className="mt-3 text-lg font-semibold text-slate-900">{automationStatus}</p>
              <p className="mt-2 text-xs text-slate-500">
                文章 {articles.length} 篇，AI 提供商 {providerOverview.enabled_count} 个已启用。
              </p>
            </div>
          </div>
        </section>

        <section className="mt-3.5 grid grid-cols-[1.55fr_1fr] gap-3">
          <div className="relative overflow-hidden rounded-3xl bg-[linear-gradient(180deg,#eef3f9,#ffffff)] p-4.5 shadow-md">
            <div className="pointer-events-none absolute right-0 top-0 h-24 w-24 rounded-full bg-starlight/20 blur-2xl" />
            <div className="inline-flex rounded-full bg-white/90 px-3 py-1 text-[11px] font-semibold text-night">
              拾贝猫 · 启星
            </div>
            <h2 className="mt-3 text-[2rem] font-semibold leading-none tracking-tight text-slate-900">开始创作</h2>
            <p className="mt-2 text-xs text-slate-500">一键生成标题、结构与正文</p>

            <div className="mt-5 flex items-center gap-3">
              <button
                onClick={() => router.push('/articles/create')}
                className="rounded-full bg-night px-4 py-2 text-sm font-semibold text-starlight-foreground shadow-lg shadow-night/20"
              >
                去写作
              </button>
              <span className="text-sm font-medium text-slate-700">支持热榜一键写 TOP1</span>
            </div>

            <div className="mt-5 flex items-center gap-2 text-[11px] text-slate-400">
              <CircleDashed className="h-3.5 w-3.5" />
              已接入文章、热点、配置三条现有数据流
            </div>
          </div>

          <div className="grid gap-3">
            <Link
              href="/settings"
              className="rounded-2xl bg-white p-4 shadow-md"
            >
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-slate-100 text-slate-700">
                  <MessageCircleMore className="h-4 w-4" />
                </div>
                <div>
                  <p className="text-[15px] font-semibold text-slate-900">写作配置</p>
                  <p className="text-xs text-slate-500">{providerSummary}</p>
                </div>
              </div>
            </Link>

            <Link
              href="/articles/create"
              className="rounded-2xl bg-white p-4 shadow-md"
            >
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-slate-100 text-slate-700">
                  <Bot className="h-4 w-4" />
                </div>
                <div>
                  <p className="text-[15px] font-semibold text-slate-900">写作台</p>
                  <p className="text-xs text-slate-500">
                    {providerOverview.recommended_name
                      ? `模型：${providerOverview.recommended_name}`
                      : '润色全稿 · 推微信草稿'}
                  </p>
                </div>
              </div>
            </Link>
          </div>
        </section>

        <section className="mt-3.5 rounded-3xl bg-white px-4 py-5 shadow-lg">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-xl font-semibold text-slate-900">今日热榜</h3>
              <p className="mt-1 text-xs text-slate-400">更新于 {updateTimeLabel}</p>
            </div>
            <Link href="/hotspots" className="text-sm font-medium text-slate-500">
              更多
            </Link>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            {sourceTabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setSelectedSource(tab.id)}
                className={`rounded-full px-3 py-1.5 text-[11px] font-medium transition ${
                  selectedSource === tab.id
                    ? 'bg-slate-900 text-white shadow-md'
                    : 'bg-slate-100/80 text-slate-400'
                }`}
              >
                {tab.label}
              </button>
            ))}
            <button
              onClick={() => router.push('/hotspots')}
              className="ml-auto rounded-full bg-slate-900 px-3 py-1.5 text-[11px] font-semibold text-white shadow-lg shadow-slate-900/15"
            >
              写 TOP1
            </button>
            <button
              onClick={() => router.push('/articles/create')}
              className="rounded-full bg-slate-100 px-3 py-1.5 text-[11px] font-semibold text-slate-700"
            >
              随机写
            </button>
          </div>

          <div className="mt-4 space-y-3">
            {displayedHotItems.map((item, index) => (
              <div
                key={`${item.source}-${item.title}-${index}`}
                className="flex items-center gap-3 rounded-2xl bg-[linear-gradient(180deg,#ffffff,#f8fafc)] px-3 py-3 shadow-sm"
              >
                <div className="flex h-10 w-10 flex-col items-center justify-center rounded-2xl bg-slate-50 text-slate-700 shadow-sm">
                  <span className="text-sm font-semibold">{index + 1}</span>
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-slate-900">{item.title}</p>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-400">
                    <span>{sourceLabelMap[item.source] || item.source}</span>
                    <span>{index === 0 ? '热' : '新'}</span>
                  </div>
                </div>
                <button
                  onClick={() => handleWriteFromHot(item.title, item.source)}
                  className="rounded-full bg-slate-900 px-3 py-1.5 text-[11px] font-semibold text-white shadow-lg shadow-slate-900/15"
                >
                  写作
                </button>
              </div>
            ))}
          </div>

          <div className="mt-4 flex items-center justify-between text-sm">
            <Link href="/hotspots" className="font-medium text-slate-900">
              展开更多（{hotItems.length}条）
            </Link>
            <span className="text-slate-400">本地草稿/已推草稿见草稿箱</span>
          </div>
        </section>

        <section className="mt-3.5 rounded-3xl bg-white px-4 py-5 shadow-lg">
          <div className="flex items-center justify-between">
            <h3 className="text-xl font-semibold text-slate-900">灵感指令</h3>
            <span className="text-xs text-slate-400">点一下就带着模板去写作</span>
          </div>

          <div className="mt-4 space-y-3">
            {inspirationItems.map((item) => (
              <Link
                key={item.title}
                href={item.href}
                className="flex items-center gap-3 rounded-2xl bg-slate-50 px-4 py-4"
              >
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white text-orange-500 shadow-sm">
                  <item.icon className="h-5 w-5" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-slate-900">{item.title}</p>
                  <p className="mt-1 text-xs text-slate-400">{item.subtitle}</p>
                </div>
                <ArrowRight className="h-4 w-4 text-slate-300" />
              </Link>
            ))}
          </div>
        </section>
      </div>

      <nav className="fixed inset-x-0 bottom-0 z-20 mx-auto w-full max-w-md border-t border-white/70 bg-white/92 px-4 py-2 shadow-lg backdrop-blur md:hidden">
        <div className="grid grid-cols-5 gap-1">
          {mobileNavItems.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={`flex flex-col items-center justify-center rounded-2xl py-2 text-xs ${
                item.href === '/' ? 'text-blue-600' : 'text-slate-400'
              }`}
            >
              <item.icon className="mb-1 h-4 w-4" />
              {item.label}
            </Link>
          ))}
        </div>
      </nav>
    </div>
  )
}
