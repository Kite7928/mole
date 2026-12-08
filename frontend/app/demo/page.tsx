'use client'

import { useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { ArrowRight, Flame, Loader2, Sparkles, Wand2 } from 'lucide-react'
import {
  getDemoOverview,
  generateDemoDraft,
  type DemoHotspot,
  type DemoOverview,
  type DemoGenerateResult,
} from '@/lib/api'
import { BrandMark } from '@/components/brand/brand-mark'
import { BRAND } from '@/lib/brand'

const trendLabel = (v?: string) =>
  v === 'up' ? '↑ 热' : v === 'down' ? '↓ 降温' : '— 平稳'

export default function DemoPage() {
  const [overview, setOverview] = useState<DemoOverview | null>(null)
  const [loadError, setLoadError] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [theme, setTheme] = useState('moyu-green')
  const [result, setResult] = useState<DemoGenerateResult | null>(null)
  const [isGenerating, setIsGenerating] = useState(false)
  const [genError, setGenError] = useState('')

  const selected = useMemo(
    () => overview?.hotspots.find((h) => h.id === selectedId) ?? null,
    [overview, selectedId],
  )

  useEffect(() => {
    getDemoOverview()
      .then((data) => {
        setOverview(data)
        setSelectedId(data.hotspots[0]?.id ?? null)
        setTheme(data.themes[0]?.id ?? 'moyu-green')
      })
      .catch(() => setLoadError('演示数据加载失败，请确认后端已启动。'))
  }, [])

  const handleGenerate = async () => {
    if (!selectedId || isGenerating) return
    setIsGenerating(true)
    setGenError('')
    try {
      const res = await generateDemoDraft(selectedId, theme)
      setResult(res)
    } catch {
      setGenError('生成失败，请稍后重试。')
    } finally {
      setIsGenerating(false)
    }
  }

  return (
    <main className="relative min-h-screen overflow-hidden bg-[radial-gradient(circle_at_top,_#1a2744_0%,_#0B1220_45%,_#070b14_100%)]">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_20%_20%,hsl(var(--starlight)/0.12),transparent_40%),radial-gradient(circle_at_80%_10%,hsl(var(--star-trail)/0.15),transparent_35%)]" />

      <div className="relative mx-auto max-w-3xl px-6 py-10">
        {/* 头部 */}
        <header className="mb-8 flex items-center justify-between">
          <BrandMark variant="full" inverted size="md" />
          <Link
            href="/login"
            className="flex items-center gap-1.5 rounded-lg border border-white/15 bg-white/5 px-4 py-2 text-sm font-medium text-white/85 transition hover:bg-white/10"
          >
            登录正式版
            <ArrowRight className="h-4 w-4" />
          </Link>
        </header>

        {/* 英雄区 */}
        <section className="mb-8 text-center">
          <div className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-starlight/30 bg-starlight/10 px-3 py-1 text-xs font-medium text-starlight">
            <Sparkles className="h-3.5 w-3.5" />
            {BRAND.name} · 演示模式 · 无需登录
          </div>
          <h1 className="text-3xl font-bold text-white sm:text-4xl">
            {overview?.title ?? '从热点到草稿，一颗星的距离'}
          </h1>
          <p className="mx-auto mt-3 max-w-xl text-sm leading-relaxed text-white/70">
            {overview?.description ??
              '用示例热点 + 本地模板，30 秒生成一篇像样的公众号草稿。全程只读、无密钥、不留存数据。'}
          </p>
        </section>

        {loadError && (
          <div className="mb-6 rounded-xl border border-red-400/30 bg-red-950/40 px-4 py-3 text-center text-sm text-red-300">
            {loadError}
          </div>
        )}

        {/* 热点选择 */}
        <section className="mb-6">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white/90">
            <Flame className="h-4 w-4 text-starlight" />
            选一条今天的热点
          </h2>
          {overview && (
            <div className="space-y-2">
              {overview.hotspots.map((h, i) => (
                <DemoHotspotItem
                  key={h.id}
                  h={h}
                  index={i}
                  active={h.id === selectedId}
                  onSelect={() => {
                    setSelectedId(h.id)
                    setResult(null)
                  }}
                />
              ))}
            </div>
          )}
        </section>

        {/* 生成 + 预览 */}
        <section className="rounded-2xl border border-white/10 bg-white/5 p-5 backdrop-blur">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <label className="text-sm text-white/70">排版主题</label>
              <select
                value={theme}
                onChange={(e) => setTheme(e.target.value)}
                className="rounded-lg border border-white/15 bg-night-elevated px-3 py-1.5 text-sm text-white outline-none focus:border-starlight/50"
              >
                {overview?.themes.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </div>
            <button
              onClick={handleGenerate}
              disabled={!selectedId || isGenerating}
              className="flex items-center gap-2 rounded-xl bg-starlight px-5 py-2.5 text-sm font-semibold text-night shadow-lg shadow-starlight/20 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isGenerating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> 生成中…
                </>
              ) : (
                <>
                  <Wand2 className="h-4 w-4" /> 一键生成草稿
                </>
              )}
            </button>
          </div>

          {selected && !result && genError && (
            <p className="mb-3 text-sm text-red-300">{genError}</p>
          )}

          {!result && (
            <p className="text-center text-sm text-white/50">
              {selected
                ? `选择「${selected.title}」后点击上方按钮，体验从热点到草稿。`
                : '正在加载示例热点…'}
            </p>
          )}

          {result && (
            <article className="mt-2">
              <div className="mb-3 flex items-center gap-2 text-xs">
                <span className="rounded-md bg-emerald-500/15 px-2 py-1 text-emerald-300">
                  演示草稿 · 未创建 · 未发布
                </span>
                <span className="text-white/50">{result.hotspot.title}</span>
              </div>
              {/* 主题渲染预览（仅展示，内联样式的公众号 HTML） */}
              <div
                className="max-h-[420px] overflow-y-auto rounded-xl bg-white px-5 py-4"
                dangerouslySetInnerHTML={{ __html: result.draft.html }}
              />
              <details className="mt-3">
                <summary className="cursor-pointer text-xs text-white/60 hover:text-white/90">
                  查看 Markdown 原文
                </summary>
                <pre className="mt-2 max-h-64 overflow-y-auto rounded-lg bg-night-elevated/80 p-3 text-xs leading-relaxed text-white/75">
                  {result.draft.markdown}
                </pre>
              </details>
            </article>
          )}
        </section>

        {/* 底部信任提示 */}
        <footer className="mt-8 text-center text-xs text-white/50">
          <p>
            演示模式为本地确定性生成，不调用任何 AI 提供商，也不发布到任何平台。
          </p>
          <p className="mt-1">
            想要真正的 AI 协助与公众号草稿同步？{' '}
            <Link href="/login" className="text-starlight underline-offset-2 hover:underline">
              登录正式版
            </Link>
          </p>
        </footer>
      </div>
    </main>
  )
}

function DemoHotspotItem({
  h,
  index,
  active,
  onSelect,
}: {
  h: DemoHotspot
  index: number
  active: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`flex w-full items-start gap-3 rounded-xl border px-4 py-3 text-left transition ${
        active
          ? 'border-starlight/60 bg-starlight/10'
          : 'border-white/10 bg-white/5 hover:bg-white/10'
      }`}
    >
      <span
        className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
          active ? 'bg-starlight text-night' : 'bg-white/10 text-white/60'
        }`}
      >
        {index + 1}
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-medium text-white/90">{h.title}</span>
        <span className="mt-0.5 block truncate text-xs text-white/55">{h.summary}</span>
        <span className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-white/45">
          <span className="rounded bg-white/10 px-1.5 py-0.5">{h.category}</span>
          <span>{trendLabel(h.heat_trend)}</span>
          <span>{h.source_name}</span>
        </span>
      </span>
    </button>
  )
}