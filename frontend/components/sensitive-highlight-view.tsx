'use client'

import { useMemo } from 'react'
import { Highlighter } from 'lucide-react'
import { buildSensitiveHighlightHtml } from '@/app/articles/create/article-create-utils'

type SensitiveMatch = {
  word: string
  replacement?: string
  context?: string
  level?: 'block' | 'review'
  source?: string
}

type SensitiveHighlightViewProps = {
  content: string
  matches: SensitiveMatch[]
  onReplaceAll?: () => void
  className?: string
}

export default function SensitiveHighlightView({
  content,
  matches,
  onReplaceAll,
  className = '',
}: SensitiveHighlightViewProps) {
  const html = useMemo(
    () => buildSensitiveHighlightHtml(content, matches),
    [content, matches],
  )

  const unique = useMemo(() => {
    const map = new Map<string, SensitiveMatch>()
    for (const item of matches) {
      const word = (item.word || '').trim()
      if (!word || map.has(word.toLowerCase())) continue
      map.set(word.toLowerCase(), item)
    }
    return Array.from(map.values())
  }, [matches])

  if (unique.length === 0) return null

  return (
    <section className={`rounded-xl border border-amber-200 bg-amber-50/50 p-3 ${className}`}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Highlighter className="h-4 w-4 text-amber-700" />
          <h4 className="text-sm font-medium text-amber-900">敏感词高亮</h4>
          <span className="text-[11px] text-amber-700/80">{unique.length} 个词</span>
        </div>
        {onReplaceAll && (
          <button
            type="button"
            onClick={onReplaceAll}
            className="rounded-lg bg-amber-100 px-2.5 py-1 text-[11px] font-medium text-amber-900 hover:bg-amber-200"
          >
            一键替换全部
          </button>
        )}
      </div>

      <div className="mb-2 flex flex-wrap gap-1.5">
        {unique.map((item) => {
          const isBlock = item.level === 'block'
          return (
            <span
              key={item.word}
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] ${
                isBlock
                  ? 'border-red-200 bg-red-50 text-red-900'
                  : 'border-amber-200 bg-white text-amber-900'
              }`}
              title={item.source ? `来源：${item.source}${isBlock ? '（发布将被拦截）' : ''}` : undefined}
            >
              <mark
                className={`rounded px-0.5 ${
                  isBlock
                    ? 'bg-red-200 text-red-950'
                    : 'bg-amber-200 text-amber-950'
                }`}
              >
                {item.word}
              </mark>
              {isBlock && (
                <span className="font-medium text-red-700">禁发</span>
              )}
              {item.replacement ? (
                <span className="text-slate-500">→ {item.replacement}</span>
              ) : null}
            </span>
          )
        })}
      </div>

      <div
        className="max-h-52 overflow-y-auto rounded-lg border border-amber-100 bg-white px-3 py-2 text-sm leading-7 text-slate-800 [&_mark.sensitive-mark]:rounded [&_mark.sensitive-mark]:bg-amber-200 [&_mark.sensitive-mark]:px-0.5 [&_mark.sensitive-mark]:font-medium [&_mark.sensitive-mark]:text-amber-950"
        dangerouslySetInnerHTML={{ __html: html }}
      />
    </section>
  )
}
