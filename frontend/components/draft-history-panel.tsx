'use client'

import { useMemo, useState } from 'react'
import { History, RotateCcw, GitCompare, X, Clock3 } from 'lucide-react'
import {
  computeLineDiff,
  getDraftAgeLabel,
  summarizeDiff,
  type DiffLine,
  type DraftHistoryEntry,
} from '@/app/articles/create/article-create-utils'

type DraftHistoryPanelProps = {
  history: DraftHistoryEntry[]
  current: {
    title: string
    summary: string
    content: string
  }
  onRestore: (entry: DraftHistoryEntry) => void
  onManualSnapshot?: () => void
  className?: string
}

function DiffBlock({ title, lines }: { title: string; lines: DiffLine[] }) {
  const summary = summarizeDiff(lines)
  if (!summary.changed && lines.length === 0) {
    return (
      <div className="rounded-lg border border-slate-100 bg-slate-50 px-2.5 py-2 text-[11px] text-slate-500">
        {title}：无内容
      </div>
    )
  }
  if (!summary.changed) {
    return (
      <div className="rounded-lg border border-slate-100 bg-slate-50 px-2.5 py-2 text-[11px] text-slate-500">
        {title}：无变化
      </div>
    )
  }
  return (
    <div className="overflow-hidden rounded-lg border border-slate-200">
      <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
        <span className="font-medium">{title}</span>
        <span>+{summary.added} / -{summary.removed}</span>
      </div>
      <div className="max-h-40 overflow-y-auto font-mono text-[11px] leading-5">
        {lines.map((line, index) => (
          <div
            key={`${title}-${index}-${line.kind}`}
            className={`whitespace-pre-wrap break-words px-2 py-0.5 ${
              line.kind === 'add'
                ? 'bg-emerald-50 text-emerald-800'
                : line.kind === 'remove'
                  ? 'bg-rose-50 text-rose-800'
                  : 'text-slate-600'
            }`}
          >
            <span className="mr-1 inline-block w-3 text-slate-400">
              {line.kind === 'add' ? '+' : line.kind === 'remove' ? '-' : ' '}
            </span>
            {line.text || ' '}
          </div>
        ))}
      </div>
    </div>
  )
}

export default function DraftHistoryPanel({
  history,
  current,
  onRestore,
  onManualSnapshot,
  className = '',
}: DraftHistoryPanelProps) {
  const [diffEntryId, setDiffEntryId] = useState<string | null>(null)

  const diffEntry = useMemo(
    () => history.find((item) => item.id === diffEntryId) || null,
    [diffEntryId, history],
  )

  const titleDiff = useMemo(
    () => (diffEntry ? computeLineDiff(diffEntry.title, current.title) : []),
    [diffEntry, current.title],
  )
  const summaryDiff = useMemo(
    () => (diffEntry ? computeLineDiff(diffEntry.summary, current.summary) : []),
    [diffEntry, current.summary],
  )
  const contentDiff = useMemo(
    () => (diffEntry ? computeLineDiff(diffEntry.content, current.content) : []),
    [diffEntry, current.content],
  )

  return (
    <section className={`rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm ${className}`}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <History className="h-4 w-4 text-slate-500" />
          <h3 className="text-sm font-medium text-slate-800">本地版本</h3>
          <span className="text-[11px] text-slate-400">{history.length}</span>
        </div>
        {onManualSnapshot && (
          <button
            type="button"
            onClick={onManualSnapshot}
            className="text-[11px] font-medium text-night hover:underline"
          >
            存快照
          </button>
        )}
      </div>
      <p className="mb-2 text-[11px] text-slate-400">自动保存去重；可对比当前稿并一键恢复。</p>

      {history.length === 0 ? (
        <p className="text-sm text-slate-500">暂无历史版本。编辑内容后会自动记录。</p>
      ) : (
        <ul className="max-h-56 space-y-1.5 overflow-y-auto pr-0.5">
          {history.map((entry) => {
            const active = diffEntryId === entry.id
            return (
              <li
                key={entry.id}
                className={`rounded-xl border px-2.5 py-2 ${
                  active ? 'border-night/20 bg-brand-soft/80' : 'border-slate-100 bg-slate-50/70'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium text-slate-800">
                      {entry.title?.trim() || entry.topic?.trim() || '未命名版本'}
                    </p>
                    <p className="mt-0.5 flex items-center gap-1 text-[10px] text-slate-500">
                      <Clock3 className="h-3 w-3" />
                      {getDraftAgeLabel(entry.savedAt)}
                      <span className="text-slate-300">·</span>
                      {entry.source === 'manual' ? '手动快照' : entry.source === 'restore' ? '恢复点' : '自动'}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      onClick={() => setDiffEntryId(active ? null : entry.id)}
                      className="inline-flex items-center gap-0.5 rounded-md px-1.5 py-1 text-[10px] font-medium text-slate-600 hover:bg-white"
                      title="与当前稿对比"
                    >
                      <GitCompare className="h-3 w-3" />
                      对比
                    </button>
                    <button
                      type="button"
                      onClick={() => onRestore(entry)}
                      className="inline-flex items-center gap-0.5 rounded-md px-1.5 py-1 text-[10px] font-medium text-night hover:bg-white"
                      title="恢复此版本"
                    >
                      <RotateCcw className="h-3 w-3" />
                      恢复
                    </button>
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {diffEntry && (
        <div className="mt-3 space-y-2 rounded-xl border border-brand-muted bg-brand-soft/60 p-2.5">
          <div className="flex items-center justify-between gap-2">
            <p className="text-[11px] font-medium text-night">
              对比：历史 → 当前
            </p>
            <button
              type="button"
              onClick={() => setDiffEntryId(null)}
              className="rounded p-0.5 text-slate-500 hover:bg-white"
              aria-label="关闭对比"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <DiffBlock title="标题" lines={titleDiff} />
          <DiffBlock title="摘要" lines={summaryDiff} />
          <DiffBlock title="正文" lines={contentDiff} />
        </div>
      )}
    </section>
  )
}
