"use client"

import { FormEvent, useState } from 'react'
import { useRouter } from 'next/navigation'
import Link from 'next/link'
import { Sparkles } from 'lucide-react'
import { loginAdmin } from '@/lib/api'
import { BrandMark, BrandIcon } from '@/components/brand/brand-mark'
import { BRAND } from '@/lib/brand'

export default function LoginPage() {
  const router = useRouter()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!username || !password || isSubmitting) {
      return
    }

    setIsSubmitting(true)
    setError('')
    try {
      await loginAdmin(username, password)
      setPassword('')
      router.replace('/')
      router.refresh()
    } catch {
      setPassword('')
      setError('账号或密码错误，请重试')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_top,_#1a2744_0%,_#0B1220_45%,_#070b14_100%)] p-6">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_20%_20%,hsl(var(--starlight)/0.12),transparent_40%),radial-gradient(circle_at_80%_10%,hsl(var(--star-trail)/0.15),transparent_35%)]" />
      <div className="pointer-events-none absolute -right-16 top-24 h-64 w-64 rounded-full bg-starlight/10 blur-3xl" />
      <div className="pointer-events-none absolute -left-10 bottom-10 h-48 w-48 rounded-full bg-star-trail/10 blur-3xl" />

      <section className="relative w-full max-w-md rounded-2xl border border-white/10 bg-white/95 p-8 shadow-2xl shadow-black/40 backdrop-blur dark:border-white/10 dark:bg-night-elevated/95">
        <div className="mb-8 flex flex-col items-center text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-night to-night-elevated text-starlight shadow-lg shadow-night/30">
            <BrandIcon size={28} className="text-starlight" />
          </div>
          <h1 className="text-2xl font-bold text-night dark:text-white">
            {BRAND.name} · 管理员登录
          </h1>
          <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
            {BRAND.slogan}
          </p>
          <p className="mt-1 text-xs text-slate-400">使用部署时配置的唯一管理员账号登录</p>
        </div>

        <form className="space-y-5" onSubmit={handleSubmit}>
          <div>
            <label htmlFor="username" className="mb-2 block text-sm font-medium text-slate-700 dark:text-slate-200">
              管理员账号
            </label>
            <input
              id="username"
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={isSubmitting}
              required
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-slate-900 outline-none transition focus:border-night focus:ring-2 focus:ring-starlight/30 disabled:cursor-not-allowed disabled:opacity-60 dark:border-slate-600 dark:bg-slate-800 dark:text-white dark:focus:border-starlight dark:focus:ring-starlight/20"
            />
          </div>
          <div>
            <label htmlFor="password" className="mb-2 block text-sm font-medium text-slate-700 dark:text-slate-200">
              密码
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={isSubmitting}
              required
              className="w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-slate-900 outline-none transition focus:border-night focus:ring-2 focus:ring-starlight/30 disabled:cursor-not-allowed disabled:opacity-60 dark:border-slate-600 dark:bg-slate-800 dark:text-white dark:focus:border-starlight dark:focus:ring-starlight/20"
            />
          </div>
          {error && (
            <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={isSubmitting || !username || !password}
            className="w-full rounded-xl bg-night px-4 py-3 font-semibold text-starlight-foreground shadow-lg shadow-night/25 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isSubmitting ? '登录中…' : '登录'}
          </button>
        </form>

        <div className="mt-6 flex justify-center text-[11px] text-slate-400">
          <BrandMark variant="wordmark" size="sm" showTagline className="inline-flex flex-col items-center" />
        </div>

        <div className="mt-6 flex flex-col items-center gap-2 border-t border-slate-200 pt-5 dark:border-slate-700">
          <p className="text-sm text-slate-500 dark:text-slate-400">还没准备好配置？</p>
          <Link
            href="/demo"
            className="flex items-center gap-1.5 text-sm font-medium text-starlight underline-offset-2 hover:underline"
          >
            <Sparkles className="h-4 w-4" />
            免费体验 30 秒演示模式
          </Link>
        </div>
      </section>
    </main>
  )
}
