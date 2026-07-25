'use client'

import { Palette, Loader2, ShieldCheck, AlertTriangle } from 'lucide-react'
import type { GzhThemeOption } from '@/lib/api'

type GzhThemePanelProps = {
  themes: GzhThemeOption[]
  value: string
  loading?: boolean
  rendering?: boolean
  validation?: {
    pass: boolean
    issues: string[]
    warnings: string[]
  } | null
  onChange: (themeId: string) => void
  onRefresh?: () => void
  className?: string
}

export default function GzhThemePanel({
  themes,
  value,
  loading = false,
  rendering = false,
  validation = null,
  onChange,
  onRefresh,
  className = '',
}: GzhThemePanelProps) {
  return (
    <section className={`rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm ${className}`}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Palette className="h-4 w-4 text-violet-600" />
          <h3 className="text-sm font-medium text-slate-800">排版主题</h3>
        </div>
        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={rendering}
            className="text-[11px] font-medium text-violet-700 hover:underline disabled:opacity-50"
          >
            {rendering ? '渲染中…' : '刷新预览'}
          </button>
        )}
      </div>
      <p className="mb-2 text-[11px] text-slate-400">
        doocs 经典蓝 + gzh-design 规范主题；推草稿时使用当前主题内联渲染。
      </p>

      {loading ? (
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          加载主题…
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-1.5">
          {themes.map((theme) => {
            const active = theme.id === value
            return (
              <button
                key={theme.id}
                type="button"
                onClick={() => onChange(theme.id)}
                className={`rounded-xl border px-2.5 py-2 text-left transition-colors ${
                  active
                    ? 'border-violet-300 bg-violet-50 shadow-sm'
                    : 'border-slate-100 bg-slate-50/80 hover:border-slate-200 hover:bg-white'
                }`}
                title={theme.description}
              >
                <div className="mb-1 flex items-center gap-1.5">
                  <span
                    className="h-2.5 w-2.5 rounded-full ring-1 ring-black/5"
                    style={{ background: theme.colors?.primary || '#576b95' }}
                  />
                  <span className="truncate text-xs font-medium text-slate-800">{theme.name}</span>
                </div>
                <p className="line-clamp-2 text-[10px] leading-4 text-slate-500">
                  {theme.recommended ? '推荐 · ' : ''}
                  {theme.scenarios || theme.description}
                </p>
              </button>
            )
          })}
        </div>
      )}

      {validation && (
        <div
          className={`mt-2 rounded-lg border px-2.5 py-2 text-[11px] ${
            validation.pass
              ? 'border-emerald-100 bg-emerald-50/70 text-emerald-800'
              : 'border-amber-100 bg-amber-50/70 text-amber-900'
          }`}
        >
          <div className="mb-1 flex items-center gap-1 font-medium">
            {validation.pass ? (
              <ShieldCheck className="h-3.5 w-3.5" />
            ) : (
              <AlertTriangle className="h-3.5 w-3.5" />
            )}
            {validation.pass ? '排版校验通过' : '排版校验有问题'}
          </div>
          {validation.issues?.length > 0 && (
            <ul className="space-y-0.5">
              {validation.issues.map((item) => (
                <li key={item}>• {item}</li>
              ))}
            </ul>
          )}
          {validation.warnings?.length > 0 && (
            <ul className="mt-1 space-y-0.5 opacity-90">
              {validation.warnings.slice(0, 3).map((item) => (
                <li key={item}>• {item}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
