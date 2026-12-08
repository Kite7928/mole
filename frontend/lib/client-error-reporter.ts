const clientApiBaseUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

type ClientErrorLevel = 'error' | 'warning' | 'info'

interface ClientErrorPayload {
  level: ClientErrorLevel
  message: string
  source?: string
  component?: string
  trace_id?: string
  page_url?: string
  user_agent?: string
  stack?: string
  context?: Record<string, unknown>
  timestamp?: string
}

const dedupeCache = new Map<string, number>()
const dedupeWindowMs = 10_000
let initialized = false

function normalizeErrorMessage(input: unknown): string {
  if (typeof input === 'string') {
    return input
  }

  if (input instanceof Error) {
    return input.message || input.name || 'Unknown error'
  }

  try {
    return JSON.stringify(input)
  } catch {
    return String(input)
  }
}

function shouldSkipReport(key: string): boolean {
  const now = Date.now()
  const previous = dedupeCache.get(key)
  if (previous && now - previous < dedupeWindowMs) {
    return true
  }
  dedupeCache.set(key, now)

  if (dedupeCache.size > 200) {
    const entries = [...dedupeCache.entries()].sort((left, right) => left[1] - right[1])
    const toDelete = entries.slice(0, 100)
    for (const [entryKey] of toDelete) {
      dedupeCache.delete(entryKey)
    }
  }

  return false
}

export async function reportClientError(payload: ClientErrorPayload): Promise<void> {
  const reportPayload: ClientErrorPayload = {
    ...payload,
    source: payload.source || 'web',
    page_url: payload.page_url || (typeof window !== 'undefined' ? window.location.href : ''),
    user_agent: payload.user_agent || (typeof navigator !== 'undefined' ? navigator.userAgent : ''),
    timestamp: payload.timestamp || new Date().toISOString(),
  }

  const dedupeKey = `${reportPayload.level}:${reportPayload.message}:${reportPayload.page_url}`
  if (shouldSkipReport(dedupeKey)) {
    return
  }

  try {
    await fetch(`${clientApiBaseUrl}/api/observability/client-errors`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(reportPayload),
      keepalive: true,
    })
  } catch {
    // 忽略上报失败，避免影响用户主流程
  }
}

export function initGlobalClientErrorReporter(): void {
  if (initialized || typeof window === 'undefined') {
    return
  }
  initialized = true

  window.addEventListener('error', (event: ErrorEvent) => {
    const message = normalizeErrorMessage(event.error || event.message)
    void reportClientError({
      level: 'error',
      source: 'window.error',
      message,
      stack: event.error?.stack,
      context: {
        filename: event.filename,
        lineno: event.lineno,
        colno: event.colno,
      },
    })
  })

  window.addEventListener('unhandledrejection', (event: PromiseRejectionEvent) => {
    const reason = event.reason
    const message = normalizeErrorMessage(reason)
    const stack = reason instanceof Error ? reason.stack : undefined

    void reportClientError({
      level: 'error',
      source: 'window.unhandledrejection',
      message,
      stack,
      context: {
        reason_type: typeof reason,
      },
    })
  })
}
