"use client"

import { useEffect, useState } from "react"
import { CheckCircle, KeyRound, Loader2, RefreshCw, Save, Search, ShieldCheck, TestTube2, XCircle } from "lucide-react"

import { API_URL, apiFetch } from "@/lib/api"

type ApiProtocol = "auto" | "chat_completions" | "responses" | "gemini"

type AppConfig = {
  ai_provider: string
  base_url: string
  model: string
  api_protocol?: ApiProtocol
  enable_auto_publish: boolean
  max_news_count: number
  ai_configured: boolean
  wechat_configured: boolean
}

type Provider = {
  provider: string
  name: string
  base_url: string
  model: string
  configured: boolean
  is_enabled: boolean
  is_default: boolean
}

type ImageProvider = {
  id: number
  provider_type: string
  name: string
  is_enabled: boolean
  is_default: boolean
  configured: boolean
  api_config: Record<string, unknown>
  default_params: Record<string, unknown>
  priority: number
}

type ImageProviderDraft = {
  name: string
  base_url: string
  model: string
  width: string
  height: string
  style: string
  is_enabled: boolean
  is_default: boolean
  priority: string
}

type ModelOption = {
  id: string
  name: string
}

type WeChatConfig = {
  configured: boolean
  app_id: string
  app_id_configured: boolean
  app_secret_configured: boolean
  app_id_masked: string
  config_source: string
  draft_writes_enabled: boolean
}

type WeChatDiagnose = {
  configured: boolean
  config_source: string
  app_id_masked: string
  access_token: {
    ok: boolean
    status_code?: number
    detail?: unknown
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null
}

function asConfig(value: unknown): AppConfig | null {
  if (!isRecord(value) || !isRecord(value.config)) return null
  const config = value.config
  if (
    typeof config.ai_provider !== "string" ||
    typeof config.base_url !== "string" ||
    typeof config.model !== "string" ||
    typeof config.ai_configured !== "boolean" ||
    typeof config.wechat_configured !== "boolean"
  ) return null
  const protocol = config.api_protocol
  return {
    ai_provider: config.ai_provider,
    base_url: config.base_url,
    model: config.model,
    api_protocol:
      protocol === "chat_completions" || protocol === "responses" || protocol === "gemini" || protocol === "auto"
        ? protocol
        : "auto",
    enable_auto_publish: config.enable_auto_publish === true,
    max_news_count: typeof config.max_news_count === "number" ? config.max_news_count : 20,
    ai_configured: config.ai_configured,
    wechat_configured: config.wechat_configured,
  }
}

function asProviders(value: unknown): Provider[] {
  if (!isRecord(value) || !Array.isArray(value.providers)) return []
  return value.providers.flatMap((item): Provider[] => {
    if (!isRecord(item) || typeof item.provider !== "string" || typeof item.name !== "string") return []
    return [{
      provider: item.provider,
      name: item.name,
      base_url: typeof item.base_url === "string" ? item.base_url : "",
      model: typeof item.model === "string" ? item.model : "",
      configured: item.configured === true,
      is_enabled: item.is_enabled === true,
      is_default: item.is_default === true,
    }]
  })
}

function asImageProviders(value: unknown): ImageProvider[] {
  if (!isRecord(value) || !Array.isArray(value.configs)) return []
  return value.configs.flatMap((item): ImageProvider[] => {
    if (!isRecord(item) || typeof item.id !== "number" || typeof item.provider_type !== "string" || typeof item.name !== "string") return []
    const apiConfig = isRecord(item.api_config) ? item.api_config : {}
    const defaultParams = isRecord(item.default_params) ? item.default_params : {}
    return [{
      id: item.id,
      provider_type: item.provider_type,
      name: item.name,
      is_enabled: item.is_enabled === true,
      is_default: item.is_default === true,
      configured: item.configured === true,
      api_config: apiConfig,
      default_params: defaultParams,
      priority: typeof item.priority === "number" ? item.priority : 0,
    }]
  })
}

function toImageProviderDraft(provider: ImageProvider): ImageProviderDraft {
  const baseUrl = typeof provider.api_config.base_url === "string" ? provider.api_config.base_url : ""
  const model = typeof provider.api_config.model === "string"
    ? provider.api_config.model
    : provider.provider_type === "tongyi_wanxiang"
      ? "wanx2.1-t2i-turbo"
      : ""
  const width = typeof provider.default_params.width === "number" ? String(provider.default_params.width) : "900"
  const height = typeof provider.default_params.height === "number" ? String(provider.default_params.height) : "500"
  const style = typeof provider.default_params.style === "string" ? provider.default_params.style : "professional"
  return {
    name: provider.name,
    base_url: baseUrl,
    model,
    width,
    height,
    style,
    is_enabled: provider.is_enabled,
    is_default: provider.is_default,
    priority: String(provider.priority),
  }
}

function isStockImageProvider(providerType: string): boolean {
  return providerType === "pexels"
}

function isTongyiImageProvider(providerType: string): boolean {
  return providerType === "tongyi_wanxiang"
}

const TONGYI_MODELS = [
  { id: "wanx2.1-t2i-turbo", name: "wanx2.1-t2i-turbo（推荐，更快）" },
  { id: "wanx2.1-t2i-plus", name: "wanx2.1-t2i-plus（更高质量）" },
  { id: "wanx-v1", name: "wanx-v1（旧模型）" },
]

function imageProviderNeedsApiKey(providerType: string): boolean {
  return providerType !== "pollinations"
}

function asModelOptions(value: unknown): ModelOption[] {
  if (!isRecord(value) || value.success !== true || !Array.isArray(value.models)) return []
  return value.models.flatMap((item): ModelOption[] => {
    if (!isRecord(item) || typeof item.id !== "string") return []
    return [{
      id: item.id,
      name: typeof item.name === "string" ? item.name : item.id,
    }]
  })
}

function asWeChatConfig(value: unknown): WeChatConfig | null {
  if (!isRecord(value)) return null
  return {
    configured: value.configured === true,
    app_id: typeof value.app_id === "string" ? value.app_id : "",
    app_id_configured: value.app_id_configured === true,
    app_secret_configured: value.app_secret_configured === true,
    app_id_masked: typeof value.app_id_masked === "string" ? value.app_id_masked : "",
    config_source: typeof value.config_source === "string" ? value.config_source : "unknown",
    draft_writes_enabled: value.draft_writes_enabled === true,
  }
}

function asWeChatDiagnose(value: unknown): WeChatDiagnose | null {
  if (!isRecord(value) || !isRecord(value.access_token)) return null
  return {
    configured: value.configured === true,
    config_source: typeof value.config_source === "string" ? value.config_source : "unknown",
    app_id_masked: typeof value.app_id_masked === "string" ? value.app_id_masked : "",
    access_token: {
      ok: value.access_token.ok === true,
      status_code: typeof value.access_token.status_code === "number" ? value.access_token.status_code : undefined,
      detail: value.access_token.detail,
    },
  }
}

function getResponseMessage(payload: unknown, fallback: string): string {
  if (!isRecord(payload)) return fallback
  const detail = payload.detail
  if (typeof detail === "string") return detail
  if (isRecord(detail)) {
    const message = detail.message ?? detail.error
    if (typeof message === "string") return message
  }
  return typeof payload.message === "string" ? payload.message : fallback
}

export default function SettingsPage() {
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [providers, setProviders] = useState<Provider[]>([])
  const [imageProviders, setImageProviders] = useState<ImageProvider[]>([])
  const [wechatConfig, setWechatConfig] = useState<WeChatConfig | null>(null)
  const [wechatDiagnose, setWechatDiagnose] = useState<WeChatDiagnose | null>(null)
  const [wechatAppId, setWechatAppId] = useState("")
  const [wechatAppSecret, setWechatAppSecret] = useState("")
  const [wechatDraftWritesEnabled, setWechatDraftWritesEnabled] = useState(false)
  const [imageProviderDrafts, setImageProviderDrafts] = useState<Record<number, ImageProviderDraft>>({})
  const [imageProviderKeys, setImageProviderKeys] = useState<Record<number, string>>({})
  const [savingWechat, setSavingWechat] = useState(false)
  const [savingImageProviderId, setSavingImageProviderId] = useState<number | null>(null)
  const [testingImageProviderId, setTestingImageProviderId] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [probing, setProbing] = useState(false)
  const [testing, setTesting] = useState<"test-api" | "test-wechat" | null>(null)
  const [apiKey, setApiKey] = useState("")
  const [apiProtocol, setApiProtocol] = useState<ApiProtocol>("auto")
  const [modelOptions, setModelOptions] = useState<ModelOption[]>([])
  const [message, setMessage] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setMessage(null)
    try {
      const [configResponse, providersResponse, imageResponse, wechatConfigResponse, wechatDiagnoseResponse] = await Promise.all([
        apiFetch(`${API_URL}/api/config/`),
        apiFetch(`${API_URL}/api/config/providers`),
        apiFetch(`${API_URL}/api/image-providers/configs`),
        apiFetch(`${API_URL}/api/wechat/config`),
        apiFetch(`${API_URL}/api/wechat/diagnose`),
      ])
      const configData: unknown = configResponse.ok ? await configResponse.json() : null
      const providersData: unknown = providersResponse.ok ? await providersResponse.json() : null
      const imageData: unknown = imageResponse.ok ? await imageResponse.json() : null
      const wechatConfigData: unknown = wechatConfigResponse.ok ? await wechatConfigResponse.json() : null
      const wechatDiagnoseData: unknown = wechatDiagnoseResponse.ok ? await wechatDiagnoseResponse.json() : null
      const nextImageProviders = asImageProviders(imageData)
      const nextWechatConfig = asWeChatConfig(wechatConfigData)
      const nextConfig = asConfig(configData)
      setConfig(nextConfig)
      if (nextConfig?.api_protocol) setApiProtocol(nextConfig.api_protocol)
      setProviders(asProviders(providersData))
      setImageProviders(nextImageProviders)
      setImageProviderDrafts(Object.fromEntries(nextImageProviders.map((provider) => [provider.id, toImageProviderDraft(provider)])))
      setImageProviderKeys({})
      setWechatConfig(nextWechatConfig)
      setWechatDiagnose(asWeChatDiagnose(wechatDiagnoseData))
      if (nextWechatConfig) {
        setWechatAppId(nextWechatConfig.app_id)
        setWechatDraftWritesEnabled(nextWechatConfig.draft_writes_enabled)
        setWechatAppSecret("")
      }
      if (!configResponse.ok || !wechatConfigResponse.ok || !wechatDiagnoseResponse.ok) setMessage("无法完整读取配置状态，请检查管理员会话和服务状态。")
    } catch {
      setMessage("无法连接到服务，请检查部署状态。")
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void load() }, [])

  const save = async () => {
    if (!config) return
    setSaving(true)
    setMessage(null)
    try {
      const response = await apiFetch(`${API_URL}/api/config/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ai_provider: config.ai_provider,
          base_url: config.base_url,
          model: config.model,
          api_protocol: apiProtocol,
          enable_auto_publish: config.enable_auto_publish,
          max_news_count: config.max_news_count,
        }),
      })
      if (!response.ok) throw new Error()
      setMessage(apiKey.trim() ? "非敏感偏好已保存；API Key 请通过“测试 AI 连接”成功后加密入库。" : "非敏感偏好已保存。")
      await load()
    } catch {
      setMessage("保存失败，请稍后重试。")
    } finally {
      setSaving(false)
    }
  }

  const saveWeChatConfig = async () => {
    const appId = wechatAppId.trim()
    const appSecret = wechatAppSecret.trim()
    if (!appId) {
      setMessage("请填写微信公众号 AppID。")
      return
    }
    if (!appSecret && !wechatConfig?.app_secret_configured) {
      setMessage("请填写微信公众号 AppSecret。")
      return
    }

    setSavingWechat(true)
    setMessage(null)
    try {
      const response = await apiFetch(`${API_URL}/api/wechat/config`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          app_id: appId,
          app_secret: appSecret || undefined,
          draft_writes_enabled: wechatDraftWritesEnabled,
        }),
      })
      const result: unknown = await response.json().catch(() => null)
      if (!response.ok) throw new Error(getResponseMessage(result, "微信公众号配置保存失败。"))
      setWechatAppSecret("")
      await load()
      setMessage("微信公众号配置已加密保存，并已刷新连接诊断。")
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "微信公众号配置保存失败。")
    } finally {
      setSavingWechat(false)
    }
  }

  const updateImageProviderDraft = (id: number, patch: Partial<ImageProviderDraft>) => {
    setImageProviderDrafts((current) => ({
      ...current,
      [id]: { ...current[id], ...patch },
    }))
  }

  const saveImageProvider = async (provider: ImageProvider, clearApiKey = false): Promise<boolean> => {
    const draft = imageProviderDrafts[provider.id]
    if (!draft) return false
    const width = Number.parseInt(draft.width, 10)
    const height = Number.parseInt(draft.height, 10)
    const priority = Number.parseInt(draft.priority, 10)
    if (!draft.name.trim() || !Number.isFinite(width) || !Number.isFinite(height) || !Number.isFinite(priority)) {
      setMessage("请完整填写图片渠道名称、尺寸和优先级。")
      return false
    }

    setSavingImageProviderId(provider.id)
    setMessage(null)
    try {
      const apiKeyValue = clearApiKey ? "" : (imageProviderKeys[provider.id] || "").trim()
      const stockImage = isStockImageProvider(provider.provider_type)
      const tongyiImage = isTongyiImageProvider(provider.provider_type)
      const apiConfig = stockImage
        ? { ...provider.api_config }
        : tongyiImage
          ? {
              ...provider.api_config,
              base_url: "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis",
              model: TONGYI_MODELS.some((item) => item.id === draft.model.trim()) ? draft.model.trim() : "wanx2.1-t2i-turbo",
            }
        : {
            ...provider.api_config,
            base_url: draft.base_url.trim() || undefined,
            model: draft.model.trim() || undefined,
          }
      const body: Record<string, unknown> = {
        name: draft.name.trim(),
        api_config: apiConfig,
        default_params: {
          ...provider.default_params,
          width,
          height,
          style: draft.style.trim() || "professional",
        },
        is_enabled: draft.is_enabled || (!clearApiKey && Boolean(apiKeyValue) && (stockImage || tongyiImage)),
        is_default: draft.is_default,
        priority,
      }
      if (clearApiKey || apiKeyValue) body.api_key = apiKeyValue

      const response = await apiFetch(`${API_URL}/api/image-providers/configs/${provider.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      })
      const result: unknown = await response.json().catch(() => null)
      if (!response.ok) throw new Error(getResponseMessage(result, "图片渠道保存失败。"))
      await load()
      setMessage(clearApiKey ? `${provider.name} 的 API Key 已清除。` : `${provider.name} 配置已保存。`)
      return true
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "图片渠道保存失败。")
      return false
    } finally {
      setSavingImageProviderId(null)
    }
  }

  const testImageProvider = async (provider: ImageProvider) => {
    const pendingKey = (imageProviderKeys[provider.id] || "").trim()
    setTestingImageProviderId(provider.id)
    setMessage(null)
    try {
      if (pendingKey) {
        const saved = await saveImageProvider(provider)
        if (!saved) return
      }
      const response = await apiFetch(`${API_URL}/api/image-providers/configs/${provider.id}/test`, { method: "POST" })
      const result: unknown = await response.json().catch(() => null)
      if (!response.ok || !isRecord(result) || result.success !== true) {
        throw new Error(getResponseMessage(result, "图片渠道测试失败。"))
      }
      await load()
      setMessage(`${provider.name} 测试成功：已按官方 Search API 拉取一张样图。`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "图片渠道测试失败。")
    } finally {
      setTestingImageProviderId(null)
    }
  }

  const probeModels = async () => {
    if (!config) return
    const baseUrl = config.base_url.trim()
    const key = apiKey.trim()
    if (!baseUrl) {
      setMessage("请先填写 Base URL，再获取模型列表。")
      return
    }
    if (!key && !config.ai_configured) {
      setMessage("请先填写 API Key，或先完成一次连接测试以加密保存密钥。")
      return
    }

    setProbing(true)
    setMessage(null)
    try {
      const response = await apiFetch(`${API_URL}/api/config/models/probe`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ai_provider: config.ai_provider,
          base_url: baseUrl,
          api_key: key || undefined,
        }),
      })
      const result: unknown = await response.json().catch(() => null)
      if (!response.ok) throw new Error(getResponseMessage(result, "模型列表获取失败。"))
      const options = asModelOptions(result)
      if (options.length === 0) throw new Error("服务未返回可识别的模型列表。")
      setModelOptions(options)
      const hasCurrentModel = options.some((option) => option.id === config.model)
      if (!hasCurrentModel) setConfig({ ...config, model: options[0].id })
      setMessage(`已获取 ${options.length} 个模型，可选择后保存。`)
    } catch (error) {
      setModelOptions([])
      setMessage(error instanceof Error ? error.message : "模型列表获取失败，请检查 Base URL、API Key 和网络。")
    } finally {
      setProbing(false)
    }
  }

  const testConnection = async (endpoint: "test-api" | "test-wechat") => {
    if (!config) return
    setTesting(endpoint)
    setMessage(null)
    try {
      const body = endpoint === "test-api"
        ? JSON.stringify({
          ai_provider: config.ai_provider,
          base_url: config.base_url,
          model: config.model,
          api_key: apiKey.trim() || undefined,
          api_protocol: apiProtocol,
        })
        : undefined
      const response = await apiFetch(`${API_URL}/api/config/${endpoint}`, {
        method: "POST",
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body,
      })
      const result: unknown = await response.json().catch(() => null)
      if (!response.ok || !isRecord(result) || result.success !== true) throw new Error(getResponseMessage(result, "连接测试失败。"))
      if (endpoint === "test-wechat") {
        const diagnoseResponse = await apiFetch(`${API_URL}/api/wechat/diagnose`)
        const diagnoseData: unknown = diagnoseResponse.ok ? await diagnoseResponse.json() : null
        setWechatDiagnose(asWeChatDiagnose(diagnoseData))
      }
      if (endpoint === "test-api") {
        const credentialSaved = result.credential_saved === true
        const configurationSaved = result.configuration_saved === true
        if (credentialSaved) setApiKey("")
        await load()
        setMessage(
          credentialSaved
            ? "AI 连接测试成功，API Key 已加密保存，后续写作将使用当前提供商与模型。"
            : configurationSaved
              ? "AI 连接测试成功，当前提供商与模型已设为默认；未填写新 Key 时继续使用已保存密钥。"
              : "AI 连接测试成功。",
        )
      } else {
        setMessage("微信连接测试成功，诊断状态已刷新。")
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "连接测试失败；请检查当前页面配置、网络及服务商状态。")
    } finally {
      setTesting(null)
    }
  }

  const selectedProvider = providers.find((provider) => provider.provider === config?.ai_provider)
  const aiCredentialsReady = config?.ai_configured === true
  const wechatCredentialsReady = wechatConfig?.configured === true
  const wechatConnectionReady = wechatDiagnose?.access_token.ok === true
  const wechatStatusLabel = !wechatConfig
    ? "状态未知"
    : !wechatCredentialsReady
      ? "凭据未完整配置"
      : !wechatDiagnose
        ? "等待验证"
        : wechatConnectionReady
          ? "连接正常"
          : "连接失败"
  const wechatDetailMessage = (() => {
    const detail = wechatDiagnose?.access_token.detail
    return isRecord(detail) && typeof detail.message === "string" ? detail.message : ""
  })()

  return (
    <main className="min-h-screen bg-slate-50 p-6 md:p-8">
      <div className="mx-auto max-w-5xl space-y-6">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">系统设置</h1>
            <p className="mt-1 text-sm text-slate-600">管理 AI 服务偏好，使用页面当前输入完成模型获取和连接测试。</p>
          </div>
          <button onClick={() => void load()} disabled={loading} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /> 刷新状态
          </button>
        </header>

        <section className="rounded-2xl border border-emerald-200 bg-emerald-50 p-5 text-emerald-950">
          <div className="flex gap-3">
            <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0" />
            <div>
              <h2 className="font-semibold">凭据安全边界</h2>
              <p className="mt-1 text-sm">AI API Key 在连接测试成功后会由后端加密保存，刷新页面不会回显明文；模型探测和写作会复用已保存密钥。微信 AppSecret 与图片服务 API Key 同样加密保存。</p>
            </div>
          </div>
        </section>

        {message && <p className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-700">{message}</p>}

        {loading || !config ? (
          <div className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-white p-6 text-slate-600"><Loader2 className="h-5 w-5 animate-spin" /> 正在读取设置…</div>
        ) : (
          <>
            <section className="rounded-2xl border border-slate-200 bg-white p-6">
              <h2 className="text-lg font-semibold text-slate-900">服务状态</h2>
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-3">
                  <span className="font-medium text-slate-800">AI 服务</span>
                  <span className={`inline-flex items-center gap-1 text-sm ${aiCredentialsReady ? "text-blue-700" : "text-amber-700"}`}>
                    {aiCredentialsReady ? <CheckCircle className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
                    {aiCredentialsReady ? "密钥已配置，可直接测试/写作" : "未检测到 AI 密钥"}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-3">
                  <span className="font-medium text-slate-800">微信公众号草稿</span>
                  <span className={`inline-flex items-center gap-1 text-sm ${wechatConnectionReady ? "text-emerald-700" : "text-amber-700"}`}>
                    {wechatConnectionReady ? <CheckCircle className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
                    {wechatStatusLabel}
                  </span>
                </div>
              </div>
              <div className="mt-4 flex flex-wrap gap-3">
                <button onClick={() => void testConnection("test-api")} disabled={testing === "test-api"} className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-60">
                  {testing === "test-api" && <Loader2 className="h-4 w-4 animate-spin" />} 测试 AI 连接
                </button>
                <button onClick={() => void testConnection("test-wechat")} disabled={testing === "test-wechat"} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60">
                  {testing === "test-wechat" && <Loader2 className="h-4 w-4 animate-spin" />} 测试微信连接
                </button>
              </div>
            </section>

            <section className="rounded-2xl border border-slate-200 bg-white p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900">微信公众号配置</h2>
                  <p className="mt-1 text-sm text-slate-600">以下状态来自后端部署配置与微信 access_token 实际诊断，不展示 AppSecret 明文。</p>
                </div>
                <span className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm ${wechatConnectionReady ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
                  {wechatConnectionReady ? <CheckCircle className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
                  {wechatStatusLabel}
                </span>
              </div>
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <label className="text-sm font-medium text-slate-700">AppID
                  <input
                    value={wechatAppId}
                    onChange={(event) => setWechatAppId(event.target.value)}
                    placeholder="wx..."
                    className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 placeholder:text-slate-400"
                  />
                </label>
                <label className="text-sm font-medium text-slate-700">AppSecret
                  <input
                    type="password"
                    autoComplete="off"
                    value={wechatAppSecret}
                    onChange={(event) => setWechatAppSecret(event.target.value)}
                    placeholder={wechatConfig?.app_secret_configured ? "已配置；留空表示保留原值" : "填写 AppSecret"}
                    className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 placeholder:text-slate-400"
                  />
                </label>
                <label className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 px-3 py-3 md:col-span-2">
                  <span>
                    <span className="block text-sm font-medium text-slate-800">允许创建微信草稿</span>
                    <span className="mt-0.5 block text-xs text-slate-500">只允许写入草稿箱，不会自动正式群发。</span>
                  </span>
                  <input
                    type="checkbox"
                    checked={wechatDraftWritesEnabled}
                    onChange={(event) => setWechatDraftWritesEnabled(event.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 text-blue-600"
                  />
                </label>
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button onClick={() => void saveWeChatConfig()} disabled={savingWechat} className="inline-flex items-center gap-2 rounded-lg bg-night px-4 py-2 text-sm font-medium text-white hover:bg-night/90 disabled:opacity-60">
                  {savingWechat ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} 保存微信配置
                </button>
                <span className="text-xs text-slate-500">
                  当前来源：{wechatConfig?.config_source === "database" ? "页面加密配置" : wechatConfig?.config_source === "env" ? "部署环境变量" : "未配置"}
                  {wechatConfig?.app_id_masked ? ` · ${wechatConfig.app_id_masked}` : ""}
                </span>
              </div>
              <div className={`mt-4 rounded-lg border px-4 py-3 text-sm ${wechatConnectionReady ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800"}`}>
                <p className="font-medium">access_token 验证：{wechatConnectionReady ? "成功" : "失败"}</p>
                <p className="mt-1">{wechatDetailMessage || (wechatConnectionReady ? "后端已从微信接口获取有效 access_token。" : "请检查 AppID、AppSecret、网络与微信公众平台 IP 白名单。")}</p>
                {wechatDiagnose?.access_token.status_code && <p className="mt-1 text-xs">诊断状态码：{wechatDiagnose.access_token.status_code}</p>}
              </div>
            </section>

            <section className="rounded-2xl border border-slate-200 bg-white p-6">
              <h2 className="text-lg font-semibold text-slate-900">文章生成偏好</h2>
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <label className="text-sm font-medium text-slate-700">默认 AI 提供商
                  <select value={config.ai_provider} onChange={(event) => {
                    const provider = providers.find((item) => item.provider === event.target.value)
                    setModelOptions([])
                    setConfig({ ...config, ai_provider: event.target.value, base_url: provider?.base_url ?? config.base_url, model: provider?.model ?? config.model })
                  }} className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900">
                    {providers.map((provider) => <option key={provider.provider} value={provider.provider}>{provider.name}{provider.configured ? "（已配置）" : "（未配置）"}</option>)}
                  </select>
                </label>
                <label className="text-sm font-medium text-slate-700">API Key
                  <input type="password" autoComplete="off" value={apiKey} onChange={(event) => setApiKey(event.target.value)} className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900" placeholder={config.ai_configured ? "已加密保存；留空表示继续使用已保存密钥" : "填写服务商 API Key"} />
                </label>
                <label className="text-sm font-medium text-slate-700 md:col-span-2">Base URL
                  <div className="mt-1 flex flex-col gap-2 sm:flex-row">
                    <input value={config.base_url} onChange={(event) => {
                      setModelOptions([])
                      setConfig({ ...config, base_url: event.target.value })
                    }} className="block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900" />
                    <button type="button" onClick={() => void probeModels()} disabled={probing} className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60 sm:w-32">
                      {probing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />} 获取模型
                    </button>
                  </div>
                </label>
                <label className="text-sm font-medium text-slate-700">接口协议
                  <select value={apiProtocol} onChange={(event) => setApiProtocol(event.target.value as ApiProtocol)} className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900">
                    <option value="auto">自动检测（推荐）</option>
                    <option value="chat_completions">Chat Completions</option>
                    <option value="responses">Responses API</option>
                    <option value="gemini">Gemini GenerateContent</option>
                  </select>
                </label>
                <label className="text-sm font-medium text-slate-700">模型
                  <input value={config.model} onChange={(event) => setConfig({ ...config, model: event.target.value })} className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900" placeholder="手动填写模型 ID" />
                </label>
                <label className="text-sm font-medium text-slate-700 md:col-span-2">从获取结果选择
                  <select value={modelOptions.some((option) => option.id === config.model) ? config.model : ""} onChange={(event) => event.target.value && setConfig({ ...config, model: event.target.value })} disabled={modelOptions.length === 0} className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 disabled:bg-slate-100 disabled:text-slate-500">
                    <option value="">{modelOptions.length === 0 ? "暂无模型，请先获取" : "选择模型"}</option>
                    {modelOptions.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
                  </select>
                </label>
              </div>
              {selectedProvider && !selectedProvider.configured && <p className="mt-3 text-sm text-amber-700">当前提供商尚未配置 API Key。填写后请点“测试 AI 连接”，成功后会加密入库并用于后续写作。</p>}
              {selectedProvider?.configured && <p className="mt-3 text-sm text-emerald-700">当前提供商密钥已配置。可直接获取模型、测试连接或进入热点页写作；无需每次重新输入。</p>}
              <button onClick={() => void save()} disabled={saving} className="mt-5 inline-flex items-center gap-2 rounded-lg bg-night px-4 py-2 text-sm font-medium text-white hover:bg-night/90 disabled:opacity-60">
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} 保存非敏感偏好
              </button>
            </section>

            <section className="rounded-2xl border border-slate-200 bg-white p-6">
              <h2 className="text-lg font-semibold text-slate-900">图片生成提供商</h2>
              <p className="mt-1 text-sm text-slate-600">默认链路：Pollinations 主图源，Pexels 次级图库，通义万相第三。Pexels / 通义只需 API Key，调用地址由系统固定。新密钥会加密保存，刷新后只显示是否已配置。</p>
              <div className="mt-4 space-y-4">
                {imageProviders.length === 0 ? <p className="text-sm text-slate-500">尚无图片提供商配置。</p> : imageProviders.map((provider) => {
                  const draft = imageProviderDrafts[provider.id]
                  if (!draft) return null
                  const keyNotRequired = !imageProviderNeedsApiKey(provider.provider_type)
                  const stockImage = isStockImageProvider(provider.provider_type)
                  const tongyiImage = isTongyiImageProvider(provider.provider_type)
                  const pendingKey = Boolean((imageProviderKeys[provider.id] || "").trim())
                  const isSavingProvider = savingImageProviderId === provider.id
                  const isTestingProvider = testingImageProviderId === provider.id
                  return (
                    <article key={provider.id} className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <h3 className="font-semibold text-slate-900">{provider.name}</h3>
                          <p className="mt-0.5 text-xs text-slate-500">{provider.provider_type}</p>
                        </div>
                        <span className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium ${provider.configured ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-700"}`}>
                          <KeyRound className="h-3.5 w-3.5" />
                          {keyNotRequired ? "无需密钥" : provider.configured ? "密钥已配置" : "密钥未配置"}
                        </span>
                      </div>

                      {stockImage && (
                        <p className="mt-3 rounded-lg bg-white px-3 py-2 text-xs leading-5 text-slate-600">
                          固定调用 <code className="rounded bg-slate-100 px-1">GET https://api.pexels.com/v1/search</code>
                          ，请求头 <code className="rounded bg-slate-100 px-1">Authorization: API_KEY</code>
                          。不要填 Base URL / 模型 / Bearer，也不要把文档页 URL 填进 Key。
                        </p>
                      )}
                      {tongyiImage && (
                        <p className="mt-3 rounded-lg bg-white px-3 py-2 text-xs leading-5 text-slate-600">
                          固定调用 <code className="rounded bg-slate-100 px-1">POST https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis</code>
                          ，请求头 <code className="rounded bg-slate-100 px-1">Authorization: Bearer API_KEY</code>
                          ，再轮询 <code className="rounded bg-slate-100 px-1">GET /api/v1/tasks/&#123;task_id&#125;</code>
                          。Key 来自阿里云百炼/DashScope，不要填文档 URL。
                        </p>
                      )}

                      <div className="mt-4 grid gap-3 md:grid-cols-2">
                        <label className="text-sm font-medium text-slate-700">名称
                          <input value={draft.name} onChange={(event) => updateImageProviderDraft(provider.id, { name: event.target.value })} className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900" />
                        </label>
                        <label className="text-sm font-medium text-slate-700">优先级
                          <input type="number" value={draft.priority} onChange={(event) => updateImageProviderDraft(provider.id, { priority: event.target.value })} className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900" />
                        </label>
                        {!stockImage && !tongyiImage && (
                          <>
                            <label className="text-sm font-medium text-slate-700 md:col-span-2">Base URL
                              <input value={draft.base_url} onChange={(event) => updateImageProviderDraft(provider.id, { base_url: event.target.value })} placeholder="由服务商提供的 API 地址" className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 placeholder:text-slate-400" />
                            </label>
                            <label className="text-sm font-medium text-slate-700">模型
                              <input value={draft.model} onChange={(event) => updateImageProviderDraft(provider.id, { model: event.target.value })} placeholder="模型 ID" className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 placeholder:text-slate-400" />
                            </label>
                          </>
                        )}
                        {tongyiImage && (
                          <label className="text-sm font-medium text-slate-700 md:col-span-2">模型
                            <select value={TONGYI_MODELS.some((item) => item.id === draft.model) ? draft.model : "wanx2.1-t2i-turbo"} onChange={(event) => updateImageProviderDraft(provider.id, { model: event.target.value })} className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900">
                              {TONGYI_MODELS.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                            </select>
                          </label>
                        )}
                        <label className={`text-sm font-medium text-slate-700 ${stockImage || tongyiImage ? "md:col-span-2" : ""}`}>API Key
                          <input type="password" autoComplete="off" disabled={keyNotRequired} value={imageProviderKeys[provider.id] || ""} onChange={(event) => setImageProviderKeys((current) => ({ ...current, [provider.id]: event.target.value }))} placeholder={keyNotRequired ? "该渠道无需 API Key" : provider.configured ? "留空保留已保存密钥" : stockImage ? "只填 Pexels API Key，不要填 URL" : tongyiImage ? "只填 DashScope API Key，不要填 URL" : "填写服务商 API Key"} className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 placeholder:text-slate-400 disabled:bg-slate-100" />
                        </label>
                        <label className="text-sm font-medium text-slate-700">宽度
                          <input type="number" min="100" value={draft.width} onChange={(event) => updateImageProviderDraft(provider.id, { width: event.target.value })} className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900" />
                        </label>
                        <label className="text-sm font-medium text-slate-700">高度
                          <input type="number" min="100" value={draft.height} onChange={(event) => updateImageProviderDraft(provider.id, { height: event.target.value })} className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900" />
                        </label>
                        <label className="text-sm font-medium text-slate-700 md:col-span-2">风格
                          <input value={draft.style} onChange={(event) => updateImageProviderDraft(provider.id, { style: event.target.value })} placeholder="professional" className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 placeholder:text-slate-400" />
                        </label>
                      </div>

                      <div className="mt-4 flex flex-wrap items-center gap-4">
                        <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                          <input type="checkbox" checked={draft.is_enabled} onChange={(event) => updateImageProviderDraft(provider.id, { is_enabled: event.target.checked })} className="h-4 w-4 rounded border-slate-300 text-blue-600" /> 已启用
                        </label>
                        <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                          <input type="checkbox" checked={draft.is_default} onChange={(event) => updateImageProviderDraft(provider.id, { is_default: event.target.checked })} className="h-4 w-4 rounded border-slate-300 text-blue-600" /> 默认渠道
                        </label>
                      </div>

                      <div className="mt-4 flex flex-wrap gap-2">
                        <button onClick={() => void saveImageProvider(provider)} disabled={isSavingProvider || isTestingProvider} className="inline-flex items-center gap-2 rounded-lg bg-night px-3 py-2 text-sm font-medium text-white hover:bg-night/90 disabled:opacity-60">
                          {isSavingProvider ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} 保存
                        </button>
                        <button onClick={() => void testImageProvider(provider)} disabled={isSavingProvider || isTestingProvider || (!provider.configured && !keyNotRequired && !pendingKey)} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60">
                          {isTestingProvider ? <Loader2 className="h-4 w-4 animate-spin" /> : <TestTube2 className="h-4 w-4" />} 测试连接
                        </button>
                        {!keyNotRequired && provider.configured && (
                          <button onClick={() => void saveImageProvider(provider, true)} disabled={isSavingProvider || isTestingProvider} className="rounded-lg px-3 py-2 text-sm font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-60">清除 API Key</button>
                        )}
                      </div>
                    </article>
                  )
                })}
              </div>
            </section>
          </>
        )}
      </div>
    </main>
  )
}
