/** 轻量「稍后写」选题池：仅本地持久化，不做服务端同步 */

export interface LaterWriteItem {
  id: number
  title: string
  source: string
  sourceName: string
  url: string
  writeScore: number
  classicTags: string[]
  savedAt: string
}

export const LATER_WRITE_KEY = 'classic-workbench:later-write:v1'
const MAX_ITEMS = 50

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string')
}

export function parseLaterWriteList(raw: string | null): LaterWriteItem[] {
  if (!raw) return []
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .map((item): LaterWriteItem | null => {
        if (!isRecord(item)) return null
        const id = asNumber(item.id, NaN)
        const title = asString(item.title).trim()
        if (!Number.isInteger(id) || id <= 0 || !title) return null
        return {
          id,
          title,
          source: asString(item.source) || 'unknown',
          sourceName: asString(item.sourceName) || asString(item.source) || 'unknown',
          url: asString(item.url),
          writeScore: Math.min(100, Math.max(0, Math.round(asNumber(item.writeScore)))),
          classicTags: asStringArray(item.classicTags),
          savedAt: asString(item.savedAt) || new Date().toISOString(),
        }
      })
      .filter((item): item is LaterWriteItem => item !== null)
      .slice(0, MAX_ITEMS)
  } catch {
    return []
  }
}

export function loadLaterWriteList(): LaterWriteItem[] {
  if (typeof window === 'undefined') return []
  try {
    return parseLaterWriteList(window.localStorage.getItem(LATER_WRITE_KEY))
  } catch {
    return []
  }
}

export function saveLaterWriteList(items: LaterWriteItem[]): void {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(LATER_WRITE_KEY, JSON.stringify(items.slice(0, MAX_ITEMS)))
  } catch {
    // 配额满等场景静默失败，不影响主流程
  }
}

export function isInLaterWriteList(items: LaterWriteItem[], id: number | null | undefined): boolean {
  if (id == null) return false
  return items.some((item) => item.id === id)
}

export function toggleLaterWriteItem(
  items: LaterWriteItem[],
  candidate: Omit<LaterWriteItem, 'savedAt'> & { savedAt?: string },
): LaterWriteItem[] {
  if (items.some((item) => item.id === candidate.id)) {
    return items.filter((item) => item.id !== candidate.id)
  }
  const next: LaterWriteItem = {
    id: candidate.id,
    title: candidate.title,
    source: candidate.source,
    sourceName: candidate.sourceName,
    url: candidate.url,
    writeScore: candidate.writeScore,
    classicTags: candidate.classicTags || [],
    savedAt: candidate.savedAt || new Date().toISOString(),
  }
  return [next, ...items].slice(0, MAX_ITEMS)
}
