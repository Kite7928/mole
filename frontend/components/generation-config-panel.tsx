'use client'

import { Settings2 } from 'lucide-react'

export interface AiProviderOption {
  provider: string
  name: string
  model: string
  configured: boolean
  is_default: boolean
}

export interface AiModelOption {
  id: string
  name: string
}

export interface WritingStyleOption {
  id: string
  name: string
  desc: string
  icon: string
}

interface GenerationConfigPanelProps {
  aiProviders: AiProviderOption[]
  aiProvider: string
  aiModel: string
  modelOptions?: AiModelOption[]
  modelsLoading?: boolean
  modelsError?: string
  writingStyle: string
  writingStyles: WritingStyleOption[]
  onProviderChange: (providerId: string) => void
  onModelChange: (model: string) => void
  onWritingStyleChange: (styleId: string) => void
  settingsHref?: string
}

export default function GenerationConfigPanel({
  aiProviders,
  aiProvider,
  aiModel,
  modelOptions = [],
  modelsLoading = false,
  modelsError = '',
  writingStyle,
  writingStyles,
  onProviderChange,
  onModelChange,
  onWritingStyleChange,
  settingsHref = '/settings',
}: GenerationConfigPanelProps) {
  const activeProvider = aiProviders.find((item) => item.provider === aiProvider)
  const selectedProviderValue = aiProviders.some((item) => item.provider === aiProvider) ? aiProvider : ''

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5">
      <div className="mb-4 flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-900">
          <Settings2 className="h-4 w-4 text-white" />
        </div>
        <div className="min-w-0">
          <h2 className="font-semibold text-slate-900">生成配置</h2>
          <p className="mt-0.5 text-xs text-slate-500">仅选用设置页已配置的 AI 提供商，密钥不会出现在写作台。</p>
        </div>
      </div>

      <div className="space-y-4">
        {aiProviders.length === 0 ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-3 text-xs text-amber-800">
            尚未检测到可用的 AI 提供商。请先到
            <a href={settingsHref} className="mx-1 font-medium text-amber-900 underline underline-offset-2">
              设置页
            </a>
            配置并保存密钥后再回来生成。
          </div>
        ) : (
          <>
            <label className="block text-sm font-medium text-slate-700">
              AI 提供商
              <select
                value={selectedProviderValue}
                onChange={(event) => onProviderChange(event.target.value)}
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100"
              >
                <option value="">请选择提供商</option>
                {aiProviders.map((provider) => (
                  <option key={provider.provider} value={provider.provider}>
                    {provider.name}{provider.is_default ? '（默认）' : ''}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-sm font-medium text-slate-700">
              写作模型
              <select
                value={modelOptions.some((item) => item.id === aiModel) ? aiModel : ''}
                onChange={(event) => onModelChange(event.target.value)}
                disabled={modelsLoading || modelOptions.length === 0}
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100 disabled:text-slate-500"
              >
                <option value="">
                  {modelsLoading
                    ? '正在从中转站获取模型…'
                    : modelOptions.length === 0
                      ? (modelsError || '未获取到模型，请检查设置页 Base URL / Key')
                      : '请选择模型'}
                </option>
                {modelOptions.map((item) => (
                  <option key={item.id} value={item.id}>{item.id}</option>
                ))}
              </select>
            </label>
            <p className="text-xs text-slate-500">
              打开本页会用设置里已保存的密钥自动请求 {`/v1/models`} 并填入下拉。临时更换不会改系统设置。
            </p>
            {modelsError && modelOptions.length > 0 ? (
              <p className="text-xs text-amber-700">{modelsError}</p>
            ) : null}
          </>
        )}
      </div>

      <div className="mt-5 border-t border-slate-100 pt-4">
        <span className="text-xs font-medium text-slate-600">写作风格</span>
        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
          {writingStyles.map((style) => {
            const selected = writingStyle === style.id
            return (
              <button
                type="button"
                key={style.id}
                onClick={() => onWritingStyleChange(style.id)}
                className={`rounded-lg border px-3 py-2.5 text-left transition-colors ${
                  selected ? 'border-blue-500 bg-blue-50' : 'border-slate-200 hover:bg-slate-50'
                }`}
                aria-pressed={selected}
              >
                <span className="flex items-center gap-2 text-sm font-medium text-slate-900">
                  <span aria-hidden="true">{style.icon}</span>{style.name}
                </span>
                <span className="mt-0.5 block text-xs text-slate-500">{style.desc}</span>
              </button>
            )
          })}
        </div>
      </div>
    </section>
  )
}
