import { CLASSIC_ANGLE_PUBLIC, type ClassicAngleId } from '../../../lib/shibeimao.ts'

export type ArticleCreateStep = 'input' | 'titles' | 'preview'

export interface ArticleCreateDraft {
  version: 1
  savedAt: string
  step: ArticleCreateStep
  topic: string
  /** 写作台选用的 AI 提供商 ID（不含密钥） */
  aiProvider: string
  aiModel: string
  writingStyle: string
  generateCoverImage: boolean
  autoGenerateInlineImages: boolean
  generatedTitles: Array<{
    title: string
    click_rate: number
    score: number
    reason: string
  }>
  selectedTitleCandidates: string[]
  generatedContent: {
    title: string
    summary: string
    content: string
    qualityScore: number
  } | null
  contentVariants: Array<{
    key: 'A' | 'B'
    title: string
    summary: string
    content: string
    qualityScore: number
  }>
  activeVariantKey: 'A' | 'B' | null
  editingContent: string
  /** 公众号排版主题 ID */
  gzhTheme: string
}

export const ARTICLE_CREATE_DRAFT_KEY = 'article-create:draft:v1'
export const ARTICLE_CREATE_HISTORY_KEY = 'article-create:history:v1'
export const SERVER_EDIT_BACKUP_KEY_PREFIX = 'article-create:server-backup:v1:'
export const HOTSPOT_OUTLINE_HANDOFF_KEY = 'article-create:hotspot-outline:v1'
export const MAX_DRAFT_HISTORY = 12

export interface ServerDraftSnapshot {
  topic: string
  title: string
  summary: string
  content: string
  sourceUrl: string
  coverImageUrl: string
  gzhTheme: string
}

export interface ServerEditBackup extends ServerDraftSnapshot {
  version: 1
  savedAt: string
  articleId: number
}

export interface HotspotOutlineHandoff {
  version: 1
  createdAt: string
  hotspotTitle: string
  sourceName: string
  sourceUrl: string
  outlineTitle: string
  angle: string
  points: string[]
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function asBoolean(value: unknown, fallback: boolean): boolean {
  return typeof value === 'boolean' ? value : fallback
}

export function normalizeServerDraftSummary(summary: string, content: string, fallbackTopic: string): string {
  if (summary.includes('点击查看原文') || summary.includes('http') || !summary.trim()) {
    return content
      ? `${content.substring(0, 200).replace(/[#*\n]/g, ' ')}...`
      : `本文深入探讨了${fallbackTopic}的核心概念。`
  }
  return summary
}

export function createServerDraftSnapshot(input: {
  topic?: string
  title?: string
  summary?: string
  content?: string
  sourceUrl?: string
  coverImageUrl?: string
  gzhTheme?: string
}): ServerDraftSnapshot {
  const topic = input.topic || ''
  const content = input.content || ''
  return {
    topic,
    title: input.title || '',
    summary: normalizeServerDraftSummary(input.summary || '', content, topic),
    content,
    sourceUrl: input.sourceUrl || '',
    coverImageUrl: input.coverImageUrl || '',
    gzhTheme: input.gzhTheme || 'moyu-green',
  }
}

export function buildServerDraftFingerprint(input: {
  topic?: string
  title?: string
  summary?: string
  content?: string
  sourceUrl?: string
  coverImageUrl?: string
  gzhTheme?: string
}): string {
  return [
    input.topic,
    input.title,
    input.summary,
    input.content,
    input.sourceUrl,
    input.coverImageUrl,
    input.gzhTheme,
  ].map((item) => (item || '').trim()).join('\u0001')
}

export function createServerEditBackup(input: Omit<ServerEditBackup, 'version' | 'savedAt'>): ServerEditBackup {
  return {
    ...input,
    version: 1,
    savedAt: new Date().toISOString(),
  }
}

export function parseServerEditBackup(value: string | null, articleId: number): ServerEditBackup | null {
  if (!value) return null
  try {
    const parsed: unknown = JSON.parse(value)
    if (!isRecord(parsed) || parsed.version !== 1 || Number(parsed.articleId) !== articleId) return null
    return {
      version: 1,
      savedAt: asString(parsed.savedAt),
      articleId,
      topic: asString(parsed.topic),
      title: asString(parsed.title),
      summary: asString(parsed.summary),
      content: asString(parsed.content),
      sourceUrl: asString(parsed.sourceUrl),
      coverImageUrl: asString(parsed.coverImageUrl),
      gzhTheme: asString(parsed.gzhTheme) || 'moyu-green',
    }
  } catch {
    return null
  }
}

export function createHotspotOutlineHandoff(
  input: Omit<HotspotOutlineHandoff, 'version' | 'createdAt'>,
): HotspotOutlineHandoff {
  return {
    ...input,
    points: input.points.map((point) => point.trim()).filter(Boolean).slice(0, 8),
    version: 1,
    createdAt: new Date().toISOString(),
  }
}

export function parseHotspotOutlineHandoff(value: string | null): HotspotOutlineHandoff | null {
  if (!value) return null
  try {
    const parsed: unknown = JSON.parse(value)
    if (!isRecord(parsed) || parsed.version !== 1) return null
    const hotspotTitle = asString(parsed.hotspotTitle).trim()
    const angle = asString(parsed.angle).trim()
    const outlineTitle = asString(parsed.outlineTitle).trim()
    const points = Array.isArray(parsed.points)
      ? parsed.points.filter((point): point is string => typeof point === 'string' && Boolean(point.trim())).slice(0, 8)
      : []
    if (!hotspotTitle || !angle || !outlineTitle || points.length === 0) return null
    return {
      version: 1,
      createdAt: asString(parsed.createdAt),
      hotspotTitle,
      sourceName: asString(parsed.sourceName),
      sourceUrl: asString(parsed.sourceUrl),
      outlineTitle,
      angle,
      points,
    }
  } catch {
    return null
  }
}

export function formatHotspotOutlineTopic(handoff: HotspotOutlineHandoff): string {
  const points = handoff.points.slice(0, 6).map((point) => `- ${point.slice(0, 160)}`).join('\n')
  return [
    `热点标题：${handoff.hotspotTitle}`,
    `建议标题：${handoff.outlineTitle}`,
    `切入角：${handoff.angle}`,
    '写作要点：',
    points,
    handoff.sourceUrl ? `来源：${handoff.sourceUrl}` : '',
  ].filter(Boolean).join('\n').slice(0, 1000)
}

function isStep(value: unknown): value is ArticleCreateStep {
  return value === 'input' || value === 'titles' || value === 'preview'
}

function isVariantKey(value: unknown): value is 'A' | 'B' {
  return value === 'A' || value === 'B'
}

function normalizeTitleOptions(value: unknown): ArticleCreateDraft['generatedTitles'] {
  if (!Array.isArray(value)) return []
  return value.flatMap((item) => {
    if (!isRecord(item) || !asString(item.title).trim()) return []
    return [{
      title: asString(item.title),
      click_rate: Number.isFinite(Number(item.click_rate)) ? Number(item.click_rate) : 0,
      score: Number.isFinite(Number(item.score)) ? Number(item.score) : 0,
      reason: asString(item.reason),
    }]
  })
}

function normalizeContent(value: unknown): ArticleCreateDraft['generatedContent'] {
  if (!isRecord(value) || !asString(value.title).trim()) return null
  return {
    title: asString(value.title),
    summary: asString(value.summary),
    content: asString(value.content),
    qualityScore: Number.isFinite(Number(value.qualityScore)) ? Number(value.qualityScore) : 0,
  }
}

function normalizeVariants(value: unknown): ArticleCreateDraft['contentVariants'] {
  if (!Array.isArray(value)) return []
  return value.flatMap((item) => {
    if (!isRecord(item) || !isVariantKey(item.key) || !asString(item.title).trim()) return []
    return [{
      key: item.key,
      title: asString(item.title),
      summary: asString(item.summary),
      content: asString(item.content),
      qualityScore: Number.isFinite(Number(item.qualityScore)) ? Number(item.qualityScore) : 0,
    }]
  })
}

export function parseArticleCreateDraft(value: string | null): ArticleCreateDraft | null {
  if (!value) return null

  try {
    const parsed: unknown = JSON.parse(value)
    if (!isRecord(parsed) || parsed.version !== 1 || !isStep(parsed.step)) return null

    const generatedContent = normalizeContent(parsed.generatedContent)
    return {
      version: 1,
      savedAt: asString(parsed.savedAt),
      step: parsed.step,
      topic: asString(parsed.topic),
      aiProvider: asString(parsed.aiProvider),
      aiModel: asString(parsed.aiModel),
      writingStyle: asString(parsed.writingStyle),
      generateCoverImage: asBoolean(parsed.generateCoverImage, true),
      autoGenerateInlineImages: asBoolean(parsed.autoGenerateInlineImages, true),
      generatedTitles: normalizeTitleOptions(parsed.generatedTitles),
      selectedTitleCandidates: Array.isArray(parsed.selectedTitleCandidates)
        ? parsed.selectedTitleCandidates.filter((item): item is string => typeof item === 'string')
        : [],
      generatedContent,
      contentVariants: normalizeVariants(parsed.contentVariants),
      activeVariantKey: isVariantKey(parsed.activeVariantKey) ? parsed.activeVariantKey : null,
      editingContent: asString(parsed.editingContent) || generatedContent?.content || '',
      gzhTheme: asString(parsed.gzhTheme) || 'moyu-green',
    }
  } catch {
    return null
  }
}

export function createArticleCreateDraft(input: Omit<ArticleCreateDraft, 'version' | 'savedAt'>): ArticleCreateDraft {
  return {
    ...input,
    version: 1,
    savedAt: new Date().toISOString(),
  }
}

export function getDraftAgeLabel(savedAt: string, now = Date.now()): string {
  const timestamp = Date.parse(savedAt)
  if (Number.isNaN(timestamp)) return '刚刚保存'
  const minutes = Math.floor(Math.max(0, now - timestamp) / 60000)
  if (minutes < 1) return '刚刚保存'
  if (minutes < 60) return `${minutes}分钟前保存`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}小时前保存`
  return `${Math.floor(hours / 24)}天前保存`
}

// ---------- 本地草稿时间线 / diff ----------

export type DraftHistorySource = 'auto' | 'manual' | 'restore'

export interface DraftHistoryEntry {
  id: string
  savedAt: string
  source: DraftHistorySource
  step: ArticleCreateStep
  topic: string
  title: string
  summary: string
  content: string
  fingerprint: string
}

export type DiffLineKind = 'equal' | 'add' | 'remove'

export interface DiffLine {
  kind: DiffLineKind
  text: string
}

export function buildDraftFingerprint(input: {
  title?: string
  summary?: string
  content?: string
  topic?: string
}): string {
  return [
    (input.topic || '').trim(),
    (input.title || '').trim(),
    (input.summary || '').trim(),
    (input.content || '').trim(),
  ].join('\u0001')
}

export function createDraftHistoryEntry(input: {
  source?: DraftHistorySource
  step: ArticleCreateStep
  topic: string
  title: string
  summary: string
  content: string
  savedAt?: string
}): DraftHistoryEntry {
  const savedAt = input.savedAt || new Date().toISOString()
  const fingerprint = buildDraftFingerprint(input)
  return {
    id: `${Date.parse(savedAt) || Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    savedAt,
    source: input.source || 'auto',
    step: input.step,
    topic: input.topic || '',
    title: input.title || '',
    summary: input.summary || '',
    content: input.content || '',
    fingerprint,
  }
}

export function parseDraftHistory(value: string | null): DraftHistoryEntry[] {
  if (!value) return []
  try {
    const parsed: unknown = JSON.parse(value)
    if (!Array.isArray(parsed)) return []
    return parsed.flatMap((item) => {
      if (!isRecord(item)) return []
      const step = isStep(item.step) ? item.step : 'preview'
      const source = item.source === 'manual' || item.source === 'restore' || item.source === 'auto'
        ? item.source
        : 'auto'
      const title = asString(item.title)
      const content = asString(item.content)
      const topic = asString(item.topic)
      const summary = asString(item.summary)
      const savedAt = asString(item.savedAt) || new Date().toISOString()
      if (!title.trim() && !content.trim() && !topic.trim()) return []
      const fingerprint = asString(item.fingerprint) || buildDraftFingerprint({ title, summary, content, topic })
      return [{
        id: asString(item.id) || `${Date.parse(savedAt)}-${Math.random().toString(36).slice(2, 6)}`,
        savedAt,
        source,
        step,
        topic,
        title,
        summary,
        content,
        fingerprint,
      }]
    })
  } catch {
    return []
  }
}

/** 仅在内容指纹变化时追加；最新在前，截断到 max */
export function appendDraftHistory(
  history: DraftHistoryEntry[],
  entry: DraftHistoryEntry,
  max = MAX_DRAFT_HISTORY,
): DraftHistoryEntry[] {
  if (!entry.fingerprint.trim()) return history
  if (history[0]?.fingerprint === entry.fingerprint) {
    // 同内容刷新时间戳（手动快照除外）
    if (entry.source === 'auto') return history
  }
  const next = [entry, ...history.filter((item) => item.id !== entry.id)]
  return next.slice(0, Math.max(1, max))
}

/**
 * 简易行级 diff（LCS）。适合标题/摘要/正文的可读对比，非完整 git diff。
 */
export function computeLineDiff(before: string, after: string): DiffLine[] {
  const a = (before || '').replace(/\r\n/g, '\n').split('\n')
  const b = (after || '').replace(/\r\n/g, '\n').split('\n')
  const n = a.length
  const m = b.length
  const dp: number[][] = Array.from({ length: n + 1 }, () => Array(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      if (a[i] === b[j]) dp[i][j] = dp[i + 1][j + 1] + 1
      else dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1])
    }
  }
  const lines: DiffLine[] = []
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      lines.push({ kind: 'equal', text: a[i] })
      i += 1
      j += 1
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      lines.push({ kind: 'remove', text: a[i] })
      i += 1
    } else {
      lines.push({ kind: 'add', text: b[j] })
      j += 1
    }
  }
  while (i < n) {
    lines.push({ kind: 'remove', text: a[i] })
    i += 1
  }
  while (j < m) {
    lines.push({ kind: 'add', text: b[j] })
    j += 1
  }
  return lines
}

export function summarizeDiff(lines: DiffLine[]): { added: number; removed: number; changed: boolean } {
  let added = 0
  let removed = 0
  for (const line of lines) {
    if (line.kind === 'add') added += 1
    if (line.kind === 'remove') removed += 1
  }
  return { added, removed, changed: added > 0 || removed > 0 }
}

// ---------- 敏感词高亮 ----------

export function stripHtmlToPlain(content: string): string {
  return (content || '')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>/gi, '\n')
    .replace(/<\/div>/gi, '\n')
    .replace(/<\/h[1-6]>/gi, '\n')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&amp;/g, '&')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .replace(/[ \t]{2,}/g, ' ')
    .trim()
}

function escapeHtmlTextValue(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/** 提取去重后的敏感词，长词优先，避免短词抢匹配 */
export function uniqueSensitiveWords(matches: Array<{ word?: string } | string>): string[] {
  const words = matches
    .map((item) => (typeof item === 'string' ? item : item.word || ''))
    .map((word) => word.trim())
    .filter(Boolean)
  const seen = new Set<string>()
  const unique: string[] = []
  for (const word of words) {
    const key = word.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    unique.push(word)
  }
  return unique.sort((a, b) => b.length - a.length)
}

/**
 * 将正文（HTML 或纯文本）转成带 <mark> 的高亮 HTML。
 * 在纯文本层匹配，避免破坏复杂标签结构。
 */
export function buildSensitiveHighlightHtml(
  content: string,
  matches: Array<{ word?: string } | string>,
): string {
  const plain = stripHtmlToPlain(content)
  if (!plain) return '<p class="text-slate-400 text-sm">暂无正文</p>'
  const words = uniqueSensitiveWords(matches)
  if (words.length === 0) {
    return escapeHtmlTextValue(plain).replace(/\n/g, '<br />')
  }

  const escapedWords = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const re = new RegExp(`(${escapedWords.join('|')})`, 'gi')
  const parts = plain.split(re)
  const wordSet = new Set(words.map((w) => w.toLowerCase()))

  return parts
    .map((part) => {
      if (!part) return ''
      if (wordSet.has(part.toLowerCase())) {
        return `<mark class="sensitive-mark" data-sensitive-word="${escapeHtmlTextValue(part)}">${escapeHtmlTextValue(part)}</mark>`
      }
      return escapeHtmlTextValue(part).replace(/\n/g, '<br />')
    })
    .join('')
}


// ---------- P1：出处检查清单（提醒，非硬闸） ----------

export type SourceCheckKind = 'person' | 'dynasty' | 'allusion' | 'date' | 'quote' | 'other'

export interface SourceCheckItem {
  id: string
  kind: SourceCheckKind
  text: string
  /** pending=未确认 ok=对 edit=已改表述 drop=删除/不用 */
  status: 'pending' | 'ok' | 'edit' | 'drop'
}

const KIND_LABEL: Record<SourceCheckKind, string> = {
  person: '人名',
  dynasty: '朝代',
  allusion: '典故',
  date: '年份/数据',
  quote: '引文',
  other: '其他',
}

export function sourceCheckKindLabel(kind: SourceCheckKind): string {
  return KIND_LABEL[kind]
}

const PERSON_PATTERNS = [
  /(?:商鞅|王安石|苏轼|苏东坡|岳飞|曹操|诸葛亮|韩信|项羽|刘邦|李世民|朱元璋|康熙|乾隆|汉武帝|秦始皇|孔子|孟子|庄子|老子|司马光|司马迁|杜甫|李白|白居易|范仲淹|欧阳修|辛弃疾|文天祥|戚继光|张居正|海瑞)/g,
]

const DYNASTY_PATTERNS = [
  /(?:先秦|秦朝|汉朝|西汉|东汉|三国|魏晋|南北朝|隋朝|唐朝|北宋|南宋|元朝|明朝|清朝|民国|战国|春秋)/g,
]

const ALLUSION_PATTERNS = [
  /(?:徙木立信|破釜沉舟|背水一战|卧薪尝胆|三顾茅庐|约法三章|商鞅变法|王安石变法|玄武门之变|黄袍加身|杯酒释兵权|焚书坑儒|独尊儒术|贞观之治|开元盛世|文景之治)/g,
]

const DATE_PATTERNS = [
  /(?:公元前\d{1,4}年|\d{3,4}年|公元\d{1,4}年)/g,
]

function collectMatches(content: string, patterns: RegExp[], kind: SourceCheckKind): Array<{ kind: SourceCheckKind; text: string }> {
  const found: Array<{ kind: SourceCheckKind; text: string }> = []
  const seen = new Set<string>()
  for (const pattern of patterns) {
    const re = new RegExp(pattern.source, pattern.flags.includes('g') ? pattern.flags : `${pattern.flags}g`)
    let match: RegExpExecArray | null
    while ((match = re.exec(content)) !== null) {
      const text = match[0].trim()
      const key = `${kind}:${text}`
      if (!text || seen.has(key)) continue
      seen.add(key)
      found.push({ kind, text })
    }
  }
  return found
}

function collectQuotes(content: string): Array<{ kind: SourceCheckKind; text: string }> {
  const found: Array<{ kind: SourceCheckKind; text: string }> = []
  const seen = new Set<string>()
  const re = /[「『“"]([^」』”"]{2,40})[」』”"]/g
  let match: RegExpExecArray | null
  while ((match = re.exec(content)) !== null) {
    const text = match[1].trim()
    const key = `quote:${text}`
    if (!text || seen.has(key)) continue
    seen.add(key)
    found.push({ kind: 'quote', text })
  }
  return found
}

/** 从正文抽取可人工核对的出处线索；上限 20 条，避免噪声 */
export function extractSourceChecklist(content: string): SourceCheckItem[] {
  const plain = (content || '').replace(/<[^>]*>/g, ' ')
  const raw = [
    ...collectMatches(plain, PERSON_PATTERNS, 'person'),
    ...collectMatches(plain, DYNASTY_PATTERNS, 'dynasty'),
    ...collectMatches(plain, ALLUSION_PATTERNS, 'allusion'),
    ...collectMatches(plain, DATE_PATTERNS, 'date'),
    ...collectQuotes(plain),
  ].slice(0, 20)

  return raw.map((item, index) => ({
    id: `${item.kind}-${index}-${item.text}`,
    kind: item.kind,
    text: item.text,
    status: 'pending' as const,
  }))
}

export function countPendingSourceChecks(items: SourceCheckItem[]): number {
  return items.filter((item) => item.status === 'pending').length
}

// ---------- P1：古典切入角（生成前可选） ----------

export interface ClassicAngleOption {
  id: string
  label: string
  description: string
}

const DEFAULT_CLASSIC_ANGLES: ClassicAngleOption[] = (
  ['person', 'institution', 'moral'] as ClassicAngleId[]
).map((id) => ({
  id,
  label: CLASSIC_ANGLE_PUBLIC[id].label,
  description: CLASSIC_ANGLE_PUBLIC[id].description,
}))

const TAG_TO_ANGLE: Record<string, string> = {
  '人物对照': 'person',
  // 朝代隐喻常被消费/体验题误标；默认人物对照，避免一键成吏治文
  '朝代隐喻': 'person',
  '典故直用': 'person',
  '制度兴衰': 'institution',
  '道德困境': 'moral',
}

/** 体验/消费/器物题：博览群书应用人物或品味对照，而非制度兴衰 */
const LIFESTYLE_TOPIC =
  /音箱|耳机|音响|数码|手机|电脑|相机|穿搭|护肤|美妆|美食|咖啡|茶|酒|家居|装修|旅行|酒店|宠物|健身|减肥|读书|阅读|写作|手作|收藏|搭配|心声|体验|开箱|测评|种草|好物|生活|习惯|睡眠|通勤/

const INSTITUTION_TOPIC =
  /改革|政策|监管|制度|税法|立法|条例|吏治|反腐|集权|治理|行政|体制|国务院|部委|议会|法案|合规|牌照/

const MORAL_TOPIC =
  /争议|道德|底线|正义|舆论|两难|人设|翻车|体面|脸面|道歉|举报|歧视|公平|良知/

const PERSON_TOPIC =
  /CEO|老板|创始人|总统|主席|人物|明星|主播|作者|导演|球员|将军|皇帝|首相|领袖|英雄/

/** 粗判正文是否已是 HTML（用于富文本编辑器入口） */
export function looksLikeHtml(content: string): boolean {
  return /<\/?(p|div|h[1-6]|ul|ol|li|img|br|strong|em|blockquote|a|span|section)\b/i.test(content)
}

/** 粗判正文是否含 Markdown 结构 */
export function looksLikeMarkdown(content: string): boolean {
  return /(^|\n)#{1,3}\s+\S+/m.test(content)
    || /(^|\n)[-*+]\s+\S+/m.test(content)
    || /(^|\n)\d+\.\s+\S+/m.test(content)
    || /!\[[^\]]*\]\([^)]+\)/.test(content)
}

function escapeHtmlText(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

function renderInlineMarkdown(value: string): string {
  let text = escapeHtmlText(value)
  text = text.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, '<img src="$2" alt="$1" />')
  text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
  text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  text = text.replace(/\*([^*]+)\*/g, '<em>$1</em>')
  text = text.replace(/`([^`]+)`/g, '<code>$1</code>')
  return text
}

/**
 * 将常见 Markdown 转成 TipTap 可编辑的简单 HTML。
 * 已是 HTML 且无明显 Markdown 标题时原样返回；不做完整 CommonMark。
 */
export function markdownToEditorHtml(source: string): string {
  const content = (source || '').trim()
  if (!content) return '<p></p>'
  if (looksLikeHtml(content) && !looksLikeMarkdown(content)) {
    return content
  }

  const lines = content.replace(/\r\n/g, '\n').split('\n')
  const blocks: string[] = []
  let listType: 'ul' | 'ol' | null = null
  let listItems: string[] = []

  const flushList = () => {
    if (!listType || listItems.length === 0) {
      listType = null
      listItems = []
      return
    }
    blocks.push(`<${listType}>${listItems.map((item) => `<li>${item}</li>`).join('')}</${listType}>`)
    listType = null
    listItems = []
  }

  for (const rawLine of lines) {
    const line = rawLine.trimEnd()
    if (!line.trim()) {
      flushList()
      continue
    }

    const heading = /^(#{1,3})\s+(.+)$/.exec(line)
    if (heading) {
      flushList()
      const level = heading[1].length
      blocks.push(`<h${level}>${renderInlineMarkdown(heading[2].trim())}</h${level}>`)
      continue
    }

    const unordered = /^[-*+]\s+(.+)$/.exec(line)
    if (unordered) {
      if (listType && listType !== 'ul') flushList()
      listType = 'ul'
      listItems.push(renderInlineMarkdown(unordered[1].trim()))
      continue
    }

    const ordered = /^\d+\.\s+(.+)$/.exec(line)
    if (ordered) {
      if (listType && listType !== 'ol') flushList()
      listType = 'ol'
      listItems.push(renderInlineMarkdown(ordered[1].trim()))
      continue
    }

    if (/^>\s?/.test(line)) {
      flushList()
      blocks.push(`<blockquote><p>${renderInlineMarkdown(line.replace(/^>\s?/, '').trim())}</p></blockquote>`)
      continue
    }

    flushList()
    blocks.push(`<p>${renderInlineMarkdown(line.trim())}</p>`)
  }

  flushList()
  return blocks.join('') || '<p></p>'
}

/** 按当前编辑模式准备可写入编辑器的内容 */
export function prepareContentForEditor(content: string, mode: 'plain' | 'rich'): string {
  if (mode !== 'rich') return content || ''
  return markdownToEditorHtml(content || '')
}

/** 公众号常见字数约束（提示用，非官方硬闸） */
export const WECHAT_TITLE_SOFT_LIMIT = 64
export const WECHAT_SUMMARY_SOFT_LIMIT = 120
export const WECHAT_BODY_SOFT_MIN = 300
export const WECHAT_BODY_SOFT_MAX = 20000

export type WorkbenchScrollTarget = 'title' | 'content' | 'meta' | 'cover' | 'images' | 'summary'

/** 根据质检/警告文案推断应滚动到的工作台区域 */
export function resolveWorkbenchTargetFromIssue(text: string): WorkbenchScrollTarget {
  const value = text || ''
  if (/标题|点击率|字数.*标题|标题.*字/.test(value)) return 'title'
  if (/封面/.test(value)) return 'cover'
  if (/配图|图片|插图|无图/.test(value)) return 'images'
  if (/摘要/.test(value)) return 'summary'
  if (/敏感|正文|段落|结构|字数|篇幅|排版|Markdown|HTML/.test(value)) return 'content'
  return 'content'
}

export function describeCharLimit(current: number, softLimit: number): {
  label: string
  tone: 'ok' | 'warn' | 'over'
} {
  if (current > softLimit) {
    return { label: `${current}/${softLimit} 已超建议`, tone: 'over' }
  }
  if (current > softLimit * 0.9) {
    return { label: `${current}/${softLimit} 接近上限`, tone: 'warn' }
  }
  return { label: `${current}/${softLimit}`, tone: 'ok' }
}

/** 根据热点标题与古典标签，给出 2–3 个可写切入角（纯函数，无模型） */
export function buildClassicAngleOptions(
  title: string,
  classicTags: string[] = [],
  summary = '',
): ClassicAngleOption[] {
  const text = `${title} ${summary}`
  const preferred = new Set(
    classicTags
      .map((tag) => TAG_TO_ANGLE[tag])
      .filter((id): id is string => Boolean(id)),
  )

  if (INSTITUTION_TOPIC.test(text)) preferred.add('institution')
  if (MORAL_TOPIC.test(text)) preferred.add('moral')
  if (PERSON_TOPIC.test(text) || LIFESTYLE_TOPIC.test(text)) preferred.add('person')

  // 纯体验/器物且无制度词：制度角沉底，人物对照置顶
  const isLifestyle = LIFESTYLE_TOPIC.test(text) && !INSTITUTION_TOPIC.test(text)
  if (isLifestyle) {
    preferred.add('person')
    preferred.delete('institution')
  }

  const ordered = [
    ...DEFAULT_CLASSIC_ANGLES.filter((item) => preferred.has(item.id)),
    ...DEFAULT_CLASSIC_ANGLES.filter((item) => !preferred.has(item.id)),
  ]

  if (isLifestyle) {
    ordered.sort((a, b) => {
      if (a.id === 'person') return -1
      if (b.id === 'person') return 1
      if (a.id === 'institution') return 1
      if (b.id === 'institution') return -1
      return 0
    })
  }

  return ordered.slice(0, 3)
}

/** 推草稿前自动配图张数：封面计入 max_images。
 *  产品契约是「封面 + 总模型/自测/对照 3 张正文图」，故保底 4 张；
 *  长文按密度追加，不设减档。 */
export function resolveAdaptiveMaxImages(plainTextLength: number): number {
  if (plainTextLength < 2200) return 4
  return 5
}

export type ComplianceGateLike = {
  blocking_issues: string[]
  required_qualifications: string[]
  warnings: string[]
}

/** 资质闸门拦截文案（纯函数，便于单测） */
export function buildComplianceGateMessage(result: ComplianceGateLike): string {
  const blocks = result.blocking_issues.map((item) => `- ${item}`).join('\n')
  const required = result.required_qualifications.length > 0
    ? `\n需补充资质：\n${result.required_qualifications.map((item) => `- ${item}`).join('\n')}`
    : ''
  const warningText = result.warnings.length > 0
    ? `\n预警信息：\n${result.warnings.map((item) => `- ${item}`).join('\n')}`
    : ''
  return `推草稿前资质闸门已拦截：\n${blocks}${required}${warningText}`
}
