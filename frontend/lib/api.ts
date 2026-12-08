// 前端统一 API 入口：页面和组件应优先复用这里的请求封装与端点定义。
import { reportClientError } from '@/lib/client-error-reporter'

// 所有浏览器请求保持同源，由 Next.js 反向代理到部署内网后端。
export const API_URL = process.env.NEXT_PUBLIC_API_URL || '/backend-api'
export const ADMIN_SESSION_EXPIRED_EVENT = 'admin-session-expired'

export type AdminSession = {
  username: string
  expiresAt: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function getErrorMessage(payload: unknown, fallback: string): string {
  if (!isRecord(payload)) {
    return fallback
  }

  const detail = payload.detail
  if (isRecord(detail)) {
    const message = detail.message ?? detail.error
    return typeof message === 'string' ? message : JSON.stringify(detail)
  }
  if (typeof detail === 'string') {
    return detail
  }
  return typeof payload.message === 'string' ? payload.message : fallback
}

async function responseError(response: Response): Promise<Error> {
  const payload: unknown = await response.json().catch(() => undefined)
  return new Error(getErrorMessage(payload, `HTTP ${response.status}`))
}

function parseAdminSession(payload: unknown): AdminSession {
  if (!isRecord(payload) || typeof payload.username !== 'string' || typeof payload.expiresAt !== 'string') {
    throw new Error('管理员会话响应无效')
  }
  return { username: payload.username, expiresAt: payload.expiresAt }
}

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(input, {
    ...init,
    credentials: 'include',
    headers: {
      ...init.headers,
    },
  })

  if (response.status === 401 && typeof window !== 'undefined') {
    window.dispatchEvent(new Event(ADMIN_SESSION_EXPIRED_EVENT))
    if (window.location.pathname !== '/login') {
      window.location.assign('/login')
    }
  }

  return response
}

export async function loginAdmin(username: string, password: string): Promise<AdminSession> {
  const response = await apiFetch(`${API_URL}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!response.ok) {
    throw await responseError(response)
  }
  return parseAdminSession(await response.json())
}

export async function getAdminSession(): Promise<AdminSession> {
  const response = await apiFetch(`${API_URL}/api/auth/session`)
  if (!response.ok) {
    throw await responseError(response)
  }
  return parseAdminSession(await response.json())
}

export async function logoutAdmin(): Promise<void> {
  const response = await apiFetch(`${API_URL}/api/auth/logout`, { method: 'POST' })
  if (!response.ok && response.status !== 401) {
    throw await responseError(response)
  }
}

// API 端点
export const API_ENDPOINTS = {
  articles: `${API_URL}/api/articles`,
  news: `${API_URL}/api/news`,
  hotspots: `${API_URL}/api/hotspots`,
  // newsHotspots 已废弃：主列表请用 hotspots（GET /api/hotspots）
  aiAutoGenerate: `${API_URL}/api/ai/auto-generate`,
  generateOutlines: `${API_URL}/api/articles/generate-outlines`,
  tasks: `${API_URL}/api/tasks`,
  config: `${API_URL}/api/config`,
  health: `${API_URL}/api/health`,
  unifiedAI: `${API_URL}/api/ai`,
  wechat: `${API_URL}/api/wechat`,
  templates: `${API_URL}/api/templates`,
  batch: `${API_URL}/api/batch`,
  creative: `${API_URL}/api/creative`,
  seo: `${API_URL}/api/seo`,
  // 多AI提供商配置管理
  providers: `${API_URL}/api/config/providers`,
  providersConfigured: `${API_URL}/api/config/providers/configured`,
  providersRecommended: `${API_URL}/api/config/providers/recommended`,
  providersStatus: `${API_URL}/api/config/providers/status/overview`,
  configReadiness: `${API_URL}/api/config/readiness`,
  ai: `${API_URL}/api/ai`,
  // RSS源管理
  rssSources: `${API_URL}/api/rss-sources`,
  // 公众号排版预览
  preview: `${API_URL}/api/preview`,
  // 演示模式（试用即价值，无需登录）
  demo: `${API_URL}/api/demo`,
}

// 通用请求封装
export async function fetchAPI(endpoint: string, options: RequestInit = {}) {
  const defaultOptions: RequestInit = {
    headers: {
      'Content-Type': 'application/json',
    },
  }

  let response: Response
  try {
    response = await apiFetch(endpoint, {
      ...defaultOptions,
      ...options,
      headers: {
        ...defaultOptions.headers,
        ...options.headers,
      },
    })
  } catch (error) {
    const message =
      error instanceof Error && /fetch|network|failed|ECONNRESET|aborted/i.test(error.message)
        ? '无法连接后端或请求被中断（常见于后端热重载、代理超时）。请确认后端仍在运行后重试。'
        : error instanceof Error
          ? error.message
          : '网络请求失败'
    void reportClientError({
      level: 'warning',
      source: 'fetchAPI',
      component: 'frontend/lib/api.ts',
      message,
      context: {
        endpoint,
        method: options.method || 'GET',
        status: 0,
      },
    })
    throw new Error(message)
  }

  if (!response.ok) {
    const error = await responseError(response)
    void reportClientError({
      level: 'warning',
      source: 'fetchAPI',
      component: 'frontend/lib/api.ts',
      message: error.message,
      context: {
        endpoint,
        method: options.method || 'GET',
        status: response.status,
      },
    })
    throw error
  }

  return response.json()
}

// API 请求封装（别名）
export async function apiRequest(endpoint: string, options: RequestInit = {}) {
  return fetchAPI(endpoint, options)
}

// ==================== AI写作相关API ====================

export interface AIRuntimeConfig {
  provider?: string
  model?: string
}

export interface AIModelOption {
  id: string
  name?: string
}

function runtimeConfigPayload(config?: AIRuntimeConfig) {
  const provider = config?.provider?.trim()
  const model = config?.model?.trim()
  return {
    ...(provider ? { ai_provider: provider } : {}),
    ...(model ? { model } : {}),
  }
}

export async function probeAIModels(baseUrl: string, apiKey: string, aiProvider?: string) {
  return fetchAPI(`${API_ENDPOINTS.config}/models/probe`, {
    method: 'POST',
    body: JSON.stringify({
      ai_provider: aiProvider,
      base_url: baseUrl,
      api_key: apiKey || undefined,
    }),
  }) as Promise<{ success: boolean; base_url: string; models: AIModelOption[]; total: number }>
}

/**
 * 生成文章标题
 * @param topic 文章主题
 * @param count 生成数量
 * @param model 使用的模型
 */
export async function generateTitles(topic: string, count: number = 5, model?: string, runtimeConfig?: AIRuntimeConfig) {
  return fetchAPI(`${API_ENDPOINTS.ai}/generate-titles`, {
    method: 'POST',
    body: JSON.stringify({ topic, count, model, ...runtimeConfigPayload(runtimeConfig) }),
  })
}

/**
 * 生成文章内容
 * @param topic 文章主题
 * @param title 文章标题
 * @param style 写作风格
 * @param length 文章长度
 * @param model 使用的模型
 */
export async function generateContent(
  topic: string,
  title: string,
  style: string = 'professional',
  length: string = 'medium',
  model?: string,
  runtimeConfig?: AIRuntimeConfig,
  context?: { audience?: string; goal?: string; source_material?: string; source_url?: string }
) {
  return fetchAPI(`${API_ENDPOINTS.ai}/generate-content`, {
    method: 'POST',
    body: JSON.stringify({ topic, title, style, length, model, ...context, ...runtimeConfigPayload(runtimeConfig) }),
  })
}

/**
 * 标题智能评分
 * @param title 标题
 * @param topic 主题（可选）
 * @param model 模型（可选）
 */
export async function scoreTitle(
  title: string,
  topic?: string,
  model?: string,
  runtimeConfig?: AIRuntimeConfig,
) {
  return fetchAPI(`${API_ENDPOINTS.ai}/score-title`, {
    method: 'POST',
    body: JSON.stringify({ title, topic, model, ...runtimeConfigPayload(runtimeConfig) }),
  })
}

/**
 * 敏感词检测
 * @param content 正文内容
 */
export async function checkSensitiveContent(content: string) {
  return fetchAPI(`${API_ENDPOINTS.ai}/advanced/check-sensitive`, {
    method: 'POST',
    body: JSON.stringify({ content }),
  })
}

export async function checkArticleQuality(data: {
  title: string
  summary?: string
  content: string
  source_url?: string
}): Promise<ArticleQualityReport> {
  return fetchAPI(`${API_ENDPOINTS.articles}/quality/check`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/**
 * 创建文章
 * @param data 文章数据
 */
export async function createArticle(data: {
  title: string
  content: string
  summary?: string
  source_topic?: string
  source_url?: string
  tags?: string[]
  generate_cover_image?: boolean
  image_provider?: string
  image_style?: string
  gzh_theme?: string
}) {
  return fetchAPI(API_ENDPOINTS.articles, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/**
 * 更新文章
 * @param articleId 文章ID
 * @param data 更新数据
 * 注意：status / quality_check_* / wechat_draft_id 为服务端字段，勿从浏览器提交
 */
export async function updateArticle(articleId: number, data: Partial<{
  title: string
  content: string
  summary: string
  source_topic?: string
  source_url?: string
  tags: string[]
  cover_image_url?: string
  regenerate_cover_image?: boolean
  image_provider?: string
  image_style?: string
  gzh_theme?: string
}>) {
  return fetchAPI(`${API_ENDPOINTS.articles}/${articleId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

/**
 * 重新生成文章封面图
 * @param articleId 文章ID
 * @param style 图片风格
 * @param provider 图片提供商
 */
export async function regenerateArticleCover(
  articleId: number,
  style: string = 'professional',
  provider: string = 'dalle'
) {
  return fetchAPI(`${API_ENDPOINTS.articles}/${articleId}`, {
    method: 'PUT',
    body: JSON.stringify({
      regenerate_cover_image: true,
      image_style: style,
      image_provider: provider
    }),
  })
}

/**
 * 获取单篇文章详情
 * @param articleId 文章ID
 */
export async function getArticle(articleId: number) {
  return fetchAPI(`${API_ENDPOINTS.articles}/${articleId}`)
}

/**
 * 批量生成文章配图（封面+段落图）
 * @param articleId 文章ID
 * @param data 配图参数
 */
export async function generateArticleImages(
  articleId: number,
  data?: {
    style?: string
    max_images?: number
    language?: string
    auto_insert?: boolean
    provider?: string
  }
) {
  return fetchAPI(`${API_ENDPOINTS.articles}/${articleId}/images/generate-batch`, {
    method: 'POST',
    body: JSON.stringify({
      style: data?.style || 'professional',
      max_images: data?.max_images ?? 4,
      language: data?.language || 'zh',
      auto_insert: data?.auto_insert ?? true,
      provider: data?.provider,
    }),
  })
}

/**
 * 删除文章
 * @param articleId 文章ID
 */
export async function deleteArticle(articleId: number) {
  return fetchAPI(`${API_ENDPOINTS.articles}/${articleId}`, {
    method: 'DELETE',
  })
}

// ==================== RSS源管理API ====================

/**
 * 获取所有RSS源
 * @param includeInactive 是否包含已禁用的源
 */
export async function getRssSources(includeInactive: boolean = false) {
  return fetchAPI(`${API_ENDPOINTS.rssSources}?include_inactive=${includeInactive}`)
}

/**
 * 创建RSS源
 * @param data RSS源数据
 */
export async function createRssSource(data: {
  name: string
  url: string
  description?: string
  category?: string
}) {
  return fetchAPI(API_ENDPOINTS.rssSources, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

/**
 * 更新RSS源
 * @param sourceId 源ID
 * @param data 更新数据
 */
export async function updateRssSource(
  sourceId: number,
  data: Partial<{
    name: string
    url: string
    description: string
    category: string
    is_active: boolean
  }>
) {
  return fetchAPI(`${API_ENDPOINTS.rssSources}/${sourceId}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

/**
 * 删除RSS源
 * @param sourceId 源ID
 */
export async function deleteRssSource(sourceId: number) {
  return fetchAPI(`${API_ENDPOINTS.rssSources}/${sourceId}`, {
    method: 'DELETE',
  })
}

/**
 * 测试RSS源
 * @param sourceId 源ID
 */
export async function testRssSource(sourceId: number) {
  return fetchAPI(`${API_ENDPOINTS.rssSources}/${sourceId}/test`, {
    method: 'POST',
  })
}

/**
 * 从RSS源抓取新闻
 * @param sourceId 源ID
 * @param limit 抓取数量
 */
export async function fetchFromRssSource(sourceId: number, limit: number = 20) {
  return fetchAPI(`${API_ENDPOINTS.rssSources}/${sourceId}/fetch?limit=${limit}`, {
    method: 'POST',
  })
}

/**
 * 获取RSS源分类列表
 */
export async function getRssSourceCategories() {
  return fetchAPI(`${API_ENDPOINTS.rssSources}/categories`)
}

/**
 * 复制文章
 * @param articleId 文章ID
 */
export async function copyArticle(articleId: number) {
  return fetchAPI(`${API_ENDPOINTS.articles}/${articleId}/copy`, {
    method: 'POST',
  })
}

/**
 * 发布文章到微信草稿箱
 * @param data 发布数据
 */
export async function publishToWechat(data: {
  title: string
  content: string
  digest?: string
  cover_media_id?: string
  cover_image_url?: string
  author?: string
  declared_qualifications?: string[]
  skip_compliance_gate?: boolean
  theme?: string
}) {
  return fetchAPI(`${API_ENDPOINTS.wechat}/publish`, {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export async function publishArticleToWechatDraft(articleId: number, theme?: string) {
  const params = new URLSearchParams()
  if (theme?.trim()) {
    params.set('theme', theme.trim())
  }
  const query = params.toString()
  return fetchAPI(`${API_ENDPOINTS.wechat}/publish-draft/${articleId}${query ? `?${query}` : ''}`, {
    method: 'POST',
  })
}

export interface GzhThemeOption {
  id: string
  name: string
  description: string
  family: string
  recommended?: boolean
  /** 正文关键词下划线 CSS（来自 gzh-design theme-index 规范） */
  underline?: string
  /** 结构化适用题材，用于面板展示与推荐 */
  scenarios?: string
  colors: {
    primary: string
    background: string
    text: string
  }
}

export interface GzhThemeConvertResult {
  html: string
  word_count: number
  theme: string
  validation?: {
    pass: boolean
    issues: string[]
    warnings: string[]
    char_count: number
    image_count: number
  }
}

/** 获取公众号排版主题列表 */
export async function listGzhThemes(): Promise<GzhThemeOption[]> {
  const response = await apiFetch(`${API_ENDPOINTS.preview}/themes`)
  if (!response.ok) {
    throw new Error(`主题列表加载失败（${response.status}）`)
  }
  const data = await response.json()
  return Array.isArray(data) ? data : []
}

/** 使用指定主题将 Markdown/HTML 转为公众号 HTML */
export async function convertWithGzhTheme(
  markdown: string,
  theme = 'default',
  inlineCss = true,
): Promise<GzhThemeConvertResult> {
  const response = await apiFetch(`${API_ENDPOINTS.preview}/convert/theme`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      markdown,
      theme,
      inline_css: inlineCss,
      with_validation: true,
    }),
  })
  if (!response.ok) {
    const detail = await response.text().catch(() => '')
    throw new Error(detail || `主题渲染失败（${response.status}）`)
  }
  return response.json()
}

/**
 * 发布前资质闸门检查
 */
export async function checkPublishCompliance(data: {
  title: string
  content: string
  summary?: string
  declared_qualifications?: string[]
}) {
  return fetchAPI(`${API_ENDPOINTS.wechat}/compliance/check`, {
    method: 'POST',
    body: JSON.stringify(data),
  }) as Promise<{ success: boolean; result: PublishComplianceResult }>
}

// ==================== 演示模式（无需登录） ====================

export interface DemoHotspot {
  id: number
  title: string
  summary: string
  category: string
  source_name: string
  heat_score: number
  heat_trend: 'up' | 'down' | 'flat'
  tags: string[]
}

export interface DemoOverview {
  mode: 'demo'
  title: string
  description: string
  hotspots: DemoHotspot[]
  themes: GzhThemeOption[]
  generation: {
    mode: 'deterministic'
    ai_required: boolean
    note: string
  }
}

export interface DemoGenerateResult {
  hotspot: Pick<DemoHotspot, 'id' | 'title' | 'summary' | 'category' | 'tags'>
  draft: {
    markdown: string
    theme: string
    html: string
  }
  readonly: boolean
  notice: string
}

/** 获取演示模式概览（示例热点 + 主题）。无需登录。 */
export async function getDemoOverview(): Promise<DemoOverview> {
  return fetchAPI(API_ENDPOINTS.demo + '/overview')
}

/** 用示例热点 + 本地模板生成演示草稿并按主题渲染（只读）。无需登录。 */
export async function generateDemoDraft(
  hotspotId: number,
  theme: string,
): Promise<DemoGenerateResult> {
  return fetchAPI(API_ENDPOINTS.demo + '/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ hotspot_id: hotspotId, theme }),
  })
}

// ==================== 类型定义 ====================

export interface TitleResponse {
  title: string
  click_rate: number
}

export interface ArticleQualityReport {
  status: 'pass' | 'warning' | 'blocked'
  score: number
  dimensions: Record<string, number>
  blocking_issues: string[]
  warnings: string[]
  metrics: Record<string, unknown>
}

export interface ContentResponse {
  content: string
  summary: string
  quality_score: number
  quality_report?: ArticleQualityReport
  seo_data?: {
    keywords: string[]
    description: string
  }
}

export interface TitleDemandSignal {
  hit_words: string[]
  bonus: number
  ai_raw_score: number | null
  source: string
  trust_level: string
}

export interface TitleScoreResponse {
  score: number
  click_rate: number
  analysis: string
  dimensions: Record<string, number>
  suggestions: string[]
  demand_signal?: TitleDemandSignal | null
}

export interface SensitiveWordMatch {
  word: string
  replacement: string
  position: number
  context: string
}

export interface SensitiveCheckResponse {
  has_sensitive: boolean
  matches: SensitiveWordMatch[]
  filtered_content: string
  total_count: number
}

export interface PublishComplianceRuleHit {
  rule_key: string
  label: string
  severity: 'block' | 'warning'
  matched_keywords: string[]
  qualification_keys: string[]
  qualification_covered: boolean
  guidance?: string
}

export interface PublishComplianceResult {
  gate_enabled: boolean
  pass_gate: boolean
  block_publish: boolean
  risk_level: 'low' | 'medium' | 'high'
  blocking_issues: string[]
  warnings: string[]
  required_qualifications: string[]
  declared_qualifications: string[]
  triggered_rules: PublishComplianceRuleHit[]
  recommended_actions: string[]
}

export interface ArticleResponse {
  id: number
  title: string
  content: string
  summary?: string
  status: string
  created_at: string
  updated_at?: string
}
