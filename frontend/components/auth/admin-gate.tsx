"use client"

import { useEffect, useRef, useState } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import ResizableSidebar from '@/components/layout/resizable-sidebar'
import Header from '@/components/layout/header'
import { OnboardingProvider } from '@/components/onboarding/onboarding-provider'
import { shouldRedirectToLogin, type AdminGateAuthStatus } from './admin-gate-session-state'
import {
  ADMIN_SESSION_EXPIRED_EVENT,
  getAdminSession,
  type AdminSession,
} from '@/lib/api'
import {
  WORKBENCH_FOCUS_EVENT,
  type WorkbenchFocusDetail,
} from '@/lib/workbench-chrome'


type AdminGateProps = {
  children: React.ReactNode
}

function FullPageLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background text-sm text-muted-foreground">
      正在验证管理员会话…
    </div>
  )
}

export function AdminGate({ children }: AdminGateProps) {
  const pathname = usePathname()
  const router = useRouter()
  const [status, setStatus] = useState<AdminGateAuthStatus>('loading')
  const [session, setSession] = useState<AdminSession | null>(null)
  const [checkedPath, setCheckedPath] = useState<string | null>(null)
  const [focusMode, setFocusMode] = useState(false)
  const sessionCheckedRef = useRef(false)

  useEffect(() => {
    if (pathname === '/login') {
      sessionCheckedRef.current = false
      setStatus('anonymous')
      setSession(null)
      setCheckedPath(pathname)
      return
    }

    // 演示模式无需登录，也不进入工作台外壳（无侧边栏/顶栏）
    if (pathname === '/demo' || pathname.startsWith('/demo/')) {
      sessionCheckedRef.current = false
      setStatus('anonymous')
      setSession(null)
      setCheckedPath(pathname)
      return
    }

    // 已经验证过会话后，站内切换不再重复请求和整页 loading。
    if (sessionCheckedRef.current) {
      setCheckedPath(pathname)
      return
    }

    let active = true
    setStatus('loading')
    setCheckedPath(null)
    getAdminSession()
      .then((nextSession) => {
        if (active) {
          setSession(nextSession)
          setStatus('authenticated')
          setCheckedPath(pathname)
        }
      })
      .catch(() => {
        if (active) {
          setSession(null)
          setStatus('anonymous')
          setCheckedPath(pathname)
        }
      })
      .finally(() => {
        if (active) sessionCheckedRef.current = true
      })

    return () => {
      active = false
    }
  }, [pathname])

  useEffect(() => {
    const handleSessionExpired = () => {
      sessionCheckedRef.current = false
      setSession(null)
      setStatus('anonymous')
    }
    window.addEventListener(ADMIN_SESSION_EXPIRED_EVENT, handleSessionExpired)
    return () => window.removeEventListener(ADMIN_SESSION_EXPIRED_EVENT, handleSessionExpired)
  }, [])

  useEffect(() => {
    if (shouldRedirectToLogin(pathname, status, checkedPath)) {
      router.replace('/login')
    }
  }, [checkedPath, pathname, router, status])

  // 离开写作台时自动退出专注模式
  useEffect(() => {
    if (!pathname.startsWith('/articles/create') && focusMode) {
      setFocusMode(false)
      document.documentElement.dataset.workbenchFocus = '0'
    }
  }, [pathname, focusMode])

  useEffect(() => {
    const onFocusChange = (event: Event) => {
      const detail = (event as CustomEvent<WorkbenchFocusDetail>).detail
      setFocusMode(Boolean(detail?.enabled))
    }
    window.addEventListener(WORKBENCH_FOCUS_EVENT, onFocusChange as EventListener)
    return () => window.removeEventListener(WORKBENCH_FOCUS_EVENT, onFocusChange as EventListener)
  }, [])

  // 演示模式：直接渲染内容，不加工作台外壳（公开只读入口）
  if (pathname === '/demo' || pathname.startsWith('/demo/')) {
    return <>{children}</>
  }
  if (pathname === '/login') {
    return <>{children}</>
  }
  if (status === 'loading') {
    return <FullPageLoading />
  }
  if (status === 'anonymous' || !session) {
    return null
  }

  return (
    <OnboardingProvider>
      <div className="flex h-screen overflow-hidden bg-background">
        {!focusMode && <ResizableSidebar username={session.username} />}
        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {!focusMode && <Header username={session.username} />}
          <main className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto">{children}</main>
        </div>
      </div>
    </OnboardingProvider>
  )
}
