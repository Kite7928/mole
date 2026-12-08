'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { Search, Bell, User, Sun, Moon, X, LogOut } from 'lucide-react'
import { useStore } from '@/lib/store'
import { useThemeStore } from '@/lib/theme-store'
import { logoutAdmin } from '@/lib/api'

type HeaderProps = {
  username: string
}

export default function Header({ username }: HeaderProps) {
  const { notifications, removeNotification } = useStore()
  const { theme, toggleTheme } = useThemeStore()
  const router = useRouter()
  const [showNotifications, setShowNotifications] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [isLoggingOut, setIsLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState('')

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (searchQuery.trim()) {
      window.location.href = `/articles?search=${encodeURIComponent(searchQuery)}`
    }
  }

  const handleLogout = async () => {
    setIsLoggingOut(true)
    setLogoutError('')
    try {
      await logoutAdmin()
      router.replace('/login')
      router.refresh()
    } catch {
      setLogoutError('退出登录失败，请稍后重试')
    } finally {
      setIsLoggingOut(false)
    }
  }

  return (
    <header
      className="h-16 border-b flex items-center justify-between px-4 lg:px-6 transition-all duration-300"
      style={{
        background: 'linear-gradient(90deg, hsl(var(--brand-soft)) 0%, hsl(var(--background)) 55%, hsl(var(--brand-soft) / 0.5) 100%)',
        backdropFilter: 'blur(20px)',
        borderColor: 'hsl(var(--border))',
      }}
    >
      <form onSubmit={handleSearch} className="flex-1 max-w-md mx-4 lg:mx-0">
        <div className="relative">
          <Search size={20} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 dark:text-slate-500" />
          <input
            type="text"
            placeholder="搜索文章、热点..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-white/80 dark:bg-slate-700/80 border border-slate-300 dark:border-slate-600 focus:outline-none focus:border-night/50 focus:ring-2 focus:ring-starlight/25 transition-all text-slate-800 dark:text-slate-200 placeholder-slate-500 dark:placeholder-slate-500"
          />
        </div>
      </form>

      <div className="flex items-center gap-3">
        <button
          onClick={toggleTheme}
          className="p-2.5 rounded-xl hover:bg-white/50 dark:hover:bg-slate-700 transition-colors text-slate-700 dark:text-slate-300 touch-friendly"
          title={theme === 'dark' ? '切换到日间模式' : '切换到夜间模式'}
        >
          {theme === 'dark' ? <Sun size={22} /> : <Moon size={22} />}
        </button>

        <div className="relative">
          <button
            onClick={() => setShowNotifications(!showNotifications)}
            className="p-2.5 rounded-xl hover:bg-white/50 dark:hover:bg-slate-700 transition-colors text-slate-700 dark:text-slate-300 touch-friendly"
          >
            <Bell size={22} />
            {notifications.length > 0 && (
              <span className="absolute top-1 right-1 w-5 h-5 bg-night text-starlight text-xs rounded-full flex items-center justify-center font-bold shadow-lg shadow-night/30">
                {notifications.length}
              </span>
            )}
          </button>

          {showNotifications && (
            <div className="absolute right-0 mt-2 w-80 bg-white/95 dark:bg-slate-800/95 backdrop-blur-xl border border-slate-200 dark:border-slate-700 rounded-xl shadow-xl z-50 overflow-hidden">
              <div className="p-3 border-b border-slate-200 dark:border-slate-700 flex items-center justify-between">
                <h3 className="font-semibold text-slate-900 dark:text-white text-base">通知</h3>
                <button
                  onClick={() => setShowNotifications(false)}
                  className="p-1 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors"
                >
                  <X size={18} className="text-slate-400 dark:text-slate-500" />
                </button>
              </div>
              <div className="max-h-96 overflow-y-auto">
                {notifications.length === 0 ? (
                  <div className="p-6 text-center text-slate-400 dark:text-slate-500">
                    <p className="text-sm">暂无通知</p>
                  </div>
                ) : (
                  notifications.map((notification) => (
                    <div
                      key={notification.id}
                      className={`p-4 border-b border-slate-200/50 dark:border-slate-700/50 ${
                        notification.type === 'success' ? 'bg-emerald-50/50 dark:bg-emerald-500/10' :
                        notification.type === 'error' ? 'bg-red-50/50 dark:bg-red-500/10' :
                        notification.type === 'warning' ? 'bg-amber-50/50 dark:bg-amber-500/10' :
                        'bg-brand-soft/80 dark:bg-star-trail/10'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex-1">
                          <p className="text-sm text-slate-900 dark:text-white font-medium">{notification.message}</p>
                          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                            {new Date(notification.timestamp).toLocaleString('zh-CN')}
                          </p>
                        </div>
                        <button
                          onClick={() => removeNotification(notification.id)}
                          className="p-1 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors flex-shrink-0"
                        >
                          <X size={16} className="text-slate-400 dark:text-slate-500" />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>

        <div className="hidden sm:flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200" title={`当前管理员：${username}`}>
          <User size={18} aria-hidden="true" />
          <span className="max-w-32 truncate">{username}</span>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          disabled={isLoggingOut}
          className="inline-flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-700 dark:text-slate-200 hover:bg-white/50 dark:hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-60 transition-colors"
          title="退出登录"
        >
          <LogOut size={18} aria-hidden="true" />
          {isLoggingOut ? '退出中…' : '退出登录'}
        </button>
        {logoutError && <span role="alert" className="sr-only">{logoutError}</span>}
      </div>
    </header>
  )
}
