"use client"

import './globals.css'
import { useEffect } from 'react'
import Notifications from '@/components/ui/notifications'
import { AdminGate } from '@/components/auth/admin-gate'
import { initGlobalClientErrorReporter } from '@/lib/client-error-reporter'
import { initAnalytics } from '@/lib/analytics'
import { initTheme } from '@/lib/theme-store'
import { BRAND } from '@/lib/brand'

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  useEffect(() => {
    initGlobalClientErrorReporter()
    initAnalytics()
    initTheme()
    if (typeof document !== 'undefined') {
      document.title = `${BRAND.name} · ${BRAND.tagline}`
      const ensureIcon = (rel: string, href: string) => {
        let link = document.querySelector(`link[rel="${rel}"]`) as HTMLLinkElement | null
        if (!link) {
          link = document.createElement('link')
          link.rel = rel
          document.head.appendChild(link)
        }
        link.href = href
      }
      ensureIcon('icon', '/favicon.svg')
      ensureIcon('shortcut icon', '/favicon.svg')
    }
  }, [])

  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <title>{`${BRAND.name} · ${BRAND.tagline}`}</title>
        <meta name="description" content={BRAND.description} />
        <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
      </head>
      <body className="antialiased font-sans">
        <AdminGate>{children}</AdminGate>
        <Notifications />
      </body>
    </html>
  )
}
