const analyticsApiBaseUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

interface ContentEventPayload {
  event_name: string
  source?: string
  article_id?: number
  session_id?: string
  trace_id?: string
  page_url?: string
  payload?: Record<string, unknown>
  timestamp?: string
}

const dedupeCache = new Map<string, number>()
const dedupeWindowMs = 800
const sessionStorageKey = 'content_analytics_session_id'
let initialized = false
let sessionId = ''

function createSessionId(): string {
  const randomPart = Math.random().toString(36).slice(2, 10)
  return `sess_${Date.now()}_${randomPart}`
}

function getSessionId(): string {
  if (sessionId) {
    return sessionId
  }

  if (typeof window === 'undefined') {
    sessionId = createSessionId()
    return sessionId
  }

  const existed = window.localStorage.getItem(sessionStorageKey)
  if (existed) {
    sessionId = existed
    return sessionId
  }

  sessionId = createSessionId()
  window.localStorage.setItem(sessionStorageKey, sessionId)
  return sessionId
}

function shouldSkipReport(key: string): boolean {
  const now = Date.now()
  const previous = dedupeCache.get(key)
  if (previous && now - previous < dedupeWindowMs) {
    return true
  }

  dedupeCache.set(key, now)
  if (dedupeCache.size > 300) {
    const entries = [...dedupeCache.entries()].sort((left, right) => left[1] - right[1])
    for (const [entryKey] of entries.slice(0, 120)) {
      dedupeCache.delete(entryKey)
    }
  }

  return false
}

export function initAnalytics(): void {
  if (initialized) {
    return
  }

  initialized = true
  getSessionId()
}

export async function trackEvent(payload: ContentEventPayload): Promise<void> {
  const eventPayload: ContentEventPayload = {
    ...payload,
    source: payload.source || 'web',
    session_id: payload.session_id || getSessionId(),
    page_url: payload.page_url || (typeof window !== 'undefined' ? window.location.href : ''),
    timestamp: payload.timestamp || new Date().toISOString(),
  }

  const dedupeKey = `${eventPayload.event_name}:${eventPayload.page_url}:${JSON.stringify(eventPayload.payload || {})}`
  if (shouldSkipReport(dedupeKey)) {
    return
  }

  try {
    await fetch(`${analyticsApiBaseUrl}/api/observability/content-events`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(eventPayload),
      keepalive: true,
    })
  } catch {
    // 埋点失败不影响主流程
  }
}

