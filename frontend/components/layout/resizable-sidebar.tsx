'use client'

import { useState, useEffect, useRef } from 'react'
import {
  FileText,
  Flame,
  Settings,
  X,
  ChevronLeft,
  ChevronRight,
  Menu,
  PenTool,
} from 'lucide-react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { apiFetch, API_URL } from '@/lib/api'
import { BrandMark } from '@/components/brand/brand-mark'

interface ResizableSidebarProps {
  defaultWidth?: number
  minWidth?: number
  maxWidth?: number
  username?: string
}

interface ReadinessCheck {
  id: string
  label: string
  ready: boolean
  required_for_write?: boolean
  detail?: string
  href?: string
}

interface SettingsReadiness {
  success?: boolean
  ready?: boolean
  fully_ready?: boolean
  ready_count?: number
  total_count?: number
  checks?: ReadinessCheck[]
}

export default function ResizableSidebar({
  defaultWidth = 280,
  minWidth = 220,
  maxWidth = 400,
  username = 'admin',
}: ResizableSidebarProps) {
  const [width, setWidth] = useState(defaultWidth)
  const [isResizing, setIsResizing] = useState(false)
  const [isMobileOpen, setIsMobileOpen] = useState(false)
  const [isCollapsed, setIsCollapsed] = useState(false)
  const [readiness, setReadiness] = useState<SettingsReadiness | null>(null)
  const sidebarRef = useRef<HTMLDivElement>(null)
  const pathname = usePathname()

  const displayName = username?.trim() || 'admin'
  const avatarLetter = displayName.charAt(0).toUpperCase()

  useEffect(() => {
    const handleResize = () => {
      if (window.innerWidth < 1024) {
        setIsMobileOpen(false)
      }
    }

    window.addEventListener('resize', handleResize)
    return () => window.removeEventListener('resize', handleResize)
  }, [])

  useEffect(() => {
    let cancelled = false

    const loadReadiness = async () => {
      try {
        const response = await apiFetch(`${API_URL}/api/config/readiness`)
        if (!response.ok || cancelled) return
        const data = (await response.json()) as SettingsReadiness
        if (!cancelled) setReadiness(data)
      } catch {
        // 侧栏状态灯失败时静默降级，不打断导航
      }
    }

    void loadReadiness()
    const timer = window.setInterval(() => {
      void loadReadiness()
    }, 5 * 60 * 1000)

    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [pathname])

  const handleMouseDown = (e: React.MouseEvent) => {
    if (window.innerWidth < 1024) return
    e.preventDefault()
    setIsResizing(true)
  }

  useEffect(() => {
    const handleMouseMove = (e: MouseEvent) => {
      if (!isResizing) return
      const newWidth = e.clientX
      if (newWidth >= minWidth && newWidth <= maxWidth) {
        setWidth(newWidth)
      }
    }

    const handleMouseUp = () => {
      setIsResizing(false)
    }

    if (isResizing) {
      document.addEventListener('mousemove', handleMouseMove)
      document.addEventListener('mouseup', handleMouseUp)
      document.body.style.cursor = 'col-resize'
      document.body.style.userSelect = 'none'
    }

    return () => {
      document.removeEventListener('mousemove', handleMouseMove)
      document.removeEventListener('mouseup', handleMouseUp)
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    }
  }, [isResizing, minWidth, maxWidth])

  const handleDoubleClick = () => {
    if (window.innerWidth < 1024) return
    setIsCollapsed((prev) => {
      const next = !prev
      setWidth(next ? 72 : defaultWidth)
      return next
    })
  }

  const toggleMobileMenu = () => {
    setIsMobileOpen((prev) => !prev)
  }

  const navItems = [
    { icon: Flame, label: '今日可写', href: '/hotspots' },
    { icon: PenTool, label: '写作台', href: '/articles/create' },
    { icon: FileText, label: '草稿箱', href: '/articles' },
    { icon: Settings, label: '设置', href: '/settings' },
  ]

  const checks = Array.isArray(readiness?.checks) ? readiness.checks : []
  const readyCount = typeof readiness?.ready_count === 'number' ? readiness.ready_count : checks.filter((item) => item.ready).length
  const totalCount = typeof readiness?.total_count === 'number' ? readiness.total_count : Math.max(checks.length, 3)
  const fullyReady = readiness?.fully_ready === true || (totalCount > 0 && readyCount === totalCount)
  const writeReady = readiness?.ready === true
  const settingsTone = fullyReady
    ? 'bg-emerald-500'
    : writeReady
      ? 'bg-amber-400'
      : checks.length > 0
        ? 'bg-rose-500'
        : 'bg-slate-300'

  const currentWidth = isCollapsed ? 72 : width

  return (
    <>
      {isMobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-[1px] lg:hidden"
          onClick={toggleMobileMenu}
          aria-hidden
        />
      )}

      <aside
        ref={sidebarRef}
        className={`
          fixed lg:relative z-50 lg:z-0 h-dvh lg:h-screen
          flex flex-col
          bg-gradient-to-b from-brand-soft via-white to-brand-muted/40
          dark:from-night dark:via-night-elevated dark:to-night
          border-r border-primary-100 dark:border-night-elevated
          transition-transform duration-300 ease-out
          ${isMobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'}
        `}
        style={{ width: currentWidth }}
      >
        <div className="pointer-events-none absolute inset-0 opacity-40 bg-[radial-gradient(circle_at_top,hsl(var(--starlight)/0.12),transparent_55%)]" />

        <div className="relative z-10 flex h-16 shrink-0 items-center justify-between gap-2 border-b border-primary-100/80 px-3 dark:border-white/10">
          {!isCollapsed && <BrandMark variant="full" size="md" className="min-w-0" />}

          {isCollapsed && <BrandMark variant="icon" size="md" className="mx-auto" />}

          <button
            type="button"
            onClick={toggleMobileMenu}
            className="rounded-lg p-2 text-night/70 transition-colors hover:bg-brand-muted dark:text-starlight-foreground/80 dark:hover:bg-white/10 lg:hidden"
            aria-label="关闭菜单"
          >
            <X size={18} />
          </button>

          <button
            type="button"
            onClick={handleDoubleClick}
            className="hidden rounded-lg p-2 text-night/70 transition-colors hover:bg-brand-muted dark:text-starlight-foreground/80 dark:hover:bg-white/10 lg:inline-flex"
            aria-label={isCollapsed ? '展开侧栏' : '折叠侧栏'}
          >
            {isCollapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
        </div>

        <nav className="relative z-10 flex-1 space-y-1 overflow-y-auto px-2 py-4">
          {navItems.map((item) => {
            const Icon = item.icon
            const isActive =
              item.href === '/articles/create'
                ? pathname === '/articles/create' || pathname.startsWith('/articles/create?')
                : item.href === '/articles'
                  ? pathname === '/articles' || (pathname.startsWith('/articles/') && !pathname.startsWith('/articles/create'))
                  : pathname === item.href || pathname.startsWith(`${item.href}/`)
            const showSettingsDot = item.href === '/settings' && checks.length > 0

            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setIsMobileOpen(false)}
                title={
                  item.href === '/settings' && checks.length > 0
                    ? `设置就绪 ${readyCount}/${totalCount}`
                    : item.label
                }
                className={`
                  group flex items-center gap-3 rounded-xl px-3 py-2.5 transition-all duration-200
                  ${isCollapsed ? 'justify-center px-2' : ''}
                  ${isActive
                    ? 'bg-night text-starlight-foreground shadow-md shadow-night/25'
                    : 'text-night/75 hover:bg-white/80 hover:text-night dark:text-starlight-foreground/75 dark:hover:bg-white/10 dark:hover:text-white'
                  }
                `}
              >
                <span className="relative shrink-0">
                  <Icon size={20} />
                  {showSettingsDot && (
                    <span
                      className={`absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full ring-2 ${
                        isActive ? 'ring-night' : 'ring-brand-soft dark:ring-night'
                      } ${settingsTone}`}
                      aria-hidden
                    />
                  )}
                </span>
                {!isCollapsed && (
                  <span className="truncate text-sm font-medium">{item.label}</span>
                )}
                {isActive && !isCollapsed && (
                  <span className="ml-auto h-1.5 w-1.5 shrink-0 rounded-full bg-starlight" />
                )}
              </Link>
            )
          })}
        </nav>

        {checks.length > 0 && (
          <div className="relative z-10 px-2 pb-2">
            {!isCollapsed ? (
              <Link
                href="/settings"
                onClick={() => setIsMobileOpen(false)}
                className="block rounded-xl border border-primary-100/80 bg-white/70 px-3 py-2.5 transition-colors hover:bg-white dark:border-white/10 dark:bg-white/5 dark:hover:bg-white/10"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-night dark:text-starlight-foreground">
                    设置就绪
                  </span>
                  <span className={`text-[11px] font-medium ${fullyReady ? 'text-emerald-600' : writeReady ? 'text-amber-600' : 'text-rose-600'}`}>
                    {readyCount}/{totalCount}
                  </span>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {checks.map((item) => (
                    <span
                      key={item.id}
                      title={item.detail || item.label}
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] ${
                        item.ready
                          ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300'
                          : 'bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300'
                      }`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${item.ready ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                      {item.label}
                    </span>
                  ))}
                </div>
              </Link>
            ) : (
              <Link
                href="/settings"
                onClick={() => setIsMobileOpen(false)}
                title={`设置就绪 ${readyCount}/${totalCount}`}
                className="mx-auto flex h-9 w-9 items-center justify-center rounded-xl border border-primary-100/80 bg-white/70 dark:border-white/10 dark:bg-white/5"
              >
                <span className={`h-2.5 w-2.5 rounded-full ${settingsTone}`} />
              </Link>
            )}
          </div>
        )}

        <div className="relative z-10 border-t border-primary-100/80 p-3 dark:border-white/10">
          {!isCollapsed ? (
            <div className="flex items-center gap-3 rounded-xl bg-white/60 px-2 py-2 dark:bg-white/5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-night text-sm font-bold text-starlight shadow-md shadow-night/20">
                {avatarLetter}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-night dark:text-starlight-foreground">
                  {displayName}
                </p>
                <p className="truncate text-[11px] text-night/55 dark:text-starlight-foreground/60">
                  管理员
                </p>
              </div>
            </div>
          ) : (
            <div className="flex justify-center" title={displayName}>
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-night text-sm font-bold text-starlight shadow-md shadow-night/20">
                {avatarLetter}
              </div>
            </div>
          )}
        </div>

        <div
          className={`
            absolute top-0 right-0 z-20 hidden h-full w-1.5 cursor-col-resize
            transition-colors hover:bg-starlight/40 lg:block
            ${isResizing ? 'bg-starlight/60' : ''}
          `}
          onMouseDown={handleMouseDown}
          onDoubleClick={handleDoubleClick}
        />
      </aside>

      <button
        type="button"
        onClick={toggleMobileMenu}
        className={`fixed left-5 z-50 flex h-12 w-12 items-center justify-center rounded-full bg-night text-starlight shadow-lg shadow-night/30 lg:hidden ${
          pathname === '/articles/create' ? 'bottom-24' : 'bottom-5'
        }`}
        style={pathname === '/articles/create' ? { bottom: 'calc(6rem + env(safe-area-inset-bottom))' } : undefined}
        aria-label={isMobileOpen ? '关闭菜单' : '打开菜单'}
      >
        {isMobileOpen ? <X size={22} /> : <Menu size={22} />}
      </button>
    </>
  )
}
