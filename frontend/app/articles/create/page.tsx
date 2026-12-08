'use client'

import { apiFetch } from '@/lib/api'
import { useRouter } from 'next/navigation'

import { useState, useEffect, useRef } from 'react'
import {
  Sparkles, 
  Wand2, 
  RefreshCw, 
  Check, 
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  Save,
  Send,
  ChevronRight,
  ChevronDown,
  Loader2,
  ArrowLeft,
  Image as ImageIcon,
  FileText,
  Type,
  BarChart3,
  PenTool,
  CheckCircle2,
  Trash2,
  Clock3,
  Settings2,
  MoreHorizontal,
  Maximize2,
  Minimize2,
  Columns2,
  Eye,
} from 'lucide-react'
import {
  generateTitles,
  generateContent,
  createArticle,
  updateArticle,
  deleteArticle,
  getArticle,
  generateArticleImages,
  publishArticleToWechatDraft,
  checkPublishCompliance,
  listGzhThemes,
  convertWithGzhTheme,
  type GzhThemeOption,
  scoreTitle,
  checkSensitiveContent,
  checkArticleQuality,
  type ArticleQualityReport,
  type AIRuntimeConfig,
  type PublishComplianceResult,
  type TitleScoreResponse,
  type SensitiveWordMatch,
} from '@/lib/api'
import { API_URL } from '@/lib/api'
import RichEditor from '@/components/rich-editor'
import GenerationConfigPanel, { type AiModelOption, type AiProviderOption } from '@/components/generation-config-panel'
import { trackEvent } from '@/lib/analytics'
import {
  ARTICLE_CREATE_DRAFT_KEY,
  HOTSPOT_OUTLINE_HANDOFF_KEY,
  SERVER_EDIT_BACKUP_KEY_PREFIX,
  buildServerDraftFingerprint,
  createArticleCreateDraft,
  createServerDraftSnapshot,
  createServerEditBackup,
  formatHotspotOutlineTopic,
  getDraftAgeLabel,
  parseArticleCreateDraft,
  parseHotspotOutlineHandoff,
  parseServerEditBackup,
  extractSourceChecklist,
  countPendingSourceChecks,
  sourceCheckKindLabel,
  prepareContentForEditor,
  resolveWorkbenchTargetFromIssue,
  describeCharLimit,
  WECHAT_TITLE_SOFT_LIMIT,
  WECHAT_SUMMARY_SOFT_LIMIT,
  WECHAT_BODY_SOFT_MIN,
  WECHAT_BODY_SOFT_MAX,
  ARTICLE_CREATE_HISTORY_KEY,
  MAX_DRAFT_HISTORY,
  appendDraftHistory,
  createDraftHistoryEntry,
  parseDraftHistory,
  markdownToEditorHtml,
  resolveAdaptiveMaxImages as resolveAdaptiveMaxImagesByLength,
  buildComplianceGateMessage,
  type SourceCheckItem,
  type WorkbenchScrollTarget,
  type DraftHistoryEntry,
} from './article-create-utils'
import WechatPhonePreview from '@/components/wechat-phone-preview'
import GzhThemePanel from '@/components/gzh-theme-panel'
import DraftHistoryPanel from '@/components/draft-history-panel'
import SensitiveHighlightView from '@/components/sensitive-highlight-view'
import { setWorkbenchFocusMode } from '@/lib/workbench-chrome'


type FeedbackTone = 'info' | 'success' | 'error'

interface PageFeedback {
  tone: FeedbackTone
  message: string
  action?: 'retry-titles' | 'retry-content' | 'retry-load'
}

interface TitleOption {
  title: string
  click_rate: number
  score: number
  reason: string
}


interface GeneratedContentState {
  title: string
  summary: string
  content: string
  qualityScore: number
}


interface ContentVariant extends GeneratedContentState {
  key: 'A' | 'B'
}

interface ImageProviderOption {
  id: number | string
  provider_type: string
  name: string
  is_enabled: boolean
  is_default: boolean
  configured?: boolean
}

interface PrePublishCheckResult {
  pass: boolean
  checkedAt: string
  titleScore: TitleScoreResponse | null
  hasSensitive: boolean
  sensitiveCount: number
  sensitiveMatches: SensitiveWordMatch[]
  filteredContent?: string
  contentQuality: ArticleQualityReport | null
  formatWarnings: string[]
  blockingIssues: string[]
}

type QualityCheckStatus = 'unchecked' | 'pass' | 'warning' | 'blocked'
type ServerSaveStatus = 'idle' | 'dirty' | 'saving' | 'saved' | 'error'

const MISSING_IMAGE_WARNING = '正文暂未包含配图，建议添加至少1张配图提升阅读完成率'

export default function ArticleCreate() {
  const router = useRouter()
  const [step, setStep] = useState<'input' | 'titles' | 'preview'>('input')
  const [isEditMode, setIsEditMode] = useState(false)
  const [editArticleId, setEditArticleId] = useState<number | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [isGenerating, setIsGenerating] = useState(false)
  const [selectedTitleCandidates, setSelectedTitleCandidates] = useState<string[]>([])
  const [topic, setTopic] = useState('')
  const [aiModel, setAiModel] = useState('')
  const [aiProvider, setAiProvider] = useState('')
  const [aiProviders, setAiProviders] = useState<AiProviderOption[]>([])
  const [aiModelOptions, setAiModelOptions] = useState<AiModelOption[]>([])
  const [aiModelsLoading, setAiModelsLoading] = useState(false)
  const [aiModelsError, setAiModelsError] = useState('')
  const [writingStyle, setWritingStyle] = useState('professional')
  const [generatedTitles, setGeneratedTitles] = useState<TitleOption[]>([])
  const [generatedContent, setGeneratedContent] = useState<GeneratedContentState | null>(null)
  const [contentVariants, setContentVariants] = useState<ContentVariant[]>([])
  const [activeVariantKey, setActiveVariantKey] = useState<'A' | 'B' | null>(null)
  const [editingContent, setEditingContent] = useState('')
  const [editorMode, setEditorMode] = useState<'plain' | 'rich'>('rich')
  const [metaOpen, setMetaOpen] = useState(false)
  const [mobileMoreOpen, setMobileMoreOpen] = useState(false)
  const [focusMode, setFocusMode] = useState(false)
  const [showWechatPreview, setShowWechatPreview] = useState(true)
  const [gzhTheme, setGzhTheme] = useState('moyu-green')
  const [gzhThemes, setGzhThemes] = useState<GzhThemeOption[]>([])
  const [gzhThemesLoading, setGzhThemesLoading] = useState(false)
  const [themedHtml, setThemedHtml] = useState('')
  const [themeRendering, setThemeRendering] = useState(false)
  const [themeValidation, setThemeValidation] = useState<{
    pass: boolean
    issues: string[]
    warnings: string[]
  } | null>(null)
  const [highlightTarget, setHighlightTarget] = useState<WorkbenchScrollTarget | null>(null)
  const [draftHistory, setDraftHistory] = useState<DraftHistoryEntry[]>([])
  const [markdownSplit, setMarkdownSplit] = useState(true)
  const [showSensitiveHighlight, setShowSensitiveHighlight] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [generateCoverImage, setGenerateCoverImage] = useState(true)
  const [imageProviders, setImageProviders] = useState<ImageProviderOption[]>([])
  const [imageProvider, setImageProvider] = useState('')
  const [coverImageUrl, setCoverImageUrl] = useState<string>('')
  const [newsSource, setNewsSource] = useState<{title?: string, source?: string} | null>(null)
  const [articleSourceUrl, setArticleSourceUrl] = useState('')
  const [isScoringTitle, setIsScoringTitle] = useState(false)
  const [titleScores, setTitleScores] = useState<Record<string, TitleScoreResponse>>({})
  const [activeTitleScore, setActiveTitleScore] = useState<TitleScoreResponse | null>(null)
  const [isQualityChecking, setIsQualityChecking] = useState(false)
  const [qualityCheck, setQualityCheck] = useState<PrePublishCheckResult | null>(null)
  const [sourceChecklist, setSourceChecklist] = useState<SourceCheckItem[]>([])
  const [autoGenerateInlineImages, setAutoGenerateInlineImages] = useState(true)
  const [isAutoGeneratingImages, setIsAutoGeneratingImages] = useState(false)
  const [pageFeedback, setPageFeedback] = useState<PageFeedback | null>(null)
  const [draftStatus, setDraftStatus] = useState<'idle' | 'restored' | 'saved'>('idle')
  const [draftSavedAt, setDraftSavedAt] = useState<string>('')
  const [serverSaveStatus, setServerSaveStatus] = useState<ServerSaveStatus>('idle')
  const [serverSavedAt, setServerSavedAt] = useState<string>('')
  const isRestoringDraft = useRef(false)
  const lastServerDraftFingerprintRef = useRef('')
  const currentServerDraftFingerprintRef = useRef('')
  const restoredServerBackupPendingRef = useRef(false)
  const serverSaveQueueRef = useRef<Promise<void>>(Promise.resolve())
  const allowNavigationRef = useRef(false)

  const enqueueServerUpdate = (operation: () => Promise<void>): Promise<void> => {
    const queued = serverSaveQueueRef.current.catch(() => undefined).then(operation)
    serverSaveQueueRef.current = queued
    return queued
  }

  const getAIRuntimeConfig = (): AIRuntimeConfig => {
    if (!aiProvider.trim()) {
      throw new Error('请先在设置页配置 AI 提供商，并在写作台选择可用渠道。')
    }
    if (!aiModel.trim()) {
      throw new Error('请选择或填写写作模型。')
    }
    return { provider: aiProvider.trim(), model: aiModel.trim() }
  }

  const loadDefaultAIConfig = async () => {
    try {
      const [configResponse, providersResponse] = await Promise.all([
        apiFetch(`${API_URL}/api/config/`),
        apiFetch(`${API_URL}/api/config/providers`),
      ])
      const configData: any = configResponse.ok ? await configResponse.json() : null
      const providersData: any = providersResponse.ok ? await providersResponse.json() : null
      const providers: AiProviderOption[] = Array.isArray(providersData?.providers)
        ? providersData.providers.flatMap((item: any) => {
            if (!item || typeof item.provider !== 'string' || typeof item.name !== 'string') return []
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
      const config = configData?.config
      const preferredProvider = typeof config?.ai_provider === 'string' ? config.ai_provider : ''
      const preferredModel = typeof config?.model === 'string' ? config.model : ''
      const fallback = providers.find((item) => item.provider === preferredProvider)
        || providers.find((item) => item.is_default)
        || providers[0]
      if (fallback) {
        setAiProvider((prev) => prev || fallback.provider)
        setAiModel((prev) => prev || preferredModel || fallback.model)
      }
    } catch {
      // 保持现有输入状态，不打断页面初始化
    }
  }

  const loadImageProviderOptions = async () => {
    try {
      const [configResponse, typeResponse] = await Promise.all([
        apiFetch(`${API_URL}/api/image-providers/configs`),
        apiFetch(`${API_URL}/api/image-providers/types`),
      ])
      const configData: any = configResponse.ok ? await configResponse.json() : null
      const typeData: any = typeResponse.ok ? await typeResponse.json() : null
      const configs = Array.isArray(configData?.configs) ? configData.configs : []
      const configuredOptions: ImageProviderOption[] = configs.flatMap((item: any) => {
        if (!item || typeof item !== 'object' || typeof item.id !== 'number' || typeof item.provider_type !== 'string' || typeof item.name !== 'string') {
          return []
        }
        return [{
          id: item.id,
          provider_type: item.provider_type,
          name: item.name,
          is_enabled: item.is_enabled === true,
          is_default: item.is_default === true,
          configured: item.configured === true,
        }]
      }).filter((item: ImageProviderOption) => item.is_enabled)

      const configuredTypes = new Set(configuredOptions.map((item) => item.provider_type))
      const typeOptions: ImageProviderOption[] = (Array.isArray(typeData?.providers) ? typeData.providers : []).flatMap((item: any) => {
        if (!item || typeof item !== 'object' || typeof item.type !== 'string' || typeof item.name !== 'string' || configuredTypes.has(item.type)) {
          return []
        }
        return [{
          id: `type-${item.type}`,
          provider_type: item.type,
          name: item.name,
          is_enabled: true,
          is_default: false,
          configured: item.requires_config !== true,
        }]
      })

      const providers = [...configuredOptions, ...typeOptions]
      setImageProviders(providers)
      // 默认链路：Pollinations > Pexels > 通义万相
      const preferred = configuredOptions.find((item) => item.provider_type === 'pollinations' && item.configured)
        || configuredOptions.find((item) => item.provider_type === 'pexels' && item.configured)
        || configuredOptions.find((item) => item.provider_type === 'tongyi_wanxiang' && item.configured)
        || configuredOptions.find((item) => item.is_default && item.configured)
        || configuredOptions.find((item) => item.configured)
        || providers.find((item) => item.provider_type === 'pollinations')
        || providers[0]
      if (preferred) {
        setImageProvider((prev) => prev || preferred.provider_type)
      }
    } catch {
      // 图片服务配置读取失败时保留手动输入兜底
    }
  }

  const handleAiProviderChange = (providerId: string) => {
    setAiProvider(providerId)
    const matched = aiProviders.find((item) => item.provider === providerId)
    if (matched?.model) {
      setAiModel(matched.model)
    }
  }

  const loadProviderModels = async (providerId: string, preferredModel = '') => {
    if (!providerId) {
      setAiModelOptions([])
      setAiModelsError('')
      return
    }
    setAiModelsLoading(true)
    setAiModelsError('')
    try {
      const response = await apiFetch(`${API_URL}/api/config/providers/${encodeURIComponent(providerId)}/models`)
      const data: unknown = await response.json().catch(() => ({}))
      const payload = data && typeof data === 'object' ? data as Record<string, unknown> : {}
      if (!response.ok) {
        throw new Error(typeof payload.detail === 'string' ? payload.detail : '模型列表读取失败')
      }
      const raw = Array.isArray(payload.models) ? payload.models : []
      const options: AiModelOption[] = raw.flatMap((item) => {
        if (!item || typeof item !== 'object') return []
        const row = item as Record<string, unknown>
        const id = typeof row.id === 'string' ? row.id.trim() : ''
        if (!id) return []
        return [{ id, name: typeof row.name === 'string' && row.name.trim() ? row.name : id }]
      })
      setAiModelOptions(options)
      setAiModel((current) => {
        if (current && options.some((item) => item.id === current)) return current
        if (preferredModel && options.some((item) => item.id === preferredModel)) return preferredModel
        return options[0]?.id || current
      })
    } catch (error) {
      setAiModelOptions([])
      setAiModelsError(error instanceof Error ? error.message : '模型列表读取失败')
    } finally {
      setAiModelsLoading(false)
    }
  }

  const getSelectedImageProvider = () => {
    const selected = imageProvider.trim()
    if (selected) return selected
    return imageProviders.find((item) => item.provider_type === 'pollinations' && item.configured)?.provider_type
      || imageProviders.find((item) => item.provider_type === 'pexels' && item.configured)?.provider_type
      || imageProviders.find((item) => item.provider_type === 'tongyi_wanxiang' && item.configured)?.provider_type
      || imageProviders.find((item) => item.is_default && item.configured)?.provider_type
      || imageProviders.find((item) => item.configured)?.provider_type
      || 'pollinations'
  }

  useEffect(() => {
    void loadDefaultAIConfig()
    void loadImageProviderOptions()
  }, [])

  useEffect(() => {
    void loadProviderModels(aiProvider, aiModel)
    // 仅随提供商切换拉取；aiModel 作 preferred 初始值，不加入依赖以免循环
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aiProvider])

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const editId = params.get('editId')
    const articleId = params.get('article_id')
    const fromNews = params.get('from_news')
    const fromOutline = params.get('from') === 'hotspot-outline'
    const titleFromNews = params.get('title')
    const sourceFromNews = params.get('source')
    const existingArticleId = editId || articleId

    if (existingArticleId) {
      const parsedArticleId = Number.parseInt(existingArticleId, 10)
      if (Number.isFinite(parsedArticleId)) {
        setIsEditMode(true)
        setEditArticleId(parsedArticleId)
        void loadArticle(parsedArticleId)
      }
      if (fromNews && titleFromNews) {
        const decodedSource = sourceFromNews ? decodeURIComponent(sourceFromNews) : undefined
        setNewsSource({
          title: decodeURIComponent(titleFromNews),
          source: decodedSource,
        })
        if (decodedSource?.startsWith('http')) setArticleSourceUrl(decodedSource)
      }
      isRestoringDraft.current = true
      return
    }

    if (fromNews && titleFromNews) {
      const decodedTitle = decodeURIComponent(titleFromNews)
      const decodedSource = sourceFromNews ? decodeURIComponent(sourceFromNews) : undefined
      setTopic(decodedTitle)
      setNewsSource({ title: decodedTitle, source: decodedSource })
      if (decodedSource?.startsWith('http')) setArticleSourceUrl(decodedSource)
    }

    if (fromOutline) {
      const outlineHandoff = parseHotspotOutlineHandoff(
        window.sessionStorage.getItem(HOTSPOT_OUTLINE_HANDOFF_KEY),
      )
      if (outlineHandoff) {
        setStep('input')
        setTopic(formatHotspotOutlineTopic(outlineHandoff))
        setNewsSource({
          title: outlineHandoff.hotspotTitle,
          source: outlineHandoff.sourceName || outlineHandoff.sourceUrl,
        })
        setArticleSourceUrl(outlineHandoff.sourceUrl)
        setPageFeedback({
          tone: 'info',
          message: `已带入“${outlineHandoff.angle}”大纲，可直接生成标题候选。`,
        })
        window.sessionStorage.removeItem(HOTSPOT_OUTLINE_HANDOFF_KEY)
        setDraftHistory(parseDraftHistory(window.localStorage.getItem(ARTICLE_CREATE_HISTORY_KEY)))
        isRestoringDraft.current = true
        return
      }
    }

    const localDraft = parseArticleCreateDraft(window.localStorage.getItem(ARTICLE_CREATE_DRAFT_KEY))
    if (localDraft) {
      setStep(localDraft.step)
      setTopic(localDraft.topic)
      setAiProvider(localDraft.aiProvider || aiProvider)
      setAiModel(localDraft.aiModel || aiModel)
      setWritingStyle(localDraft.writingStyle || writingStyle)
      setGenerateCoverImage(localDraft.generateCoverImage)
      setAutoGenerateInlineImages(localDraft.autoGenerateInlineImages)
      setGeneratedTitles(localDraft.generatedTitles)
      setSelectedTitleCandidates(localDraft.selectedTitleCandidates.slice(0, 1))
      setGeneratedContent(localDraft.generatedContent)
      setContentVariants(localDraft.contentVariants)
      setActiveVariantKey(localDraft.activeVariantKey)
      setEditingContent(prepareContentForEditor(localDraft.editingContent, 'rich'))
      if (localDraft.gzhTheme) {
        setGzhTheme(localDraft.gzhTheme)
      }
      setDraftStatus('restored')
      setDraftSavedAt(localDraft.savedAt)
      setPageFeedback({ tone: 'info', message: '已恢复上次未保存的本地草稿。' })
    }
    setDraftHistory(parseDraftHistory(window.localStorage.getItem(ARTICLE_CREATE_HISTORY_KEY)))
    isRestoringDraft.current = true
  }, [])

  useEffect(() => {
    let active = true
    setGzhThemesLoading(true)
    listGzhThemes()
      .then((items) => {
        if (!active) return
        setGzhThemes(items)
        try {
          // 编辑已有文章时，主题以服务端文章字段为准，避免列表加载覆盖
          const params = new URLSearchParams(window.location.search)
          const editingExisting = Boolean(params.get('editId') || params.get('article_id'))
          if (editingExisting) return
          const saved = window.localStorage.getItem('article-create:gzh-theme')
          const recommended = items.find((item) => item.recommended)
          if (saved && items.some((item) => item.id === saved)) {
            setGzhTheme(saved)
          } else if (recommended?.id) {
            setGzhTheme(recommended.id)
          } else if (items[0]?.id) {
            setGzhTheme(items[0].id)
          }
        } catch {
          // ignore
        }
      })
      .catch(() => {
        if (!active) return
        setGzhThemes([
          {
            id: 'moyu-green',
            name: '摸鱼绿',
            description: '卡片丰富、信息密度高（本地回退）',
            family: 'gzh-design',
            recommended: true,
            scenarios: '教程、测评、清单、工具盘点',
            colors: { primary: '#059669', background: '#ffffff', text: '#333333' },
          },
          {
            id: 'default',
            name: '经典蓝',
            description: 'doocs 经典蓝（本地回退）',
            family: 'doocs',
            colors: { primary: '#576b95', background: '#ffffff', text: '#3f3f3f' },
          },
        ])
      })
      .finally(() => {
        if (active) setGzhThemesLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem('article-create:gzh-theme', gzhTheme)
    } catch {
      // ignore
    }
  }, [gzhTheme])

  useEffect(() => {
    if (step !== 'preview') return
    if (!editingContent.trim() && !generatedContent?.content) {
      setThemedHtml('')
      setThemeValidation(null)
      return
    }

    let active = true
    const timer = window.setTimeout(() => {
      setThemeRendering(true)
      const source = editingContent || generatedContent?.content || ''
      convertWithGzhTheme(source, gzhTheme, true)
        .then((result) => {
          if (!active) return
          setThemedHtml(result.html || '')
          setThemeValidation(
            result.validation
              ? {
                  pass: Boolean(result.validation.pass),
                  issues: result.validation.issues || [],
                  warnings: result.validation.warnings || [],
                }
              : null,
          )
        })
        .catch(() => {
          if (!active) return
          // 后端不可用时回退本地富文本预览
          setThemedHtml(prepareContentForEditor(editingContent, 'rich'))
          setThemeValidation(null)
        })
        .finally(() => {
          if (active) setThemeRendering(false)
        })
    }, 450)

    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [step, editingContent, gzhTheme, generatedContent?.content])

  useEffect(() => {
    if (!isRestoringDraft.current || isEditMode) return
    const hasDraftContent = Boolean(
      topic.trim()
      || generatedTitles.length
      || generatedContent
      || editingContent.trim()
    )
    if (!hasDraftContent) return

    const timer = window.setTimeout(() => {
      const draft = createArticleCreateDraft({
        step,
        topic,
        aiProvider,
        aiModel,
        writingStyle,
        generateCoverImage,
        autoGenerateInlineImages,
        generatedTitles,
        selectedTitleCandidates,
        generatedContent,
        contentVariants,
        activeVariantKey,
        editingContent,
        gzhTheme,
      })
      window.localStorage.setItem(ARTICLE_CREATE_DRAFT_KEY, JSON.stringify(draft))
      setDraftStatus('saved')
      setDraftSavedAt(draft.savedAt)

      const historyEntry = createDraftHistoryEntry({
        source: 'auto',
        step: draft.step,
        topic: draft.topic,
        title: draft.generatedContent?.title || draft.topic || '',
        summary: draft.generatedContent?.summary || '',
        content: draft.editingContent || draft.generatedContent?.content || '',
        savedAt: draft.savedAt,
      })
      setDraftHistory((prev) => {
        const next = appendDraftHistory(prev, historyEntry, MAX_DRAFT_HISTORY)
        window.localStorage.setItem(ARTICLE_CREATE_HISTORY_KEY, JSON.stringify(next))
        return next
      })
    }, 700)

    return () => window.clearTimeout(timer)
  }, [
    activeVariantKey,
    aiProvider,
    aiModel,
    autoGenerateInlineImages,
    contentVariants,
    editingContent,
    gzhTheme,
    generateCoverImage,
    generatedContent,
    generatedTitles,
    isEditMode,
    selectedTitleCandidates,
    step,
    topic,
    writingStyle,
  ])

  useEffect(() => {
    if (!isRestoringDraft.current || !isEditMode || !editArticleId || !generatedContent) return

    const snapshot = createServerDraftSnapshot({
      topic,
      title: generatedContent.title,
      summary: generatedContent.summary || '',
      content: editingContent,
      sourceUrl: articleSourceUrl,
      coverImageUrl,
      gzhTheme,
    })
    const fingerprint = buildServerDraftFingerprint(snapshot)
    currentServerDraftFingerprintRef.current = fingerprint

    if (!lastServerDraftFingerprintRef.current && !restoredServerBackupPendingRef.current) {
      lastServerDraftFingerprintRef.current = fingerprint
      setServerSaveStatus('saved')
      return
    }
    if (lastServerDraftFingerprintRef.current === fingerprint) return

    setServerSaveStatus('dirty')
    const backupKey = `${SERVER_EDIT_BACKUP_KEY_PREFIX}${editArticleId}`
    try {
      window.localStorage.setItem(
        backupKey,
        JSON.stringify(createServerEditBackup({ articleId: editArticleId, ...snapshot })),
      )
    } catch {
      // localStorage 不可用时仍继续尝试服务端保存
    }

    const timer = window.setTimeout(() => {
      void enqueueServerUpdate(async () => {
        if (currentServerDraftFingerprintRef.current !== fingerprint) return
        setServerSaveStatus('saving')
        try {
          await updateArticle(editArticleId, {
            title: snapshot.title,
            content: snapshot.content,
            summary: snapshot.summary,
            source_topic: snapshot.topic.trim(),
            source_url: snapshot.sourceUrl.trim(),
            cover_image_url: snapshot.coverImageUrl,
            gzh_theme: snapshot.gzhTheme,
          })
          if (currentServerDraftFingerprintRef.current !== fingerprint) return
          lastServerDraftFingerprintRef.current = fingerprint
          restoredServerBackupPendingRef.current = false
          const savedAt = new Date().toISOString()
          setServerSaveStatus('saved')
          setServerSavedAt(savedAt)
          try { window.localStorage.removeItem(backupKey) } catch { /* ignore */ }
        } catch {
          if (currentServerDraftFingerprintRef.current === fingerprint) {
            setServerSaveStatus('error')
          }
        }
      })
    }, 1000)

    return () => window.clearTimeout(timer)
  }, [
    articleSourceUrl,
    coverImageUrl,
    editArticleId,
    editingContent,
    generatedContent,
    gzhTheme,
    isEditMode,
    topic,
  ])

  useEffect(() => {
    const hasUnsavedServerChanges = isEditMode
      && (serverSaveStatus === 'dirty' || serverSaveStatus === 'saving' || serverSaveStatus === 'error')
    if (!hasUnsavedServerChanges) return

    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (allowNavigationRef.current) return
      event.preventDefault()
      event.returnValue = ''
    }
    const handleInternalNavigation = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      const target = event.target
      if (!(target instanceof Element)) return
      const anchor = target.closest<HTMLAnchorElement>('a[href]')
      if (!anchor || anchor.target === '_blank' || anchor.hasAttribute('download')) return
      const destination = new URL(anchor.href, window.location.href)
      if (destination.origin !== window.location.origin || destination.href === window.location.href) return
      if (window.confirm('当前修改尚未保存，确定离开写作台吗？')) {
        allowNavigationRef.current = true
        window.setTimeout(() => { allowNavigationRef.current = false }, 0)
        return
      }
      event.preventDefault()
      event.stopPropagation()
    }

    window.addEventListener('beforeunload', handleBeforeUnload)
    document.addEventListener('click', handleInternalNavigation, true)
    return () => {
      window.removeEventListener('beforeunload', handleBeforeUnload)
      document.removeEventListener('click', handleInternalNavigation, true)
    }
  }, [isEditMode, serverSaveStatus])

  const loadArticle = async (articleId: number) => {
    try {
      const response = await apiFetch(`${API_URL}/api/articles/${articleId}`)
      if (!response.ok) {
        throw new Error(`文章加载失败（${response.status}）`)
      }

      const article = await response.json()
      const backupKey = `${SERVER_EDIT_BACKUP_KEY_PREFIX}${articleId}`
      const backup = parseServerEditBackup(window.localStorage.getItem(backupKey), articleId)
      const backupTimestamp = backup?.savedAt ? Date.parse(backup.savedAt) : Number.NaN
      const serverTimestamp = article.updated_at ? Date.parse(article.updated_at) : Number.NaN
      const shouldRestoreBackup = Boolean(
        backup
        && Number.isFinite(backupTimestamp)
        && (!Number.isFinite(serverTimestamp) || backupTimestamp > serverTimestamp),
      )

      let summary = shouldRestoreBackup ? backup!.summary : (article.summary || '')
      const serverContent = article.content || ''
      if (!shouldRestoreBackup && (summary.includes('点击查看原文') || summary.includes('http'))) {
        summary = serverContent ? serverContent.substring(0, 200).replace(/[#*\n]/g, ' ') + '...' : ''
      }

      const loadedTopic = shouldRestoreBackup ? backup!.topic : (article.source_topic || article.title)
      const loadedSourceUrl = shouldRestoreBackup
        ? backup!.sourceUrl
        : (typeof article.source_url === 'string' ? article.source_url : '')
      const loadedEditorContent = shouldRestoreBackup
        ? backup!.content
        : prepareContentForEditor(serverContent, 'rich')
      const loadedTitle = shouldRestoreBackup ? backup!.title : article.title
      const loadedTheme = shouldRestoreBackup
        ? backup!.gzhTheme
        : (typeof article.gzh_theme === 'string' && article.gzh_theme.trim() ? article.gzh_theme.trim() : 'moyu-green')
      const loadedCover = shouldRestoreBackup ? backup!.coverImageUrl : (article.cover_image_url || '')
      const loadedContent: GeneratedContentState = {
        title: loadedTitle,
        content: loadedEditorContent,
        summary,
        qualityScore: typeof article.quality_score === 'number' ? article.quality_score : 0,
      }
      const fingerprint = buildServerDraftFingerprint(createServerDraftSnapshot({
        topic: loadedTopic,
        title: loadedTitle,
        summary,
        content: loadedEditorContent,
        sourceUrl: loadedSourceUrl,
        coverImageUrl: loadedCover,
        gzhTheme: loadedTheme,
      }))

      setTopic(loadedTopic)
      setArticleSourceUrl(loadedSourceUrl)
      setEditingContent(loadedEditorContent)
      setGeneratedContent(loadedContent)
      setContentVariants([{ key: 'A', ...loadedContent }])
      setActiveVariantKey('A')
      setSelectedTitleCandidates([loadedTitle])
      setActiveTitleScore(null)
      setQualityCheck(null)
      setCoverImageUrl(loadedCover)
      setGzhTheme(loadedTheme)
      try { window.localStorage.setItem('article-create:gzh-theme', loadedTheme) } catch { /* ignore */ }
      lastServerDraftFingerprintRef.current = shouldRestoreBackup ? '' : fingerprint
      currentServerDraftFingerprintRef.current = fingerprint
      restoredServerBackupPendingRef.current = shouldRestoreBackup
      setServerSaveStatus(shouldRestoreBackup ? 'dirty' : 'saved')
      setServerSavedAt(shouldRestoreBackup ? backup!.savedAt : (article.updated_at || ''))
      setStep('preview')
      setPageFeedback(shouldRestoreBackup
        ? { tone: 'info', message: '检测到比服务器更新的本地备份，已恢复并等待自动保存。' }
        : null)
    } catch (error) {
      const message = error instanceof Error ? error.message : '文章加载失败'
      console.error('加载文章失败:', error)
      setPageFeedback({ tone: 'error', message, action: 'retry-load' })
    }
  }

  const sanitizeSummary = (summary: string, content: string, fallbackTopic: string) => {
    if (summary.includes('点击查看原文') || summary.includes('http') || !summary.trim()) {
      return content ? content.substring(0, 200).replace(/[#*\n]/g, ' ') + '...' : `本文深入探讨了${fallbackTopic}的核心概念。`
    }
    return summary
  }

  const normalizeTitles = (titles: any[]): TitleOption[] => {
    return titles.map((item: any, index: number) => {
      const clickRate = Math.round(Number(item?.click_rate ?? item?.score ?? 75))
      const score = Math.round(Number(item?.score ?? item?.click_rate ?? 75))
      return {
        title: String(item?.title ?? ''),
        click_rate: clickRate,
        score,
        reason: item?.reason || `预估点击率 ${clickRate}%`
      }
    }).filter((item: TitleOption) => !!item.title)
  }

  const buildVariant = (
    variantKey: 'A' | 'B',
    title: string,
    payload: any
  ): ContentVariant => {
    const contentText = payload?.content || ''
    const summary = sanitizeSummary(payload?.summary || '', contentText, topic)
    return {
      key: variantKey,
      title,
      summary,
      content: contentText,
      qualityScore: typeof payload?.quality_score === 'number' ? Math.round(payload.quality_score) : 0,
    }
  }

  const applyActiveVariant = (variant: ContentVariant) => {
    setActiveVariantKey(variant.key)
    setGeneratedContent({
      title: variant.title,
      summary: variant.summary,
      content: variant.content,
      qualityScore: variant.qualityScore,
    })
    setEditingContent(prepareContentForEditor(variant.content, editorMode))
    setActiveTitleScore(titleScores[variant.title] || null)
    setQualityCheck(null)
    setStep('preview')
  }

  const handleEditorModeChange = (mode: 'plain' | 'rich') => {
    if (mode === editorMode) return
    setEditorMode(mode)
    setEditingContent((prev) => prepareContentForEditor(prev, mode))
  }

  const handleTitleCandidatesToggle = (title: string) => {
    // 单选语义：勾新的直接替换旧的，取消勾选清空
    setSelectedTitleCandidates((prev) => {
      if (prev.includes(title)) {
        return []
      }
      return [title]
    })
  }

  const generateContentFromCandidates = async () => {
    const targets = selectedTitleCandidates.slice(0, 1)
    if (targets.length === 0) {
      setPageFeedback({ tone: 'error', message: '请先选择至少一个标题。' })
      return
    }

    setIsGenerating(true)
    setPageFeedback({ tone: 'info', message: '正在生成正文…' })
    setQualityCheck(null)

    try {
      try {
        await refreshTitleScores(targets)
      } catch {
        // 标题评分失败不阻断正文生成
      }

      const runtimeConfig = getAIRuntimeConfig()
      const context = {
        audience: '希望通过阅读获得清晰判断和可执行方法的成年人',
        goal: '提供可复盘的信息增量、观点边界和当日可执行动作',
        source_material: newsSource?.title ? `已知来源标题：${newsSource.title}` : undefined,
        source_url: articleSourceUrl || undefined,
      }
      const settled: Array<PromiseSettledResult<any>> = []
      for (const title of targets) {
        try {
          const payload = await generateContent(
            topic,
            title,
            writingStyle,
            'medium',
            aiModel,
            runtimeConfig,
            context,
          )
          settled.push({ status: 'fulfilled', value: payload })
        } catch (error) {
          settled.push({ status: 'rejected', reason: error })
        }
      }

      const variants: ContentVariant[] = []
      const failures: string[] = []

      settled.forEach((result, index) => {
        const title = targets[index]

        if (result.status === 'fulfilled') {
          variants.push(buildVariant('A', title, result.value))
        } else {
          failures.push(`《${title}》生成失败`)
        }
      })

      if (variants.length === 0) {
        throw new Error('正文生成失败，请检查AI配置后重试')
      }

      setContentVariants(variants)
      applyActiveVariant(variants[0])

      if (failures.length > 0) {
        setPageFeedback({
          tone: 'info',
          message: `已生成 ${variants.length} 个版本；${failures.join('；')}，可返回标题页重试。`,
          action: 'retry-content',
        })
      } else {
        setPageFeedback({ tone: 'success', message: '正文已生成，可以继续编辑。' })
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : '生成内容失败，请检查AI配置后重试'
      setPageFeedback({ tone: 'error', message, action: 'retry-content' })
    } finally {
      setIsGenerating(false)
    }
  }

  const handleVariantSwitch = (variantKey: 'A' | 'B') => {
    const targetVariant = contentVariants.find((item) => item.key === variantKey)
    if (!targetVariant) return
    applyActiveVariant(targetVariant)
  }

  const handleTitleChange = (value: string) => {
    if (!generatedContent) return
    setGeneratedContent({ ...generatedContent, title: value })
    setActiveTitleScore(titleScores[value] || null)
    setQualityCheck(null)
    if (!activeVariantKey) return
    setContentVariants((prev) => prev.map((item) => (
      item.key === activeVariantKey ? { ...item, title: value } : item
    )))
  }

  const handleSummaryChange = (value: string) => {
    if (!generatedContent) return
    setGeneratedContent({ ...generatedContent, summary: value })
    setQualityCheck(null)
    if (!activeVariantKey) return
    setContentVariants((prev) => prev.map((item) => (
      item.key === activeVariantKey ? { ...item, summary: value } : item
    )))
  }

  const handleContentChange = (value: string) => {
    setEditingContent(value)
    setQualityCheck(null)
    if (!activeVariantKey) return
    setContentVariants((prev) => prev.map((item) => (
      item.key === activeVariantKey ? { ...item, content: value } : item
    )))
  }

  const toPlainText = (value: string) => {
    return value
      .replace(/<style[\s\S]*?<\/style>/gi, ' ')
      .replace(/<script[\s\S]*?<\/script>/gi, ' ')
      .replace(/<[^>]+>/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
  }

  const hasInlineImage = (content: string) => /<img\s+[^>]*src=|!\[[^\]]*\]\([^\)]+\)/i.test(content)

  const getErrorMessage = (error: unknown, fallback = '未知错误') => {
    if (error instanceof Error && error.message) {
      return error.message
    }
    if (typeof error === 'string' && error.trim()) {
      return error
    }
    return fallback
  }

  const buildTrackingPayload = (
    overrides: {
      articleId?: number
      title?: string
      summary?: string
      content?: string
    } = {}
  ) => {
    const currentTitle = overrides.title ?? generatedContent?.title ?? ''
    const currentSummary = overrides.summary ?? generatedContent?.summary ?? ''
    const currentContent = overrides.content ?? editingContent ?? ''
    const articleId = overrides.articleId ?? editArticleId ?? undefined

    return {
      article_id: articleId,
      title_length: currentTitle.trim().length,
      summary_length: currentSummary.trim().length,
      content_length: toPlainText(currentContent).length,
      has_inline_image: hasInlineImage(currentContent),
      auto_generate_inline_images: autoGenerateInlineImages,
      generate_cover_image: generateCoverImage,
      image_provider: getSelectedImageProvider(),
      is_edit_mode: isEditMode,
      topic_length: topic.trim().length,
      ai_model: aiModel,
      writing_style: writingStyle,
    }
  }

  const emitTrackingEvent = (
    eventName: string,
    payload: Record<string, unknown> = {},
    overrides: {
      articleId?: number
      title?: string
      summary?: string
      content?: string
    } = {}
  ) => {
    const articleId = overrides.articleId ?? editArticleId ?? undefined
    void trackEvent({
      event_name: eventName,
      article_id: articleId,
      payload: {
        ...buildTrackingPayload(overrides),
        ...payload,
      },
    })
  }

  const resolveAdaptiveMaxImages = (content: string) =>
    resolveAdaptiveMaxImagesByLength(toPlainText(content).length)

  const autoGenerateImagesForArticle = async (articleId: number, fallbackContent: string): Promise<{ content: string; coverImageUrl: string }> => {
    setIsAutoGeneratingImages(true)
    const adaptiveMaxImages = resolveAdaptiveMaxImages(fallbackContent)
    try {
      const imageResult = await generateArticleImages(articleId, {
        style: 'auto',
        max_images: adaptiveMaxImages,
        language: 'zh',
        auto_insert: true,
        provider: getSelectedImageProvider(),
      })

      const successCount = imageResult?.success_count ?? 0

      if (!imageResult?.success || successCount <= 0) {
        throw new Error(imageResult?.error || '未生成有效配图')
      }

      const latestArticle = await getArticle(articleId)
      const latestContent = (typeof latestArticle?.content === 'string' && latestArticle.content.trim())
        ? latestArticle.content
        : fallbackContent
      const contentBackfilled = latestContent !== fallbackContent

      handleContentChange(latestContent)

      const latestCoverImageUrl = typeof latestArticle?.cover_image_url === 'string'
        ? latestArticle.cover_image_url
        : coverImageUrl
      if (latestCoverImageUrl) {
        setCoverImageUrl(latestCoverImageUrl)
      }

      setQualityCheck((prev) => {
        if (!prev) return prev
        return {
          ...prev,
          formatWarnings: prev.formatWarnings.filter((item) => item !== MISSING_IMAGE_WARNING),
        }
      })

      emitTrackingEvent(
        'autoGenerateImagesForArticle_success',
        {
          generated_count: successCount,
          requested_max_images: adaptiveMaxImages,
          content_backfilled: contentBackfilled,
          has_cover_image: Boolean(latestArticle?.cover_image_url),
        },
        {
          articleId,
          content: latestContent,
        }
      )

      return { content: latestContent, coverImageUrl: latestCoverImageUrl }
    } catch (error: unknown) {
      emitTrackingEvent(
        'autoGenerateImagesForArticle_failure',
        {
          requested_max_images: adaptiveMaxImages,
          error_message: getErrorMessage(error, '未生成有效配图'),
        },
        {
          articleId,
          content: fallbackContent,
        }
      )
      throw error
    } finally {
      setIsAutoGeneratingImages(false)
    }
  }

  const analyzeContentFormat = (title: string, summary: string, content: string) => {
    const warnings: string[] = []
    const blocking: string[] = []

    const plainText = toPlainText(content)
    const contentLength = plainText.length
    const titleLength = title.trim().length
    const summaryLength = summary.trim().length

    const hasMarkdownHeading = /(^|\n)#{1,3}\s+\S+/m.test(content)
    const hasHtmlHeading = /<h[1-3][^>]*>.*?<\/h[1-3]>/i.test(content)
    const hasHeading = hasMarkdownHeading || hasHtmlHeading

    const markdownParagraphs = content.split(/\n{2,}/).filter((item) => item.trim().length > 0).length
    const htmlParagraphs = (content.match(/<p[\s>]/gi) || []).length
    const paragraphCount = Math.max(markdownParagraphs, htmlParagraphs)

    if (!title.trim()) {
      blocking.push('标题不能为空')
    }

    if (contentLength < 280) {
      blocking.push('正文内容过短（少于280字），建议补充后再推草稿')
    }

    if (titleLength > 35 || titleLength < 10) {
      warnings.push('标题建议控制在10~35字，避免过短或过长')
    }

    if (summaryLength < 40) {
      warnings.push('摘要偏短，建议补充到40字以上以提升分发效果')
    }

    if (!hasHeading) {
      warnings.push('正文缺少小标题，建议加入至少1个二级标题提升可读性')
    }

    if (paragraphCount < 3) {
      warnings.push('段落层次偏少，建议拆分为至少3个段落')
    }

    const hasImage = hasInlineImage(content)
    if (!hasImage) {
      warnings.push(MISSING_IMAGE_WARNING)
    }

    return {
      warnings,
      blocking,
      contentLength,
    }
  }

  const refreshTitleScores = async (titles: string[]) => {
    if (titles.length === 0) {
      return {}
    }

    setIsScoringTitle(true)
    const scoreMap: Record<string, TitleScoreResponse> = {}

    try {
      const runtimeConfig = getAIRuntimeConfig()
      const settled = await Promise.allSettled(
        titles.map((title) => scoreTitle(title, topic, aiModel, runtimeConfig))
      )

      settled.forEach((result, index) => {
        if (result.status === 'fulfilled') {
          scoreMap[titles[index]] = result.value
        }
      })

      if (Object.keys(scoreMap).length === 0) {
        throw new Error('标题评分服务暂时不可用')
      }

      setTitleScores((prev) => ({ ...prev, ...scoreMap }))
      setGeneratedTitles((prev) => prev.map((item) => {
        const scoreResult = scoreMap[item.title]
        if (!scoreResult) return item
        return {
          ...item,
          score: Math.round(scoreResult.score),
          click_rate: Math.round(scoreResult.click_rate),
          reason: scoreResult.analysis || `预估点击率 ${Math.round(scoreResult.click_rate)}%`
        }
      }))

      return scoreMap
    } finally {
      setIsScoringTitle(false)
    }
  }

  const handleScoreSelectedTitles = async () => {
    const targets = selectedTitleCandidates.slice(0, 2)
    if (targets.length === 0) {
      setPageFeedback({ tone: 'error', message: '请先选择至少一个标题。' })
      return
    }

    try {
      const scoreMap = await refreshTitleScores(targets)
      const first = scoreMap[targets[0]]
      if (first) {
        setActiveTitleScore(first)
      }
      setPageFeedback({ tone: 'success', message: '标题评分已更新。' })
    } catch (error: any) {
      setPageFeedback({ tone: 'error', message: error?.message || '标题评分失败' })
    }
  }

  const handleScoreCurrentTitle = async () => {
    if (!generatedContent?.title?.trim()) {
      setPageFeedback({ tone: 'error', message: '请先输入标题。' })
      return
    }

    const currentTitle = generatedContent.title

    setIsScoringTitle(true)
    try {
      const result = await scoreTitle(currentTitle, topic, aiModel, getAIRuntimeConfig())
      setTitleScores((prev) => ({ ...prev, [currentTitle]: result }))
      setActiveTitleScore(result)
      emitTrackingEvent(
        'handleScoreCurrentTitle_success',
        {
          score: Math.round(result.score),
          click_rate: Math.round(result.click_rate),
        },
        {
          title: currentTitle,
        }
      )
      setPageFeedback({ tone: 'success', message: '标题评分完成。' })
    } catch (error: unknown) {
      const errorMessage = getErrorMessage(error, '标题评分失败')
      emitTrackingEvent(
        'handleScoreCurrentTitle_failure',
        {
          error_message: errorMessage,
        },
        {
          title: currentTitle,
        }
      )
      setPageFeedback({ tone: 'error', message: errorMessage })
    } finally {
      setIsScoringTitle(false)
    }
  }

  const handleOptimizeCurrentTitle = async () => {
    const currentTitle = generatedContent?.title?.trim()
    if (!currentTitle) {
      setPageFeedback({ tone: 'error', message: '请先输入标题。' })
      return
    }

    setIsScoringTitle(true)
    try {
      const seedTopic = topic.trim() || currentTitle
      const generated = await generateTitles(seedTopic, 6, aiModel, getAIRuntimeConfig())
      const normalized = normalizeTitles(generated)

      const uniqueCandidates = Array.from(new Set([
        currentTitle,
        ...normalized.map((item) => item.title.trim()).filter(Boolean),
      ])).slice(0, 6)

      let scoreMap: Record<string, TitleScoreResponse> = {}
      try {
        const settled = await Promise.allSettled(
          uniqueCandidates.map((title) => scoreTitle(title, seedTopic, aiModel, getAIRuntimeConfig()))
        )

        settled.forEach((result, index) => {
          if (result.status === 'fulfilled') {
            scoreMap[uniqueCandidates[index]] = result.value
          }
        })

        if (Object.keys(scoreMap).length > 0) {
          setTitleScores((prev) => ({ ...prev, ...scoreMap }))
        }
      } catch {
        scoreMap = {}
      }

      const ranked = uniqueCandidates
        .map((title, index) => ({
          title,
          score: scoreMap[title]?.score ?? 0,
          clickRate: scoreMap[title]?.click_rate ?? 0,
          index,
        }))
        .sort((a, b) => {
          if (b.score !== a.score) {
            return b.score - a.score
          }
          if (b.clickRate !== a.clickRate) {
            return b.clickRate - a.clickRate
          }
          return a.index - b.index
        })

      const optimized = ranked.find((item) => item.title !== currentTitle)
      if (!optimized) {
        setPageFeedback({ tone: 'info', message: '暂未生成更优标题，请调整主题后重试。' })
        return
      }

      handleTitleChange(optimized.title)
      setSelectedTitleCandidates((prev) => {
        const merged = Array.from(new Set([optimized.title, ...prev]))
        return merged.slice(0, 1)
      })
      setActiveTitleScore(scoreMap[optimized.title] || null)

      if (scoreMap[optimized.title]) {
        setPageFeedback({ tone: 'success', message: `已生成更优标题：${optimized.title}` })
      } else {
        setPageFeedback({ tone: 'success', message: `已为你生成推荐标题：${optimized.title}` })
      }
    } catch (error: any) {
      setPageFeedback({ tone: 'error', message: error?.message || '标题优化失败' })
    } finally {
      setIsScoringTitle(false)
    }
  }

  const runPrePublishCheck = async (): Promise<PrePublishCheckResult> => {
    if (!generatedContent) {
      throw new Error('请先生成正文内容')
    }

    setIsQualityChecking(true)
    try {
      const latestTitle = generatedContent.title || ''
      const latestSummary = generatedContent.summary || ''
      const latestContent = editingContent || ''

      const formatResult = analyzeContentFormat(latestTitle, latestSummary, latestContent)

      let contentQuality: ArticleQualityReport | null = null
      try {
        contentQuality = await checkArticleQuality({
          title: latestTitle,
          summary: latestSummary,
          content: latestContent,
          source_url: articleSourceUrl || undefined,
        })
        formatResult.warnings.push(...contentQuality.warnings)
      } catch {
        formatResult.blocking.push('内容价值检测服务暂不可用，已阻止推送以避免低质量内容绕过')
      }

      let sensitiveCount = 0
      let sensitiveMatches: SensitiveWordMatch[] = []
      let filteredContent: string | undefined
      let hasSensitive = false

      try {
        const sensitiveResult = await checkSensitiveContent(latestContent)
        sensitiveCount = sensitiveResult.total_count || 0
        sensitiveMatches = sensitiveResult.matches || []
        filteredContent = sensitiveResult.filtered_content
        hasSensitive = !!sensitiveResult.has_sensitive
      } catch {
        formatResult.warnings.push('敏感词检测服务暂不可用，请手动复核后推草稿')
      }

      let currentTitleScore: TitleScoreResponse | null = titleScores[latestTitle] || null
      if (!currentTitleScore) {
        try {
          currentTitleScore = await scoreTitle(latestTitle, topic, aiModel, getAIRuntimeConfig())
          setTitleScores((prev) => ({ ...prev, [latestTitle]: currentTitleScore as TitleScoreResponse }))
        } catch {
          formatResult.warnings.push('标题评分服务暂不可用，未能完成自动评分')
        }
      }

      const blockingIssues = [
        ...formatResult.blocking,
        ...(contentQuality?.blocking_issues || []),
      ]
      if (hasSensitive) {
        blockingIssues.push(`检测到 ${sensitiveCount} 处敏感词，需处理后再推草稿`)
      }

      const checkResult: PrePublishCheckResult = {
        pass: blockingIssues.length === 0,
        checkedAt: new Date().toISOString(),
        titleScore: currentTitleScore,
        hasSensitive,
        sensitiveCount,
        sensitiveMatches,
        filteredContent,
        contentQuality,
        formatWarnings: Array.from(new Set(formatResult.warnings)),
        blockingIssues,
      }

      setQualityCheck(checkResult)
      setActiveTitleScore(currentTitleScore)
      emitTrackingEvent(
        'runPrePublishCheck_completed',
        {
          pass: checkResult.pass,
          blocking_issue_count: checkResult.blockingIssues.length,
          warning_count: checkResult.formatWarnings.length,
          sensitive_count: checkResult.sensitiveCount,
          has_sensitive: checkResult.hasSensitive,
        },
        {
          title: latestTitle,
          summary: latestSummary,
          content: latestContent,
        }
      )
      return checkResult
    } finally {
      setIsQualityChecking(false)
    }
  }

  const applySensitiveReplacement = () => {
    if (!qualityCheck?.filteredContent) {
      return
    }

    handleContentChange(qualityCheck.filteredContent)
    setQualityCheck((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        hasSensitive: false,
        sensitiveCount: 0,
        sensitiveMatches: [],
        blockingIssues: prev.blockingIssues.filter((item) => !item.includes('敏感词')),
        pass: prev.blockingIssues.filter((item) => !item.includes('敏感词')).length === 0,
      }
    })
    setPageFeedback({ tone: 'info', message: '敏感词已自动替换，请再次执行质检确认。' })
  }

  const resolveQualityCheckStatus = (result: PrePublishCheckResult | null): QualityCheckStatus => {
    if (!result) {
      return 'unchecked'
    }

    if (result.blockingIssues.length > 0) {
      return 'blocked'
    }

    if (result.formatWarnings.length > 0) {
      return 'warning'
    }

    return 'pass'
  }

  const handleManualQualityCheck = async () => {
    setPageFeedback({ tone: 'info', message: '正在检查标题、正文结构和敏感内容…' })
    try {
      const result = await runPrePublishCheck()
      setPageFeedback({
        tone: result.pass ? 'success' : 'error',
        message: result.pass ? '检查通过，可推送微信草稿。' : '检查未通过，请先处理页面中的阻断项。',
      })
    } catch (error: any) {
      setPageFeedback({ tone: 'error', message: error?.message || '质检失败，请重试。' })
    }
  }

  const writingStyles = [
    { id: 'professional', name: '专业解读', icon: '📊', desc: '深度分析' },
    { id: 'casual', name: '轻松聊天', icon: '💬', desc: '亲和力强' },
    { id: 'story', name: '故事共鸣', icon: '📖', desc: '引人入胜' },
  ]


  // 出处清单：正文变化时轻量重抽（保留已确认状态）
  useEffect(() => {
    if (step !== 'preview' || !editingContent.trim()) {
      return
    }
    const next = extractSourceChecklist(editingContent)
    setSourceChecklist((prev) => {
      const prevMap = new Map(prev.map((item) => [`${item.kind}:${item.text}`, item]))
      return next.map((item) => {
        const key = `${item.kind}:${item.text}`
        const old = prevMap.get(key)
        return old ? { ...item, status: old.status } : item
      })
    })
  }, [editingContent, step])

  const handleGenerateTitles = async () => {
    if (!topic.trim()) {
      setPageFeedback({ tone: 'error', message: '请先输入清晰的文章主题。' })
      return
    }
    if (!aiProvider.trim()) {
      setPageFeedback({ tone: 'error', message: '请先在设置页配置 AI 提供商，并在写作台选择可用渠道。' })
      return
    }
    if (!aiModel.trim()) {
      setPageFeedback({ tone: 'error', message: '请先选择或填写用于写作的模型。' })
      return
    }

    setIsGenerating(true)
    setPageFeedback({ tone: 'info', message: '正在分析主题并生成标题候选…' })
    setActiveTitleScore(null)
    setQualityCheck(null)
    try {
      const titles = await generateTitles(topic, 5, aiModel, getAIRuntimeConfig())
      const normalizedTitles = normalizeTitles(titles)
      if (normalizedTitles.length === 0) {
        throw new Error('AI 未返回有效标题，请调整主题后重试')
      }
      setGeneratedTitles(normalizedTitles)
      // 默认只选第一个（最高分/最靠前）：推理网关单次生成 1~3 分钟，
      // A/B 双版顺序生成等于双倍等待；需要对比时用户可再勾选第二个。
      setSelectedTitleCandidates(normalizedTitles.slice(0, 1).map((item) => item.title))
      setStep('titles')
      setPageFeedback({ tone: 'success', message: `已生成 ${normalizedTitles.length} 个标题，默认选中第一个；如需 A/B 对比可再勾选一个。` })
    } catch (error) {
      const message = error instanceof Error ? error.message : '生成标题失败'
      setPageFeedback({ tone: 'error', message, action: 'retry-titles' })
    } finally {
      setIsGenerating(false)
    }
  }

  const handleSelectTitle = async (title: string) => {
    handleTitleCandidatesToggle(title)
  }

  const persistDraft = async (silent = false, contentOverride?: string): Promise<number> => {
    if (!generatedContent) {
      throw new Error('请先生成正文内容')
    }

    const draftContent = contentOverride ?? editingContent
    const snapshot = createServerDraftSnapshot({
      topic,
      title: generatedContent.title,
      summary: generatedContent.summary || '',
      content: draftContent,
      sourceUrl: articleSourceUrl,
      coverImageUrl,
      gzhTheme,
    })
    // status / quality_check_* / wechat_draft_id 为服务端字段，禁止浏览器写入（extra=forbid）

    if (isEditMode && editArticleId) {
      await enqueueServerUpdate(async () => {
        await updateArticle(editArticleId, {
          title: snapshot.title,
          content: snapshot.content,
          summary: snapshot.summary,
          source_topic: snapshot.topic.trim(),
          source_url: snapshot.sourceUrl.trim(),
          cover_image_url: snapshot.coverImageUrl,
          image_provider: getSelectedImageProvider(),
          image_style: 'auto',
          gzh_theme: snapshot.gzhTheme,
        })
      })
      const fingerprint = buildServerDraftFingerprint(snapshot)
      lastServerDraftFingerprintRef.current = fingerprint
      currentServerDraftFingerprintRef.current = fingerprint
      restoredServerBackupPendingRef.current = false
      setServerSaveStatus('saved')
      setServerSavedAt(new Date().toISOString())
      try { window.localStorage.removeItem(`${SERVER_EDIT_BACKUP_KEY_PREFIX}${editArticleId}`) } catch { /* ignore */ }

      window.localStorage.removeItem(ARTICLE_CREATE_DRAFT_KEY)
      setDraftStatus('idle')
      setDraftSavedAt('')
      if (!silent) {
        setPageFeedback({ tone: 'success', message: '文章草稿已保存。' })
      }
      return editArticleId
    }

    const article = await createArticle({
      title: snapshot.title,
      content: snapshot.content,
      summary: snapshot.summary,
      source_topic: snapshot.topic.trim() || undefined,
      source_url: snapshot.sourceUrl.trim() || undefined,
      generate_cover_image: generateCoverImage,
      image_provider: getSelectedImageProvider(),
      image_style: 'auto',
      gzh_theme: snapshot.gzhTheme,
    })

    setEditArticleId(article.id)
    setIsEditMode(true)
    const fingerprint = buildServerDraftFingerprint(snapshot)
    lastServerDraftFingerprintRef.current = fingerprint
    currentServerDraftFingerprintRef.current = fingerprint
    restoredServerBackupPendingRef.current = false
    setServerSaveStatus('saved')
    setServerSavedAt(new Date().toISOString())

    window.localStorage.removeItem(ARTICLE_CREATE_DRAFT_KEY)
    setDraftStatus('idle')
    setDraftSavedAt('')
    if (!silent) {
      setPageFeedback({ tone: 'success', message: '文章草稿已保存。' })
    }

    return article.id
  }

  const handleSaveDraft = async () => {
    setIsSaving(true)
    try {
      await persistDraft(false)
    } catch (error: any) {
      if (isEditMode) setServerSaveStatus('error')
      setPageFeedback({ tone: 'error', message: `保存失败：${error?.message || '未知错误'}` })
    } finally {
      setIsSaving(false)
    }
  }

  const handleAutoGenerateImages = async () => {
    if (!generatedContent) {
      setPageFeedback({ tone: 'error', message: '请先生成正文内容。' })
      return
    }

    if (hasInlineImage(editingContent)) {
      setPageFeedback({ tone: 'info', message: '正文已经包含配图，无需重复生成。' })
      return
    }

    setIsSaving(true)
    setPageFeedback({ tone: 'info', message: '正在保存草稿并生成正文配图，请稍候…' })
    try {
      const articleId = await persistDraft(true, editingContent)
      await autoGenerateImagesForArticle(articleId, editingContent)
      await runPrePublishCheck()
      setPageFeedback({ tone: 'success', message: '自动配图完成，已重新执行推草稿前检查。' })
    } catch (error: any) {
      setPageFeedback({ tone: 'error', message: `自动配图失败：${error?.message || '未知错误'}` })
    } finally {
      setIsSaving(false)
    }
  }

  const handlePublish = async () => {
    const pendingSources = countPendingSourceChecks(sourceChecklist)
    const confirmMsg = pendingSources > 0
      ? `还有 ${pendingSources} 条出处未确认（仅提醒）。\n确定推送到微信公众号【草稿箱】吗？\n不会自动正式群发，正式发布请稍后在微信后台操作。`
      : '确定推送到微信公众号【草稿箱】吗？\n不会自动正式群发，正式发布请稍后在微信后台操作。'
    if (!confirm(confirmMsg)) return
    if (!generatedContent) {
      setPageFeedback({ tone: 'error', message: '请先生成正文内容。' })
      return
    }

    setPageFeedback({ tone: 'info', message: '正在执行推草稿前检查…' })

    emitTrackingEvent('handlePublish_attempt', {
      has_quality_check: Boolean(qualityCheck),
      quality_check_status: resolveQualityCheckStatus(qualityCheck),
    })

    setIsSaving(true)
    try {
      const checkResult = await runPrePublishCheck()
      if (checkResult.blockingIssues.length > 0) {
        emitTrackingEvent('handlePublish_interrupted', {
          interrupt_reason: 'blocking_issues',
          blocking_issue_count: checkResult.blockingIssues.length,
        })
        setPageFeedback({
          tone: 'error',
          message: `推草稿前检查未通过：${checkResult.blockingIssues.join('；')}`,
        })
        return
      }

      const shouldSkipImageWarning = autoGenerateInlineImages && !hasInlineImage(editingContent)
      const effectiveWarnings = shouldSkipImageWarning
        ? checkResult.formatWarnings.filter((item) => item !== MISSING_IMAGE_WARNING)
        : checkResult.formatWarnings

      if (effectiveWarnings.length > 0) {
        const proceed = confirm(
          `质检发现以下优化项：\n${effectiveWarnings.map((item) => `- ${item}`).join('\n')}\n\n是否仍要继续推送微信草稿？`
        )
        if (!proceed) {
          emitTrackingEvent('handlePublish_interrupted', {
            interrupt_reason: 'warnings_not_accepted',
            warning_count: effectiveWarnings.length,
          })
          return
        }
      }

      let contentForPublish = editingContent
      if (checkResult.hasSensitive && checkResult.filteredContent) {
        const confirmReplace = confirm(`检测到 ${checkResult.sensitiveCount} 处敏感词，是否自动替换后继续推送微信草稿？`)
        if (!confirmReplace) {
          emitTrackingEvent('handlePublish_interrupted', {
            interrupt_reason: 'sensitive_words_not_replaced',
            sensitive_count: checkResult.sensitiveCount,
          })
          return
        }
        contentForPublish = checkResult.filteredContent
        handleContentChange(contentForPublish)
      }

      const articleId = await persistDraft(true, contentForPublish)
      let imageDegraded = false

      if (autoGenerateInlineImages && !hasInlineImage(contentForPublish)) {
        try {
          const generatedImages = await autoGenerateImagesForArticle(articleId, contentForPublish)
          contentForPublish = generatedImages.content
        } catch (error: unknown) {
          const errorMessage = getErrorMessage(error, '未知错误')
          const proceedWithoutImages = confirm(
            `自动配图失败：${errorMessage}\n\n是否继续推送微信草稿（不带正文配图）？`
          )
          if (!proceedWithoutImages) {
            emitTrackingEvent(
              'handlePublish_interrupted',
              {
                interrupt_reason: 'image_generation_failed_abort',
                error_message: errorMessage,
              },
              {
                articleId,
                content: contentForPublish,
              }
            )
            return
          }

          imageDegraded = true
          emitTrackingEvent(
            'handlePublish_image_degraded',
            {
              degrade_reason: 'image_generation_failed_continue',
              error_message: errorMessage,
            },
            {
              articleId,
              content: contentForPublish,
            }
          )
        }
      }

      const summaryForPublish = sanitizeSummary(
        generatedContent.summary || '',
        contentForPublish,
        topic
      )

      let complianceResult: PublishComplianceResult | null = null
      try {
        const complianceResponse = await checkPublishCompliance({
          title: generatedContent.title,
          content: contentForPublish,
          summary: summaryForPublish,
        })
        complianceResult = complianceResponse?.result || null
      } catch (error: unknown) {
        const errorMessage = getErrorMessage(error, '推草稿前资质检查失败')
        emitTrackingEvent(
          'handlePublish_interrupted',
          {
            interrupt_reason: 'compliance_gate_check_failed',
            error_message: errorMessage,
          },
          {
            articleId,
            summary: summaryForPublish,
            content: contentForPublish,
          }
        )
        setPageFeedback({ tone: 'error', message: `推草稿前资质检查失败：${errorMessage}。已阻止推送。` })
        return
      }

      if (complianceResult) {
        emitTrackingEvent(
          'publishCompliance_checked',
          {
            risk_level: complianceResult.risk_level,
            block_publish: complianceResult.block_publish,
            warning_count: complianceResult.warnings.length,
            triggered_rule_count: complianceResult.triggered_rules.length,
          },
          {
            articleId,
            summary: summaryForPublish,
            content: contentForPublish,
          }
        )

        if (complianceResult.block_publish) {
          emitTrackingEvent(
            'handlePublish_interrupted',
            {
              interrupt_reason: 'compliance_gate_blocked',
              blocking_issue_count: complianceResult.blocking_issues.length,
              required_qualification_count: complianceResult.required_qualifications.length,
            },
            {
              articleId,
              summary: summaryForPublish,
              content: contentForPublish,
            }
          )
          setPageFeedback({ tone: 'error', message: buildComplianceGateMessage(complianceResult) })
          return
        }

        if (complianceResult.warnings.length > 0) {
          const proceedWithWarning = confirm(
            `资质闸门检测到风险预警：\n${complianceResult.warnings.map((item) => `- ${item}`).join('\n')}\n\n是否仍继续推送微信草稿？`
          )
          if (!proceedWithWarning) {
            emitTrackingEvent(
              'handlePublish_interrupted',
              {
                interrupt_reason: 'compliance_gate_warning_rejected',
                warning_count: complianceResult.warnings.length,
              },
              {
                articleId,
                summary: summaryForPublish,
                content: contentForPublish,
              }
            )
            return
          }
        }
      }

      const result = await publishArticleToWechatDraft(articleId, gzhTheme)

      if (!result.success) {
        emitTrackingEvent(
          'handlePublish_failure',
          {
            failure_stage: 'publish_response',
            image_degraded: imageDegraded,
            error_message: '推草稿响应异常',
          },
          {
            articleId,
            summary: summaryForPublish,
            content: contentForPublish,
          }
        )
        setPageFeedback({ tone: 'error', message: '推草稿响应异常，请检查公众号配置后重试。' })
        return
      }

      // wechat_draft_id 由按文章 ID 发布接口回写，勿再经 updateArticle 提交
      emitTrackingEvent(
        'handlePublish_success',
        {
          draft_id: result.draft_id,
          image_degraded: imageDegraded,
        },
        {
          articleId,
          summary: summaryForPublish,
          content: contentForPublish,
        }
      )
      window.localStorage.removeItem(ARTICLE_CREATE_DRAFT_KEY)
      setDraftStatus('idle')
      setDraftSavedAt('')
      setPageFeedback({ tone: 'success', message: `已推送到微信草稿箱（${result.draft_id}）。正式发布请在微信后台操作。` })
    } catch (error: unknown) {
      const errorMessage = getErrorMessage(error, '未知错误')
      emitTrackingEvent('handlePublish_failure', {
        failure_stage: 'exception',
        error_message: errorMessage,
      })
      setPageFeedback({ tone: 'error', message: `推送微信草稿失败：${errorMessage}` })
    } finally {
      setIsSaving(false)
    }
  }

  const getScoreColor = (score: number) => {
    if (score >= 90) return 'text-emerald-600'
    if (score >= 80) return 'text-blue-600'
    if (score >= 70) return 'text-amber-600'
    return 'text-slate-500'
  }

  const getScoreBgColor = (score: number) => {
    if (score >= 90) return 'bg-emerald-500'
    if (score >= 80) return 'bg-blue-500'
    if (score >= 70) return 'bg-amber-500'
    return 'bg-slate-400'
  }

  const clearLocalDraft = () => {
    window.localStorage.removeItem(ARTICLE_CREATE_DRAFT_KEY)
    window.localStorage.removeItem(ARTICLE_CREATE_HISTORY_KEY)
    setDraftHistory([])
    setDraftStatus('idle')
    setDraftSavedAt('')
    setPageFeedback({ tone: 'success', message: '本地临时草稿与版本历史已清除。' })
  }

  const resetWorkspace = () => {
    setStep('input')
    setIsEditMode(false)
    setEditArticleId(null)
    setSelectedTitleCandidates([])
    setTopic('')
    setGeneratedTitles([])
    setGeneratedContent(null)
    setContentVariants([])
    setActiveVariantKey(null)
    setEditingContent('')
    setCoverImageUrl('')
    setNewsSource(null)
    setTitleScores({})
    setActiveTitleScore(null)
    setQualityCheck(null)
    setSourceChecklist([])
    setDraftStatus('idle')
    setDraftSavedAt('')
    window.localStorage.removeItem(ARTICLE_CREATE_DRAFT_KEY)
    window.localStorage.removeItem(ARTICLE_CREATE_HISTORY_KEY)
    setDraftHistory([])
  }

  const handleDeleteDraft = async () => {
    const hasServerDraft = typeof editArticleId === 'number'
    const hasLocalContent = Boolean(
      topic.trim()
      || editingContent.trim()
      || generatedContent
      || generatedTitles.length > 0
      || draftStatus !== 'idle',
    )
    if (!hasServerDraft && !hasLocalContent) {
      setPageFeedback({ tone: 'info', message: '当前没有可删除的草稿内容。' })
      return
    }

    const confirmText = hasServerDraft
      ? '确定删除当前草稿吗？已保存到数据库的文章会一并删除，且不可恢复。'
      : '确定清空当前写作台内容吗？本地临时稿会一起清除。'
    if (!confirm(confirmText)) return

    setIsDeleting(true)
    try {
      if (hasServerDraft) {
        await deleteArticle(editArticleId)
      }
      resetWorkspace()
      setPageFeedback({
        tone: 'success',
        message: hasServerDraft ? '草稿已删除，已返回空白写作台。' : '写作台内容已清空。',
      })
      if (hasServerDraft) {
        router.replace('/articles')
      }
    } catch (error: any) {
      setPageFeedback({ tone: 'error', message: `删除失败：${error?.message || '未知错误'}` })
    } finally {
      setIsDeleting(false)
    }
  }

  const handleFeedbackAction = () => {
    if (pageFeedback?.action === 'retry-titles') {
      void handleGenerateTitles()
      return
    }
    if (pageFeedback?.action === 'retry-content') {
      if (step !== 'titles') setStep('titles')
      void generateContentFromCandidates()
      return
    }
    if (pageFeedback?.action === 'retry-load' && editArticleId) {
      void loadArticle(editArticleId)
    }
  }

  const activeProvider = aiProviders.find((item) => item.provider === aiProvider)
  const activeProviderLabel = activeProvider?.name || aiProvider || '未选择提供商'
  const activeModelLabel = (aiModel.trim() || activeProvider?.model || '默认模型').split('[', 1)[0].trim()
  const activeStyle = writingStyles.find((style) => style.id === writingStyle)
  const activeImageProvider = getSelectedImageProvider()
  const activeImageProviderLabel = imageProviders.find((provider) => provider.provider_type === activeImageProvider)?.name || activeImageProvider
  const toggleFocusMode = (next?: boolean) => {
    setFocusMode((prev) => {
      const enabled = typeof next === 'boolean' ? next : !prev
      setWorkbenchFocusMode(enabled)
      return enabled
    })
  }

  const focusWorkbenchTarget = (target: WorkbenchScrollTarget) => {
    if (target === 'meta' || target === 'cover' || target === 'images' || target === 'summary') {
      setMetaOpen(true)
    }
    setHighlightTarget(target)
    window.setTimeout(() => {
      const el = document.querySelector(`[data-workbench-target="${target}"]`) as HTMLElement | null
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }
    }, 40)
    window.setTimeout(() => setHighlightTarget((cur) => (cur === target ? null : cur)), 1400)
  }

  const handleQualityIssueClick = (text: string) => {
    focusWorkbenchTarget(resolveWorkbenchTargetFromIssue(text))
  }

  const pushHistorySnapshot = (source: 'auto' | 'manual' | 'restore' = 'manual') => {
    if (typeof window === 'undefined') return
    const entry = createDraftHistoryEntry({
      source,
      step,
      topic,
      title: generatedContent?.title || topic || '',
      summary: generatedContent?.summary || '',
      content: editingContent || generatedContent?.content || '',
    })
    setDraftHistory((prev) => {
      const next = appendDraftHistory(prev, entry, MAX_DRAFT_HISTORY)
      window.localStorage.setItem(ARTICLE_CREATE_HISTORY_KEY, JSON.stringify(next))
      return next
    })
    if (source === 'manual') {
      setPageFeedback({ tone: 'success', message: '已保存本地版本快照。' })
    }
  }

  const restoreHistoryEntry = (entry: DraftHistoryEntry) => {
    if (!confirm('恢复此本地版本？当前未快照的修改会被覆盖（可先点「存快照」）。')) return
    // 恢复前把当前状态存一条 restore 锚点
    pushHistorySnapshot('restore')
    setTopic(entry.topic || entry.title || topic)
    setEditingContent(prepareContentForEditor(entry.content || '', editorMode))
    if (generatedContent) {
      setGeneratedContent({
        ...generatedContent,
        title: entry.title || generatedContent.title,
        summary: entry.summary || generatedContent.summary,
        content: entry.content || generatedContent.content,
      })
    } else {
      setGeneratedContent({
        title: entry.title || entry.topic || '未命名',
        summary: entry.summary || '',
        content: entry.content || '',
        qualityScore: 80,
      })
    }
    setStep(entry.step || 'preview')
    setQualityCheck(null)
    setPageFeedback({ tone: 'success', message: `已恢复 ${getDraftAgeLabel(entry.savedAt)} 的本地版本。` })
    focusWorkbenchTarget('content')
  }



  const titleLimit = describeCharLimit(generatedContent?.title?.length || 0, WECHAT_TITLE_SOFT_LIMIT)
  const summaryLimit = describeCharLimit((generatedContent?.summary || '').length, WECHAT_SUMMARY_SOFT_LIMIT)
  const previewHtml = prepareContentForEditor(editingContent, 'rich')


  const plainContentLength = toPlainText(editingContent).length


  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      const tag = (target?.tagName || '').toLowerCase()
      const typing = tag === 'input' || tag === 'textarea' || Boolean(target?.isContentEditable)

      if (event.key === 'Escape' && focusMode) {
        event.preventDefault()
        toggleFocusMode(false)
        return
      }

      const mod = event.metaKey || event.ctrlKey
      if (!mod) return

      // Ctrl/Cmd+S 保存
      if (event.key.toLowerCase() === 's') {
        if (step !== 'preview') return
        event.preventDefault()
        if (!isSaving && !isDeleting) void handleSaveDraft()
        return
      }

      // Ctrl/Cmd+Enter 质检
      if (event.key === 'Enter') {
        if (step !== 'preview') return
        event.preventDefault()
        if (!isSaving && !isDeleting && !isQualityChecking) void handleManualQualityCheck()
        return
      }

      // Ctrl/Cmd+. 切换专注模式
      if (event.key === '.') {
        if (typing && !event.metaKey && !event.ctrlKey) return
        event.preventDefault()
        toggleFocusMode()
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [focusMode, step, isSaving, isDeleting, isQualityChecking])

  useEffect(() => {
    return () => {
      setWorkbenchFocusMode(false)
    }
  }, [])

  return (
    <div className="min-h-full bg-slate-50/80 pb-24 lg:pb-8">
      {/* 页内工具栏：保留全局 Header，此处只放写作操作 */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/90 backdrop-blur-md">
        <div className="mx-auto max-w-[1400px] px-3 sm:px-5">
          <div className="flex min-h-14 items-center justify-between gap-2 py-2">
            <div className="flex min-w-0 items-center gap-2 sm:gap-3">
              <a href="/articles" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-800" aria-label="返回草稿箱">
                <ArrowLeft className="h-4 w-4" />
              </a>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="truncate text-base font-semibold text-slate-900 sm:text-lg">
                    {isEditMode ? '编辑文章' : 'AI 创作工作台'}
                  </h1>
                  {newsSource && (
                    <span className="hidden rounded-md bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-600 sm:inline">
                      热点 · {newsSource.source || '未知'}
                    </span>
                  )}
                </div>
                {!isEditMode && draftStatus !== 'idle' && draftSavedAt && (
                  <p className="mt-0.5 flex items-center gap-1 text-[11px] text-slate-500">
                    <Clock3 className="h-3 w-3" />
                    {draftStatus === 'restored' ? '已恢复本地草稿' : getDraftAgeLabel(draftSavedAt)}
                  </p>
                )}
                {isEditMode && serverSaveStatus !== 'idle' && (
                  <p
                    className={`mt-0.5 flex items-center gap-1 text-[11px] ${
                      serverSaveStatus === 'error'
                        ? 'text-rose-600'
                        : serverSaveStatus === 'dirty' || serverSaveStatus === 'saving'
                          ? 'text-amber-600'
                          : 'text-slate-500'
                    }`}
                    aria-live="polite"
                  >
                    {serverSaveStatus === 'saving' ? <Loader2 className="h-3 w-3 animate-spin" /> : <Clock3 className="h-3 w-3" />}
                    {serverSaveStatus === 'dirty' && '有未保存修改'}
                    {serverSaveStatus === 'saving' && '正在自动保存'}
                    {serverSaveStatus === 'error' && '自动保存失败，本地备份已保留'}
                    {serverSaveStatus === 'saved' && (serverSavedAt ? getDraftAgeLabel(serverSavedAt) : '已保存')}
                  </p>
                )}
              </div>
            </div>

            <div className="hidden items-center justify-end gap-1.5 md:flex lg:gap-2">
              <button
                type="button"
                onClick={() => toggleFocusMode()}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors ${
                  focusMode
                    ? 'bg-night text-white hover:bg-night/90'
                    : 'text-slate-600 hover:bg-slate-100'
                }`}
                title={focusMode ? '退出专注模式 (Esc / Ctrl+.)' : '专注模式 (Ctrl+.)'}
              >
                {focusMode ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
                <span className="hidden xl:inline">{focusMode ? '退出专注' : '专注'}</span>
              </button>
              <button
                type="button"
                onClick={() => void handleDeleteDraft()}
                disabled={isSaving || isDeleting}
                className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-sm font-medium text-rose-600 transition-colors hover:bg-rose-50 disabled:opacity-50"
                title={editArticleId ? '删除草稿' : '清空内容'}
              >
                {isDeleting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
                <span className="hidden xl:inline">{editArticleId ? '删除' : '清空'}</span>
              </button>
              {step === 'preview' && (
                <>
                  <button
                    type="button"
                    onClick={handleManualQualityCheck}
                    disabled={isSaving || isDeleting || isQualityChecking}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-700 transition-colors hover:bg-emerald-100 disabled:opacity-50"
                  >
                    {isQualityChecking ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                    质检
                  </button>
                  <button
                    type="button"
                    onClick={handleAutoGenerateImages}
                    disabled={isSaving || isDeleting || isQualityChecking || isAutoGeneratingImages}
                    className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-night transition-colors hover:bg-brand-soft disabled:opacity-50"
                  >
                    {isAutoGeneratingImages ? <Loader2 className="h-4 w-4 animate-spin" /> : <ImageIcon className="h-4 w-4" />}
                    <span className="hidden lg:inline">{isAutoGeneratingImages ? '配图中' : '自动配图'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={handleSaveDraft}
                    disabled={isSaving || isDeleting}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-50"
                  >
                    {isSaving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                    保存
                  </button>
                  <button
                    type="button"
                    onClick={handlePublish}
                    disabled={isSaving || isDeleting}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-night px-3.5 py-2 text-sm font-semibold text-white shadow-sm shadow-night/20 transition-colors hover:bg-night/90 disabled:opacity-50"
                  >
                    <Send className="h-4 w-4" />
                    推微信草稿
                  </button>
                </>
              )}
            </div>

            <div className="relative md:hidden">
              <button
                type="button"
                onClick={() => setMobileMoreOpen((v) => !v)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600"
                aria-label="更多操作"
              >
                <MoreHorizontal className="h-4 w-4" />
              </button>
              {mobileMoreOpen && (
                <div className="absolute right-0 z-40 mt-2 w-44 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
                  <button type="button" className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-sm text-slate-700 hover:bg-slate-50" onClick={() => { setMobileMoreOpen(false); toggleFocusMode() }}>
                    {focusMode ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />} {focusMode ? '退出专注' : '专注模式'}
                  </button>
                  <button type="button" className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-sm text-rose-600 hover:bg-rose-50" onClick={() => { setMobileMoreOpen(false); void handleDeleteDraft() }}>
                    <Trash2 className="h-4 w-4" /> {editArticleId ? '删除草稿' : '清空内容'}
                  </button>
                  {step === 'preview' && (
                    <button type="button" className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-sm text-night hover:bg-brand-soft" onClick={() => { setMobileMoreOpen(false); void handleAutoGenerateImages() }}>
                      <ImageIcon className="h-4 w-4" /> 自动配图
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1400px] px-3 py-4 sm:px-5 sm:py-5">

        {pageFeedback && (
          <div className={`mb-5 flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${
            pageFeedback.tone === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : pageFeedback.tone === 'error'
                ? 'border-rose-200 bg-rose-50 text-rose-800'
                : 'border-blue-200 bg-blue-50 text-blue-800'
          }`} role="status">
            {pageFeedback.tone === 'success' ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> :
              pageFeedback.tone === 'error' ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /> :
                <Clock3 className="mt-0.5 h-4 w-4 shrink-0" />}
            <span className="min-w-0 flex-1 whitespace-pre-line">{pageFeedback.message}</span>
            {pageFeedback.action && (
              <button
                type="button"
                onClick={handleFeedbackAction}
                className="shrink-0 font-medium underline underline-offset-2 hover:no-underline"
              >
                {pageFeedback.action === 'retry-load' ? '重新加载' : '重试'}
              </button>
            )}
            <button
              type="button"
              onClick={() => setPageFeedback(null)}
              className="shrink-0 rounded-md p-0.5 opacity-60 hover:bg-black/5 hover:opacity-100"
              aria-label="关闭提示"
            >
              ×
            </button>
          </div>
        )}

        {/* 步骤指示器 */}
        {step === 'preview' && (
          <div className="flex items-center gap-1.5 mb-6">
            {[
              { id: 'input', label: '主题' },
              { id: 'titles', label: '标题' },
              { id: 'preview', label: '编辑' },
            ].map((s, index, arr) => {
              const isActive = step === s.id
              const isCompleted = arr.findIndex(x => x.id === step) > index
              return (
                <div key={s.id} className="flex items-center">
                  <div className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-all ${
                    isActive ? 'bg-night text-white' :
                    isCompleted ? 'bg-emerald-500 text-white' : 'bg-slate-100 text-slate-400'
                  }`}>
                    {isCompleted && <Check className="w-3.5 h-3.5" />}
                    {s.label}
                  </div>
                  {index < arr.length - 1 && (
                    <div className={`w-4 h-0.5 mx-1 ${isCompleted ? 'bg-emerald-500' : 'bg-slate-200'}`} />
                  )}
                </div>
              )
            })}
          </div>
        )}

        {/* 输入步骤 */}
        {step === 'input' && (
          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(340px,0.85fr)]">
            <section className="rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
              <div className="flex items-start justify-between gap-4">
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-night">
                    <Type className="h-4 w-4 text-white" />
                  </div>
                  <div>
                    <h2 className="font-semibold text-slate-900">定义创作任务</h2>
                    <p className="mt-0.5 text-xs text-slate-500">说明主题、目标读者和希望解决的问题，标题会更准确。</p>
                  </div>
                </div>
                {!isEditMode && draftStatus !== 'idle' && (
                  <button
                    type="button"
                    onClick={clearLocalDraft}
                    className="flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs text-slate-500 hover:bg-slate-100 hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    仅清本地缓存
                  </button>
                )}
              </div>

              {newsSource?.title && (
                <div className="mt-5 rounded-lg border border-orange-200 bg-orange-50 px-3 py-2 text-sm text-orange-800">
                  当前热点：{newsSource.title}
                </div>
              )}

              <textarea
                value={topic}
                onChange={(event) => setTopic(event.target.value)}
                placeholder="例如：面向内容运营负责人，分析 AI 大模型如何提升公众号选题和写作效率，并给出可执行的方法。"
                className="mt-5 h-64 w-full resize-none rounded-lg border border-slate-200 bg-slate-50 px-4 py-4 text-sm leading-7 text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-100"
                maxLength={1000}
              />

              <div className="mt-3 flex flex-col gap-3 border-t border-slate-100 pt-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="text-xs text-slate-500">
                  <span>{topic.trim().length} / 1000 字</span>
                  <span className="mx-2 text-slate-300">·</span>
                  <span>{draftStatus === 'saved' && draftSavedAt ? getDraftAgeLabel(draftSavedAt) : '输入会自动保存到本机'}</span>
                </div>
                <button
                  type="button"
                  onClick={handleGenerateTitles}
                  disabled={isGenerating || !topic.trim()}
                  className="flex min-h-10 items-center justify-center gap-2 rounded-lg bg-night px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-night/90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isGenerating ? (
                    <><Loader2 className="h-4 w-4 animate-spin" /> 正在生成标题</>
                  ) : (
                    <><Sparkles className="h-4 w-4" /> 生成标题候选</>
                  )}
                </button>
              </div>
            </section>

            <aside className="space-y-4 lg:sticky lg:top-24">
              <GenerationConfigPanel
                aiProviders={aiProviders}
                aiProvider={aiProvider}
                aiModel={aiModel}
                modelOptions={aiModelOptions}
                modelsLoading={aiModelsLoading}
                modelsError={aiModelsError}
                writingStyle={writingStyle}
                writingStyles={writingStyles}
                onProviderChange={handleAiProviderChange}
                onModelChange={setAiModel}
                onWritingStyleChange={setWritingStyle}
              />

              <section className="rounded-xl border border-slate-200 bg-white p-5">
                <h3 className="text-sm font-semibold text-slate-900">生成后处理</h3>
                <label className="mt-3 flex cursor-pointer items-start justify-between gap-4 rounded-lg bg-slate-50 px-3 py-3">
                  <span>
                    <span className="block text-sm font-medium text-slate-800">自动生成封面</span>
                    <span className="mt-0.5 block text-xs text-slate-500">首次保存草稿时生成文章封面。</span>
                  </span>
                  <input
                    type="checkbox"
                    checked={generateCoverImage}
                    onChange={(event) => setGenerateCoverImage(event.target.checked)}
                    className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600"
                  />
                </label>
                <label className="mt-2 flex cursor-pointer items-start justify-between gap-4 rounded-lg bg-slate-50 px-3 py-3">
                  <span>
                    <span className="block text-sm font-medium text-slate-800">推草稿前补正文配图（封面+3）</span>
                    <span className="mt-0.5 block text-xs text-slate-500">无图时自动生成：总模型 / 自测 / 对照；失败后可选择无图推草稿。</span>
                  </span>
                  <input
                    type="checkbox"
                    checked={autoGenerateInlineImages}
                    onChange={(event) => setAutoGenerateInlineImages(event.target.checked)}
                    className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600"
                  />
                </label>

                <label className="mt-3 block text-sm font-medium text-slate-700">
                  配图渠道
                  <input
                    list="image-provider-options"
                    value={imageProvider || activeImageProvider}
                    onChange={(event) => setImageProvider(event.target.value)}
                    placeholder="输入 provider_type，例如 pollinations"
                    className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100"
                  />
                </label>
                <datalist id="image-provider-options">
                  {imageProviders.map((provider) => (
                    <option key={provider.id} value={provider.provider_type}>
                      {provider.name}
                    </option>
                  ))}
                </datalist>

                <div className="mt-4 flex items-start gap-2 rounded-lg border border-slate-200 px-3 py-2.5 text-xs text-slate-600">
                  <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600" />
                  <span>写作：{activeProviderLabel} / {activeModelLabel} · 风格：{activeStyle?.name || '默认风格'} · 配图：{activeImageProviderLabel}。</span>
                </div>
              </section>
            </aside>
          </div>
        )}

        {/* 标题选择步骤 */}
        {step === 'titles' && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-night to-night-elevated flex items-center justify-center">
                  <FileText className="w-4 h-4 text-white" />
                </div>
                <div>
                  <h3 className="font-medium text-slate-900">选择标题</h3>
                  <p className="text-xs text-slate-500">勾选一个标题生成正文</p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleScoreSelectedTitles}
                  disabled={isScoringTitle || selectedTitleCandidates.length === 0}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm text-emerald-700 bg-emerald-50 hover:bg-emerald-100 disabled:opacity-50"
                >
                  {isScoringTitle ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ShieldCheck className="w-3.5 h-3.5" />}
                  智能评分
                </button>
                <button
                  onClick={handleGenerateTitles}
                  disabled={isGenerating}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm text-night bg-brand-soft hover:bg-brand-muted disabled:opacity-50"
                >
                  {isGenerating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
                  重新生成
                </button>
                <button onClick={() => setStep('input')} className="px-3 py-1.5 rounded-lg text-sm text-slate-500 hover:bg-slate-100">
                  返回修改
                </button>
              </div>
            </div>

            <div className="mb-3 flex items-center gap-2 text-xs">
              <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">
                已选择 {selectedTitleCandidates.length} / 2
              </span>
              {selectedTitleCandidates.map((title, index) => (
                <span key={title} className="px-2 py-0.5 rounded-md bg-brand-soft text-night">
                  {index === 0 ? 'A' : 'B'} · {title}
                </span>
              ))}
            </div>
            
            <div className="space-y-2">
              {generatedTitles.map((item, index) => (
                <button
                  key={index}
                  onClick={() => handleSelectTitle(item.title)}
                  disabled={isGenerating}
                  className={`group w-full p-4 rounded-xl border transition-all text-left ${
                    selectedTitleCandidates.includes(item.title)
                      ? 'border-night/30 bg-brand-soft/50'
                      : 'border-slate-100 hover:border-night/30 hover:bg-brand-soft/50'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div className="w-7 h-7 rounded-lg bg-brand-muted text-night flex items-center justify-center font-medium text-sm">
                      {index + 1}
                    </div>
                    <div className="flex-1 min-w-0">
                      <h4 className="text-sm font-medium text-slate-900 group-hover:text-night truncate">
                        {item.title}
                      </h4>
                      <p className="text-xs text-slate-500 mt-0.5 truncate">{item.reason}</p>
                    </div>
                    {selectedTitleCandidates.includes(item.title) && (
                      <div className="px-2 py-1 rounded-md text-xs font-medium bg-brand-muted text-night">
                        {selectedTitleCandidates.indexOf(item.title) === 0 ? 'A' : 'B'}
                      </div>
                    )}
                    <div className={`px-2 py-1 rounded-md text-xs font-medium ${
                      item.score >= 90 ? 'bg-emerald-50 text-emerald-600' :
                      item.score >= 80 ? 'bg-blue-50 text-blue-600' :
                      'bg-amber-50 text-amber-600'
                    }`}>
                      {item.score}分
                    </div>
                    <ChevronRight className="w-4 h-4 text-slate-300 group-hover:text-star-trail transition-colors" />
                  </div>
                </button>
              ))}
            </div>

            <div className="mt-4 flex justify-end">
              <button
                onClick={generateContentFromCandidates}
                disabled={isGenerating || selectedTitleCandidates.length === 0}
                className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-night to-night-elevated text-white text-sm font-medium hover:opacity-90 disabled:opacity-50"
              >
                {isGenerating ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    生成中...
                  </>
                ) : (
                  <>
                    <Wand2 className="w-4 h-4" />
                    生成正文
                  </>
                )}
              </button>
            </div>
          </div>
        )}

        {/* 预览编辑步骤：桌面双栏 / 移动单列 */}
        {step === 'preview' && generatedContent && (
          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(300px,340px)] xl:grid-cols-[minmax(0,1fr)_minmax(320px,380px)] lg:gap-5">
            <div className="min-w-0 space-y-4">
              <section
                data-workbench-target="title"
                className={`rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm sm:p-5 transition-shadow ${
                  highlightTarget === 'title' ? 'ring-2 ring-starlight/50 shadow-night/10' : ''
                }`}
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FileText className="h-4 w-4 text-star-trail" />
                    <label className="text-sm font-medium text-slate-700">文章标题</label>
                    <span className={`text-[11px] ${
                      titleLimit.tone === 'over' ? 'font-medium text-rose-600' :
                      titleLimit.tone === 'warn' ? 'font-medium text-amber-600' : 'text-slate-400'
                    }`}>
                      {titleLimit.label}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={handleScoreCurrentTitle}
                      disabled={isScoringTitle}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
                    >
                      {isScoringTitle ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                      评分
                    </button>
                    <button
                      type="button"
                      onClick={handleOptimizeCurrentTitle}
                      disabled={isScoringTitle}
                      className="inline-flex items-center gap-1 rounded-lg bg-brand-soft px-2.5 py-1.5 text-xs font-medium text-night hover:bg-brand-muted disabled:opacity-50"
                    >
                      {isScoringTitle ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                      优化标题
                    </button>
                  </div>
                </div>

                <input
                  type="text"
                  value={generatedContent.title}
                  onChange={(e) => handleTitleChange(e.target.value)}
                  className={`w-full rounded-xl border bg-slate-50/80 px-3.5 py-2.5 text-base font-semibold text-slate-900 transition-colors focus:bg-white focus:outline-none focus:ring-2 sm:text-lg ${
                    titleLimit.tone === 'over'
                      ? 'border-rose-300 focus:border-rose-400 focus:ring-rose-100'
                      : 'border-slate-200 focus:border-night/50 focus:ring-starlight/25'
                  }`}
                />
                {titleLimit.tone !== 'ok' && (
                  <p className={`mt-1.5 text-[11px] ${titleLimit.tone === 'over' ? 'text-rose-600' : 'text-amber-600'}`}>
                    公众号标题建议 ≤ {WECHAT_TITLE_SOFT_LIMIT} 字，过长会在列表中被截断。
                  </p>
                )}

                {activeTitleScore && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-emerald-700">评分 {Math.round(activeTitleScore.score)}</span>
                    <span className="rounded-md bg-blue-50 px-2 py-0.5 text-blue-700">点击率 {Math.round(activeTitleScore.click_rate)}%</span>
                    <span className="min-w-0 truncate text-slate-500">{activeTitleScore.analysis}</span>
                  </div>
                )}

                {(activeTitleScore?.suggestions?.length ?? 0) > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {(activeTitleScore?.suggestions ?? []).slice(0, 3).map((item) => (
                      <span key={item} className="rounded-md bg-slate-100 px-2 py-1 text-[11px] text-slate-600">{item}</span>
                    ))}
                  </div>
                )}

                {contentVariants.length > 1 && (
                  <div className="mt-3 rounded-xl border border-brand-muted bg-brand-soft/60 p-2.5">
                    <div className="mb-1.5 text-[11px] text-night">A/B 版本切换</div>
                    <div className="flex flex-wrap gap-1.5">
                      {contentVariants.map((variant) => (
                        <button
                          key={variant.key}
                          type="button"
                          onClick={() => handleVariantSwitch(variant.key)}
                          className={`max-w-full truncate rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors ${
                            activeVariantKey === variant.key
                              ? 'bg-night text-white'
                              : 'border border-night/20 bg-white text-night hover:bg-brand-soft'
                          }`}
                        >
                          {variant.key} · {variant.title}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <button
                  type="button"
                  onClick={() => setMetaOpen((v) => !v)}
                  className="mt-3 flex w-full items-center justify-between rounded-xl border border-slate-200 bg-slate-50/70 px-3 py-2 text-left text-sm text-slate-600 transition-colors hover:bg-slate-100"
                >
                  <span className="flex items-center gap-2">
                    <Settings2 className="h-4 w-4 text-slate-400" />
                    封面 · 摘要 · 配图设置
                  </span>
                  <ChevronDown className={`h-4 w-4 text-slate-400 transition-transform ${metaOpen ? 'rotate-180' : ''}`} />
                </button>

                {metaOpen && (
                  <div
                    data-workbench-target="meta"
                    className={`mt-3 space-y-3 rounded-xl border border-slate-100 bg-slate-50/50 p-3 transition-shadow ${
                      highlightTarget === 'meta' || highlightTarget === 'cover' || highlightTarget === 'images' || highlightTarget === 'summary'
                        ? 'ring-2 ring-starlight/50'
                        : ''
                    }`}
                  >
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div data-workbench-target="cover">
                        <div className="mb-1.5 flex items-center justify-between">
                          <div className="flex items-center gap-1.5 text-xs text-slate-500">
                            <ImageIcon className="h-3.5 w-3.5" />
                            封面图
                          </div>
                          {isEditMode && (
                            <button
                              type="button"
                              onClick={async () => {
                                if (!confirm('确定要重新生成封面图吗？') || !editArticleId) return
                                setIsGenerating(true)
                                try {
                                  const result = await apiFetch(`${API_URL}/api/articles/${editArticleId}/generate-cover`, {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify({ topic: generatedContent.title, style: 'auto', provider: getSelectedImageProvider() })
                                  })
                                  if (result.ok) {
                                    const data = await result.json()
                                    setCoverImageUrl(data.cover_image_url)
                                    setPageFeedback({ tone: 'success', message: '封面图生成成功。' })
                                  } else {
                                    setPageFeedback({ tone: 'error', message: '封面图生成失败。' })
                                  }
                                } catch {
                                  setPageFeedback({ tone: 'error', message: '封面图生成失败。' })
                                } finally {
                                  setIsGenerating(false)
                                }
                              }}
                              disabled={isGenerating}
                              className="inline-flex items-center gap-1 rounded-md bg-brand-soft px-2 py-1 text-[11px] font-medium text-night hover:bg-brand-muted"
                            >
                              {isGenerating ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" />}
                              重生成
                            </button>
                          )}
                        </div>
                        {coverImageUrl ? (
                          <div className="group relative h-28 overflow-hidden rounded-xl">
                            <img src={coverImageUrl.startsWith('http') ? coverImageUrl : `${API_URL}/${coverImageUrl}`} alt="封面" className="h-full w-full object-cover" />
                            <div className="absolute inset-0 flex items-center justify-center bg-black/40 opacity-0 transition-opacity group-hover:opacity-100">
                              <button type="button" onClick={() => setCoverImageUrl('')} className="rounded-lg bg-white px-3 py-1 text-xs font-medium text-rose-500">删除</button>
                            </div>
                          </div>
                        ) : (
                          <div className="flex h-28 flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-slate-200 bg-white">
                            <ImageIcon className="h-5 w-5 text-slate-300" />
                            <p className="text-[11px] text-slate-400">暂无封面</p>
                          </div>
                        )}
                      </div>
                      <div data-workbench-target="summary">
                        <div className="mb-1.5 flex items-center justify-between text-xs text-slate-500">
                          <span className="inline-flex items-center gap-1.5"><BarChart3 className="h-3.5 w-3.5" />文章摘要</span>
                          <span className={
                            summaryLimit.tone === 'over' ? 'font-medium text-rose-600' :
                            summaryLimit.tone === 'warn' ? 'font-medium text-amber-600' : ''
                          }>{summaryLimit.label}</span>
                        </div>
                        <textarea
                          value={generatedContent.summary || ''}
                          onChange={(e) => handleSummaryChange(e.target.value)}
                          placeholder="输入文章摘要..."
                          className={`h-28 w-full resize-none rounded-xl border bg-white px-3 py-2 text-sm text-slate-700 focus:outline-none focus:ring-2 ${
                            summaryLimit.tone === 'over'
                              ? 'border-rose-300 focus:border-rose-400 focus:ring-rose-100'
                              : 'border-slate-200 focus:border-night/50 focus:ring-starlight/25'
                          }`}
                        />
                        {summaryLimit.tone !== 'ok' && (
                          <p className={`mt-1 text-[11px] ${summaryLimit.tone === 'over' ? 'text-rose-600' : 'text-amber-600'}`}>
                            摘要建议 ≤ {WECHAT_SUMMARY_SOFT_LIMIT} 字，便于分享卡片展示。
                          </p>
                        )}
                      </div>
                    </div>
                    <label data-workbench-target="images" className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700">
                      <input
                        type="checkbox"
                        checked={autoGenerateInlineImages}
                        onChange={(e) => setAutoGenerateInlineImages(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-night"
                      />
                      <span>
                        <span className="font-medium">推草稿前自动补正文配图（封面+3）</span>
                        <span className="mt-0.5 block text-xs text-slate-500">无图时自动生成封面与 3 张正文图（总模型 / 自测 / 对照）</span>
                      </span>
                    </label>
                    {isAutoGeneratingImages && (
                      <p className="flex items-center gap-1.5 text-xs text-night">
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        正在自动生成配图…
                      </p>
                    )}
                  </div>
                )}
              </section>

              <section
                data-workbench-target="content"
                className={`rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm sm:p-5 transition-shadow ${
                  highlightTarget === 'content' ? 'ring-2 ring-starlight/50 shadow-night/10' : ''
                }`}
              >
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <PenTool className="h-4 w-4 text-star-trail" />
                    <label className="text-sm font-medium text-slate-700">正文内容</label>
                    <span className={`text-[11px] ${
                      plainContentLength < WECHAT_BODY_SOFT_MIN || plainContentLength > WECHAT_BODY_SOFT_MAX
                        ? 'font-medium text-amber-600'
                        : 'text-slate-400'
                    }`}>
                      {plainContentLength} 字
                    </span>
                  </div>
                  <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                    <button
                      type="button"
                      onClick={() => handleEditorModeChange('rich')}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                        editorMode === 'rich' ? 'bg-white text-slate-800 shadow-sm' : 'text-slate-500 hover:text-slate-700'
                      }`}
                    >
                      富文本
                    </button>
                    <button
                      type="button"
                      onClick={() => handleEditorModeChange('plain')}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                        editorMode === 'plain' ? 'bg-white text-slate-800 shadow-sm' : 'text-slate-500 hover:text-slate-700'
                      }`}
                    >
                      Markdown
                    </button>
                  </div>
                </div>

                {(plainContentLength < WECHAT_BODY_SOFT_MIN || plainContentLength > WECHAT_BODY_SOFT_MAX) && (
                  <p className="mb-2 text-[11px] text-amber-600">
                    {plainContentLength < WECHAT_BODY_SOFT_MIN
                      ? `正文偏短（建议 ≥ ${WECHAT_BODY_SOFT_MIN} 字），阅读完成率可能偏低。`
                      : `正文偏长（建议 ≤ ${WECHAT_BODY_SOFT_MAX} 字），可考虑拆篇。`}
                  </p>
                )}
                <p className="mb-2 hidden text-[11px] text-slate-400 md:block">
                  快捷键：Ctrl/Cmd+S 保存 · Ctrl/Cmd+Enter 质检 · Ctrl/Cmd+. 专注 · Esc 退出专注
                </p>
                {editorMode === 'plain' && (
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setMarkdownSplit((v) => !v)}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
                        markdownSplit
                          ? 'bg-brand-muted text-night'
                          : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                      }`}
                    >
                      <Columns2 className="h-3.5 w-3.5" />
                      {markdownSplit ? '分屏预览开' : '分屏预览关'}
                    </button>
                    <span className="text-[11px] text-slate-400">左写 Markdown · 右实时预览</span>
                  </div>
                )}

                {editorMode === 'rich' ? (
                  <RichEditor
                    content={editingContent}
                    onChange={handleContentChange}
                    minHeightClassName="min-h-[min(56dvh,560px)]"
                  />
                ) : markdownSplit ? (
                  <div className="grid min-h-[min(56dvh,560px)] grid-cols-1 gap-3 lg:grid-cols-2">
                    <textarea
                      value={editingContent}
                      onChange={(e) => handleContentChange(e.target.value)}
                      className="min-h-[min(48dvh,480px)] w-full resize-y rounded-xl border border-slate-200 bg-slate-50/80 px-4 py-3 font-mono text-sm leading-7 text-slate-700 focus:border-night/50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-starlight/25 lg:min-h-full"
                      placeholder="在此编辑 Markdown 正文…"
                    />
                    <div className="min-h-[min(48dvh,480px)] overflow-y-auto rounded-xl border border-slate-200 bg-white px-4 py-3 lg:min-h-full">
                      <div className="mb-2 flex items-center gap-1 text-[11px] font-medium text-slate-500">
                        <Eye className="h-3.5 w-3.5" />
                        实时预览
                      </div>
                      <div
                        className="text-[15px] leading-7 text-slate-800 [&_a]:text-night [&_blockquote]:my-2 [&_blockquote]:border-l-2 [&_blockquote]:border-slate-200 [&_blockquote]:bg-slate-50 [&_blockquote]:px-3 [&_blockquote]:py-1 [&_h1]:my-2 [&_h1]:text-xl [&_h1]:font-semibold [&_h2]:my-2 [&_h2]:text-lg [&_h2]:font-semibold [&_h3]:my-2 [&_h3]:text-base [&_h3]:font-semibold [&_img]:my-2 [&_img]:max-w-full [&_img]:rounded [&_li]:my-0.5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:pl-5 [&_p]:my-2 [&_ul]:my-2 [&_ul]:list-disc [&_ul]:pl-5"
                        dangerouslySetInnerHTML={{
                          __html: editingContent.trim()
                            ? markdownToEditorHtml(editingContent)
                            : '<p style="color:#94a3b8;font-size:13px">预览将显示在这里</p>',
                        }}
                      />
                    </div>
                  </div>
                ) : (
                  <textarea
                    value={editingContent}
                    onChange={(e) => handleContentChange(e.target.value)}
                    className="min-h-[min(56dvh,560px)] w-full resize-y rounded-xl border border-slate-200 bg-slate-50/80 px-4 py-3 font-mono text-sm leading-7 text-slate-700 focus:border-night/50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-starlight/25"
                    placeholder="在此编辑 Markdown 正文…"
                  />
                )}

                {qualityCheck?.hasSensitive && (qualityCheck.sensitiveMatches?.length || 0) > 0 && (
                  <div className="mt-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-medium text-amber-800">正文敏感词高亮</span>
                      <button
                        type="button"
                        onClick={() => setShowSensitiveHighlight((v) => !v)}
                        className="text-[11px] font-medium text-amber-800 hover:underline"
                      >
                        {showSensitiveHighlight ? '收起' : '展开'}
                      </button>
                    </div>
                    {showSensitiveHighlight && (
                      <SensitiveHighlightView
                        content={editingContent}
                        matches={qualityCheck.sensitiveMatches}
                        onReplaceAll={applySensitiveReplacement}
                      />
                    )}
                  </div>
                )}
              </section>
            </div>

            <aside className="min-w-0 space-y-3 lg:sticky lg:top-[4.25rem] lg:max-h-[calc(100dvh-5.5rem)] lg:overflow-y-auto lg:pb-2">
              {generatedContent.qualityScore ? (
                <section className="rounded-2xl border border-brand-muted bg-gradient-to-br from-brand-soft to-brand-muted/80 p-4">
                  <div className="flex items-center gap-3">
                    <div className="min-w-[3.25rem] text-center">
                      <div className={`text-3xl font-bold tabular-nums ${getScoreColor(generatedContent.qualityScore)}`}>
                        {generatedContent.qualityScore}
                      </div>
                      <div className="text-[11px] font-medium text-slate-500">质量分</div>
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="h-2 overflow-hidden rounded-full bg-white/70">
                        <div
                          className={`h-full rounded-full transition-all ${getScoreBgColor(generatedContent.qualityScore)}`}
                          style={{ width: `${Math.min(100, generatedContent.qualityScore)}%` }}
                        />
                      </div>
                      <p className="mt-1.5 text-xs text-slate-600">
                        {generatedContent.qualityScore >= 90 ? '质量较好，可推送微信草稿' :
                         generatedContent.qualityScore >= 80 ? '质量良好，建议微调' :
                         generatedContent.qualityScore >= 70 ? '质量尚可，建议优化' : '需要进一步修改'}
                      </p>
                    </div>
                  </div>
                </section>
              ) : null}

              <section className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <ShieldCheck className="h-4 w-4 text-amber-600" />
                    <h3 className="text-sm font-medium text-slate-800">出处检查</h3>
                  </div>
                  <span className="text-[11px] text-slate-500">
                    未确认 {countPendingSourceChecks(sourceChecklist)}/{sourceChecklist.length}
                  </span>
                </div>
                <p className="mb-2 text-[11px] text-slate-400">提醒项 · 不阻断推草稿</p>
                {sourceChecklist.length === 0 ? (
                  <p className="text-sm leading-6 text-slate-500">正文暂未识别到人名、典故、年份或引文。仍建议通读一遍。</p>
                ) : (
                  <ul className="max-h-64 space-y-2 overflow-y-auto pr-0.5">
                    {sourceChecklist.map((item) => (
                      <li key={item.id} className="rounded-xl border border-slate-100 bg-slate-50/80 px-2.5 py-2">
                        <div className="mb-1.5 flex items-start gap-1.5">
                          <span className="shrink-0 rounded bg-white px-1.5 py-0.5 text-[10px] text-slate-500 ring-1 ring-slate-200">
                            {sourceCheckKindLabel(item.kind)}
                          </span>
                          <button
                            type="button"
                            onClick={() => focusWorkbenchTarget('content')}
                            className="min-w-0 break-words text-left text-xs text-slate-800 hover:text-night hover:underline"
                            title="定位到正文"
                          >
                            {item.text}
                          </button>
                        </div>
                        <div className="flex items-center gap-1">
                          {([
                            ['ok', '对'],
                            ['edit', '改'],
                            ['drop', '删'],
                          ] as const).map(([status, label]) => (
                            <button
                              key={status}
                              type="button"
                              onClick={() =>
                                setSourceChecklist((prev) =>
                                  prev.map((row) => (row.id === item.id ? { ...row, status } : row)),
                                )
                              }
                              className={`rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                                item.status === status
                                  ? status === 'ok'
                                    ? 'bg-emerald-500 text-white'
                                    : status === 'edit'
                                      ? 'bg-amber-500 text-white'
                                      : 'bg-slate-700 text-white'
                                  : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-100'
                              }`}
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
                {countPendingSourceChecks(sourceChecklist) > 0 && (
                  <p className="mt-2 text-[11px] text-amber-700">
                    还有 {countPendingSourceChecks(sourceChecklist)} 条未确认，建议先扫一眼硬伤。
                  </p>
                )}
              </section>

              {qualityCheck && (
                <section className={`rounded-2xl border p-4 shadow-sm ${qualityCheck.pass ? 'border-emerald-100 bg-emerald-50/80' : 'border-amber-100 bg-amber-50/80'}`}>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      {qualityCheck.pass ? (
                        <ShieldCheck className="h-4 w-4 text-emerald-600" />
                      ) : (
                        <ShieldAlert className="h-4 w-4 text-amber-600" />
                      )}
                      <p className="text-sm font-medium text-slate-800">
                        {qualityCheck.pass ? '推草稿检查已通过' : '推草稿检查待处理'}
                      </p>
                    </div>
                    <p className="shrink-0 text-[10px] text-slate-500">
                      {new Date(qualityCheck.checkedAt).toLocaleString('zh-CN')}
                    </p>
                  </div>

                  {(qualityCheck.titleScore || qualityCheck.contentQuality) && (
                    <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                      {qualityCheck.contentQuality && (
                        <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-slate-700">
                          内容价值 {Math.round(qualityCheck.contentQuality.score)}
                        </span>
                      )}
                      {qualityCheck.titleScore && <>
                        <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-slate-700">
                          标题 {Math.round(qualityCheck.titleScore.score)}
                        </span>
                        <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-slate-700">
                          点击率 {Math.round(qualityCheck.titleScore.click_rate)}%
                        </span>
                      </>}
                    </div>
                  )}

                  {qualityCheck.blockingIssues.length > 0 && (
                    <div className="mt-2 space-y-1 text-xs text-rose-600">
                      {qualityCheck.blockingIssues.map((issue) => (
                        <button
                          key={issue}
                          type="button"
                          onClick={() => handleQualityIssueClick(issue)}
                          className="flex w-full items-start gap-1 rounded-md px-1 py-0.5 text-left hover:bg-rose-100/70"
                          title="点击定位到相关区域"
                        >
                          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                          <span className="underline decoration-rose-300 underline-offset-2">{issue}</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {qualityCheck.formatWarnings.length > 0 && (
                    <div className="mt-2 space-y-1 text-[11px] text-amber-800">
                      {qualityCheck.formatWarnings.map((warning) => (
                        <button
                          key={warning}
                          type="button"
                          onClick={() => handleQualityIssueClick(warning)}
                          className="block w-full rounded-md px-1 py-0.5 text-left hover:bg-amber-100/80"
                          title="点击定位到相关区域"
                        >
                          • <span className="underline decoration-amber-300 underline-offset-2">{warning}</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {qualityCheck.hasSensitive && qualityCheck.sensitiveCount > 0 && (
                    <div className="mt-2 flex flex-col gap-2 rounded-xl border border-amber-200 bg-white/80 px-2.5 py-2">
                      <p className="text-[11px] text-amber-700">
                        检测到 {qualityCheck.sensitiveCount} 处敏感词
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setShowSensitiveHighlight(true)
                            focusWorkbenchTarget('content')
                          }}
                          className="rounded-lg border border-amber-200 bg-white px-2.5 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-50"
                        >
                          查看高亮
                        </button>
                        <button
                          type="button"
                          onClick={applySensitiveReplacement}
                          className="rounded-lg bg-amber-100 px-2.5 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-200"
                        >
                          一键替换
                        </button>
                      </div>
                    </div>
                  )}
                </section>
              )}

              <GzhThemePanel
                themes={gzhThemes}
                value={gzhTheme}
                loading={gzhThemesLoading}
                rendering={themeRendering}
                validation={themeValidation}
                onChange={setGzhTheme}
                onRefresh={() => {
                  // 触发 effect：微调 theme 引用
                  setGzhTheme((prev) => prev)
                  const source = editingContent || generatedContent?.content || ''
                  if (!source.trim()) return
                  setThemeRendering(true)
                  convertWithGzhTheme(source, gzhTheme, true)
                    .then((result) => {
                      setThemedHtml(result.html || '')
                      setThemeValidation(
                        result.validation
                          ? {
                              pass: Boolean(result.validation.pass),
                              issues: result.validation.issues || [],
                              warnings: result.validation.warnings || [],
                            }
                          : null,
                      )
                    })
                    .catch(() => {
                      setThemedHtml(prepareContentForEditor(editingContent, 'rich'))
                    })
                    .finally(() => setThemeRendering(false))
                }}
              />

              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-600">预览与摘要</span>
                <button
                  type="button"
                  onClick={() => setShowWechatPreview((v) => !v)}
                  className="text-[11px] font-medium text-night hover:underline"
                >
                  {showWechatPreview ? '收起微信预览' : '展开微信预览'}
                </button>
              </div>

              {showWechatPreview && (
                <WechatPhonePreview
                  title={generatedContent.title}
                  summary={generatedContent.summary}
                  htmlContent={themedHtml || previewHtml}
                  coverImageUrl={coverImageUrl}
                  apiBaseUrl={API_URL}
                />
              )}

              <DraftHistoryPanel
                history={draftHistory}
                current={{
                  title: generatedContent.title,
                  summary: generatedContent.summary || '',
                  content: editingContent,
                }}
                onRestore={restoreHistoryEntry}
                onManualSnapshot={() => pushHistorySnapshot('manual')}
              />

              <section className="rounded-2xl border border-slate-200/90 bg-white p-4 text-xs text-slate-500 shadow-sm">
                <div className="mb-1.5 font-medium text-slate-700">发布摘要</div>
                <ul className="space-y-1 leading-5">
                  <li className={titleLimit.tone === 'over' ? 'text-rose-600' : ''}>
                    标题 {generatedContent.title.length}/{WECHAT_TITLE_SOFT_LIMIT} 字
                  </li>
                  <li className={summaryLimit.tone === 'over' ? 'text-rose-600' : ''}>
                    摘要 {(generatedContent.summary || '').length}/{WECHAT_SUMMARY_SOFT_LIMIT} 字
                  </li>
                  <li className={plainContentLength < WECHAT_BODY_SOFT_MIN || plainContentLength > WECHAT_BODY_SOFT_MAX ? 'text-amber-600' : ''}>
                    正文 {plainContentLength} 字
                  </li>
                  <li>封面 {coverImageUrl ? '已设置' : '未设置'}</li>
                  <li>自动配图 {autoGenerateInlineImages ? '开启' : '关闭'}</li>
                  <li>
                    排版主题{' '}
                    {gzhThemes.find((item) => item.id === gzhTheme)?.name || gzhTheme}
                    {themeRendering ? ' · 渲染中' : ''}
                  </li>
                  <li className="text-slate-400">快捷键 Ctrl/Cmd+S 保存 · Enter 质检</li>
                </ul>
              </section>
            </aside>
          </div>
        )}

        {/* 移动端固定操作条 */}
        {step === 'preview' && (
          <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200/90 bg-white/95 px-3 py-2.5 backdrop-blur md:hidden" style={{ paddingBottom: 'max(0.625rem, env(safe-area-inset-bottom))' }}>
            <div className="mx-auto flex max-w-lg items-center gap-2">
              <button
                type="button"
                onClick={handleManualQualityCheck}
                disabled={isSaving || isDeleting || isQualityChecking}
                className="inline-flex flex-1 items-center justify-center gap-1 rounded-xl bg-emerald-50 py-2.5 text-sm font-medium text-emerald-700 disabled:opacity-50"
              >
                {isQualityChecking ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                质检
              </button>
              <button
                type="button"
                onClick={handleSaveDraft}
                disabled={isSaving || isDeleting}
                className="inline-flex flex-1 items-center justify-center gap-1 rounded-xl border border-slate-200 bg-white py-2.5 text-sm font-medium text-slate-700 disabled:opacity-50"
              >
                <Save className="h-4 w-4" />
                保存
              </button>
              <button
                type="button"
                onClick={handlePublish}
                disabled={isSaving || isDeleting}
                className="inline-flex flex-[1.3] items-center justify-center gap-1 rounded-xl bg-night py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-50"
              >
                <Send className="h-4 w-4" />
                推草稿
              </button>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
