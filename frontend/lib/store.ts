import { create } from 'zustand'

// 文章类型
export interface Article {
  id: number
  title: string
  summary: string
  content: string
  htmlContent: string
  status: 'draft' | 'generating' | 'ready' | 'published' | 'failed'
  source: 'manual' | 'ai_hotspot' | 'baidu_search' | 'custom_rss'
  aiModel: string
  coverImageUrl: string
  coverImageMediaId: string
  wechatDraftId: string
  wechatArticleId: string
  readCount: number
  likeCount: number
  shareCount: number
  tags: string[]
  qualityScore: number
  predictedClickRate: number
  createdAt: string
  updatedAt: string
  publishedAt: string | null
}

// 热点新闻类型
export interface HotNews {
  id: number
  title: string
  summary: string
  content: string
  source: 'ithome' | '36kr' | 'baidu' | 'zhihu' | 'weibo'
  sourceName: string
  url: string
  hotScore: number
  publishedAt: string
  imageUrl: string
  category: string
}

// 统计数据类型
export interface Statistics {
  totalArticles: number
  publishedToday: number
  avgReadTime: number
  totalReads: number
  totalLikes: number
  totalShares: number
  growthRate: {
    read: number
    like: number
    share: number
  }
}

// 应用状态类型
interface AppState {
  // 文章相关
  articles: Article[]
  currentArticle: Article | null
  addArticle: (article: Article) => void
  updateArticle: (id: number, updates: Partial<Article>) => void
  deleteArticle: (id: number) => void
  setCurrentArticle: (article: Article | null) => void
  
  // 热点新闻相关
  hotNews: HotNews[]
  refreshHotNews: () => Promise<void>
  
  // 统计数据
  statistics: Statistics
  refreshStatistics: () => Promise<void>
  
  // UI状态
  isLoading: boolean
  setLoading: (loading: boolean) => void
  
  // 通知
  notifications: Array<{
    id: number
    message: string
    type: 'success' | 'error' | 'info' | 'warning'
    timestamp: number
  }>
  addNotification: (message: string, type: 'success' | 'error' | 'info' | 'warning') => void
  removeNotification: (id: number) => void
}

// 模拟数据
const mockArticles: Article[] = [
  {
    id: 1,
    title: 'GPT-4o发布：AI推理能力的新突破',
    summary: '本文深入分析GPT-4o的技术特性、性能表现和应用场景，帮助读者全面了解这一突破性AI模型。',
    content: '## 引言\n\n2024年5月，OpenAI发布了备受期待的GPT-4o模型，在推理能力上实现重大突破。\n\n## GPT-4o的核心技术特性\n\n### 1. 增强的推理引擎\n\nGPT-4o采用了全新的推理引擎架构，通过多层次的思维链机制，显著提升了复杂问题的解决能力。\n\n### 2. 优化的注意力机制\n\n新的注意力机制设计使得模型能够更有效地处理长文本，上下文窗口扩展至128K tokens。',
    htmlContent: '<h1>引言</h1><p>2024年5月，OpenAI发布了备受期待的GPT-4o模型，在推理能力上实现重大突破。</p>',
    status: 'published',
    source: 'ai_hotspot',
    aiModel: 'GPT-4',
    coverImageUrl: 'https://via.placeholder.com/900x383',
    coverImageMediaId: 'media_123',
    wechatDraftId: 'draft_123',
    wechatArticleId: 'article_123',
    readCount: 25680,
    likeCount: 890,
    shareCount: 320,
    tags: ['AI', 'GPT-4', '技术'],
    qualityScore: 87,
    predictedClickRate: 85,
    createdAt: '2026-01-09 10:00',
    updatedAt: '2026-01-09 10:00',
    publishedAt: '2026-01-09 10:00',
  },
  {
    id: 2,
    title: 'DeepSeek-V3：开源模型的新里程碑',
    summary: 'DeepSeek今日发布V3版本，性能媲美GPT-4，开源社区反响热烈。',
    content: '## 引言\n\nDeepSeek-V3的发布标志着开源AI模型进入新纪元。',
    htmlContent: '<h1>引言</h1><p>DeepSeek-V3的发布标志着开源AI模型进入新纪元。</p>',
    status: 'published',
    source: 'ai_hotspot',
    aiModel: 'GPT-4',
    coverImageUrl: 'https://via.placeholder.com/900x383',
    coverImageMediaId: 'media_456',
    wechatDraftId: 'draft_456',
    wechatArticleId: 'article_456',
    readCount: 18450,
    likeCount: 654,
    shareCount: 210,
    tags: ['AI', 'DeepSeek', '开源'],
    qualityScore: 82,
    predictedClickRate: 78,
    createdAt: '2026-01-09 09:30',
    updatedAt: '2026-01-09 09:30',
    publishedAt: '2026-01-09 09:30',
  },
  {
    id: 3,
    title: 'Claude 3.5 Sonnet：长文本处理的王者',
    summary: 'Anthropic发布Claude 3.5 Sonnet，支持20万token上下文，长文本处理能力显著提升。',
    content: '## 引言\n\nClaude 3.5 Sonnet在长文本处理方面实现了重大突破。',
    htmlContent: '<h1>引言</h1><p>Claude 3.5 Sonnet在长文本处理方面实现了重大突破。</p>',
    status: 'draft',
    source: 'baidu_search',
    aiModel: 'Claude 3.5',
    coverImageUrl: 'https://via.placeholder.com/900x383',
    coverImageMediaId: '',
    wechatDraftId: '',
    wechatArticleId: '',
    readCount: 0,
    likeCount: 0,
    shareCount: 0,
    tags: ['AI', 'Claude', '长文本'],
    qualityScore: 85,
    predictedClickRate: 72,
    createdAt: '2026-01-09 08:00',
    updatedAt: '2026-01-09 08:00',
    publishedAt: null,
  },
  {
    id: 4,
    title: 'Gemini Pro：谷歌AI的最新答卷',
    summary: 'Google发布Gemini Pro，多模态能力显著提升，在图像和视频理解方面表现优异。',
    content: '## 引言\n\nGemini Pro的发布标志着Google在AI领域的最新进展。',
    htmlContent: '<h1>引言</h1><p>Gemini Pro的发布标志着Google在AI领域的最新进展。</p>',
    status: 'generating',
    source: 'manual',
    aiModel: 'Gemini Pro',
    coverImageUrl: '',
    coverImageMediaId: '',
    wechatDraftId: '',
    wechatArticleId: '',
    readCount: 0,
    likeCount: 0,
    shareCount: 0,
    tags: ['AI', 'Gemini', 'Google'],
    qualityScore: 0,
    predictedClickRate: 68,
    createdAt: '2026-01-09 07:30',
    updatedAt: '2026-01-09 07:30',
    publishedAt: null,
  },
]

const mockHotNews: HotNews[] = [
  {
    id: 1,
    title: 'GPT-4o发布：AI推理能力的新突破',
    summary: 'OpenAI今日正式发布GPT-4o，在推理能力上实现重大突破，多项基准测试超越前代模型。',
    content: 'OpenAI今日正式发布GPT-4o，在推理能力上实现重大突破。',
    source: 'ithome',
    sourceName: 'IT之家',
    url: 'https://ithome.com/xxx',
    hotScore: 95,
    publishedAt: '2小时前',
    imageUrl: 'https://via.placeholder.com/900x383',
    category: 'ai',
  },
  {
    id: 2,
    title: 'DeepSeek-V3：开源模型的新里程碑',
    summary: 'DeepSeek今日发布V3版本，性能媲美GPT-4，开源社区反响热烈。',
    content: 'DeepSeek今日发布V3版本，性能媲美GPT-4。',
    source: '36kr',
    sourceName: '36氪',
    url: 'https://36kr.com/xxx',
    hotScore: 88,
    publishedAt: '3小时前',
    imageUrl: 'https://via.placeholder.com/900x383',
    category: 'ai',
  },
  {
    id: 3,
    title: 'Claude 3.5 Sonnet：长文本处理的王者',
    summary: 'Anthropic发布Claude 3.5 Sonnet，支持20万token上下文，长文本处理能力显著提升。',
    content: 'Anthropic发布Claude 3.5 Sonnet，支持20万token上下文。',
    source: 'zhihu',
    sourceName: '知乎',
    url: 'https://zhihu.com/xxx',
    hotScore: 82,
    publishedAt: '5小时前',
    imageUrl: 'https://via.placeholder.com/900x383',
    category: 'ai',
  },
  {
    id: 4,
    title: 'Gemini Pro：谷歌AI的最新答卷',
    summary: 'Google发布Gemini Pro，多模态能力显著提升，在图像和视频理解方面表现优异。',
    content: 'Google发布Gemini Pro，多模态能力显著提升。',
    source: 'baidu',
    sourceName: '百度',
    url: 'https://baidu.com/xxx',
    hotScore: 75,
    publishedAt: '6小时前',
    imageUrl: 'https://via.placeholder.com/900x383',
    category: 'ai',
  },
  {
    id: 5,
    title: '2024年AI大模型发展报告',
    summary: '知名机构发布2024年AI大模型发展报告，深度分析行业趋势和未来展望。',
    content: '知名机构发布2024年AI大模型发展报告。',
    source: 'weibo',
    sourceName: '微博',
    url: 'https://weibo.com/xxx',
    hotScore: 68,
    publishedAt: '8小时前',
    imageUrl: 'https://via.placeholder.com/900x383',
    category: 'ai',
  },
]

const mockStatistics: Statistics = {
  totalArticles: 156,
  publishedToday: 8,
  avgReadTime: 2.5,
  totalReads: 125680,
  totalLikes: 3456,
  totalShares: 1234,
  growthRate: {
    read: 15.3,
    like: 12.5,
    share: 8.7,
  },
}

// 创建状态管理
export const useStore = create<AppState>((set, get) => ({
  // 文章相关
  articles: mockArticles,
  currentArticle: null,
  addArticle: (article) => set((state) => ({ 
    articles: [article, ...state.articles] 
  })),
  updateArticle: (id, updates) => set((state) => ({
    articles: state.articles.map(article => 
      article.id === id ? { ...article, ...updates } : article
    )
  })),
  deleteArticle: (id) => set((state) => ({
    articles: state.articles.filter(article => article.id !== id)
  })),
  setCurrentArticle: (article) => set({ currentArticle: article }),
  
  // 热点新闻相关
  hotNews: mockHotNews,
  refreshHotNews: async () => {
    set({ isLoading: true })
    // 模拟API调用
    await new Promise(resolve => setTimeout(resolve, 2000))
    set({ isLoading: false })
    get().addNotification('热点新闻已更新', 'success')
  },
  
  // 统计数据
  statistics: mockStatistics,
  refreshStatistics: async () => {
    set({ isLoading: true })
    // 模拟API调用
    await new Promise(resolve => setTimeout(resolve, 1500))
    set({ isLoading: false })
    get().addNotification('统计数据已更新', 'success')
  },
  
  // UI状态
  isLoading: false,
  setLoading: (loading) => set({ isLoading: loading }),
  
  // 通知
  notifications: [],
  addNotification: (message, type) => set((state) => ({
    notifications: [
      {
        id: Date.now(),
        message,
        type,
        timestamp: Date.now(),
      },
      ...state.notifications,
    ].slice(0, 5) // 只保留最近5条
  })),
  removeNotification: (id) => set((state) => ({
    notifications: state.notifications.filter(n => n.id !== id)
  })),
}))