'use client'

import { Smartphone } from 'lucide-react'
import { PUBLIC_ACCOUNT } from '@/lib/shibeimao'

type WechatPhonePreviewProps = {
  title: string
  summary?: string
  /** 已是 HTML 的正文（调用方负责 Markdown 转换） */
  htmlContent: string
  coverImageUrl?: string
  apiBaseUrl?: string
  className?: string
}

function resolveImageUrl(url: string, apiBaseUrl = '') {
  if (!url) return ''
  if (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('data:')) return url
  const base = apiBaseUrl.replace(/\/$/, '')
  return `${base}/${url.replace(/^\//, '')}`
}

/**
 * 轻量微信公众号阅读页预览（非官方 SDK，仅视觉近似）
 */
export default function WechatPhonePreview({
  title,
  summary = '',
  htmlContent,
  coverImageUrl = '',
  apiBaseUrl = '',
  className = '',
}: WechatPhonePreviewProps) {
  const cover = resolveImageUrl(coverImageUrl, apiBaseUrl)
  const body = (htmlContent || '').trim() || '<p style="color:#999;font-size:13px">正文为空</p>'

  return (
    <section className={`rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm ${className}`}>
      <div className="mb-3 flex items-center gap-1.5">
        <Smartphone className="h-4 w-4 text-emerald-600" />
        <h3 className="text-sm font-medium text-slate-800">微信预览</h3>
        <span className="text-[11px] text-slate-400">近似阅读页</span>
      </div>

      <div className="mx-auto w-full max-w-[280px]">
        <div className="overflow-hidden rounded-[1.75rem] border-[6px] border-slate-900 bg-slate-900 shadow-xl shadow-slate-900/20">
          <div className="flex items-center justify-center bg-slate-900 py-1.5">
            <div className="h-1 w-16 rounded-full bg-slate-700" />
          </div>
          <div className="max-h-[420px] overflow-y-auto bg-[#f7f7f7]">
            <article className="bg-white px-3.5 pb-6 pt-3">
              <h2 className="text-[17px] font-semibold leading-snug text-[#1a1a1a]">
                {title?.trim() || '未命名标题'}
              </h2>
              <div className="mt-2 flex items-center gap-2 text-[11px] text-[#576b95]">
                <span>{PUBLIC_ACCOUNT.name}</span>
                <span className="text-slate-300">·</span>
                <span className="text-slate-400">刚刚</span>
              </div>

              {cover ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={cover}
                  alt="封面预览"
                  className="mt-3 w-full rounded-md object-cover"
                  style={{ maxHeight: 140 }}
                />
              ) : null}

              {summary?.trim() ? (
                <p className="mt-3 rounded-md bg-slate-50 px-2.5 py-2 text-[12px] leading-5 text-slate-600">
                  {summary.trim()}
                </p>
              ) : null}

              <div
                className="wechat-phone-body mt-3 text-[15px] leading-7 text-[#3f3f3f] [&_a]:text-[#576b95] [&_blockquote]:my-2 [&_blockquote]:border-l-2 [&_blockquote]:border-slate-200 [&_blockquote]:bg-slate-50 [&_blockquote]:px-3 [&_blockquote]:py-1 [&_blockquote]:text-slate-600 [&_h1]:my-2 [&_h1]:text-[1.1em] [&_h1]:font-semibold [&_h2]:my-2 [&_h2]:text-[1.05em] [&_h2]:font-semibold [&_h3]:my-2 [&_h3]:text-[1em] [&_h3]:font-semibold [&_img]:my-2 [&_img]:max-w-full [&_img]:rounded [&_li]:my-0.5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_p]:my-2 [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5"
                dangerouslySetInnerHTML={{ __html: body }}
              />
            </article>
          </div>
          <div className="flex justify-center bg-slate-900 py-2">
            <div className="h-1 w-24 rounded-full bg-slate-600" />
          </div>
        </div>
      </div>
    </section>
  )
}
