/** 写作台与 App Shell 的轻量协作（专注模式等） */

export const WORKBENCH_FOCUS_EVENT = 'gzh:workbench-focus'

export type WorkbenchFocusDetail = {
  enabled: boolean
}

export function setWorkbenchFocusMode(enabled: boolean) {
  if (typeof window === 'undefined') return
  window.dispatchEvent(
    new CustomEvent<WorkbenchFocusDetail>(WORKBENCH_FOCUS_EVENT, {
      detail: { enabled },
    }),
  )
  document.documentElement.dataset.workbenchFocus = enabled ? '1' : '0'
}

export function isWorkbenchFocusMode(): boolean {
  if (typeof document === 'undefined') return false
  return document.documentElement.dataset.workbenchFocus === '1'
}
