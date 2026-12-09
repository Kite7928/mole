'use client'

import { BRAND } from '@/lib/brand'

type BrandMarkProps = {
  /** icon | wordmark | full */
  variant?: 'icon' | 'wordmark' | 'full'
  size?: 'sm' | 'md' | 'lg'
  className?: string
  showTagline?: boolean
  inverted?: boolean
}

const sizeMap = {
  sm: { box: 'h-8 w-8', icon: 14, title: 'text-sm', tagline: 'text-[10px]' },
  md: { box: 'h-10 w-10', icon: 18, title: 'text-sm', tagline: 'text-[11px]' },
  lg: { box: 'h-12 w-12', icon: 22, title: 'text-lg', tagline: 'text-xs' },
} as const

/** 启星星标：墨蓝底 + 琥珀四点星 + 短航迹 */
export function BrandIcon({
  size = 18,
  className = '',
}: {
  size?: number
  className?: string
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <path
        d="M12 3.2 L13.6 9.2 L19.5 10.2 L14.8 14.1 L16.2 20 L12 16.8 L7.8 20 L9.2 14.1 L4.5 10.2 L10.4 9.2 Z"
        fill="currentColor"
        opacity="0.95"
      />
      <path
        d="M16.5 5.5 C18.2 6.2 19.5 7.6 20.2 9.2"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        opacity="0.55"
      />
    </svg>
  )
}

export function BrandMark({
  variant = 'full',
  size = 'md',
  className = '',
  showTagline = true,
  inverted = false,
}: BrandMarkProps) {
  const s = sizeMap[size]
  const titleColor = inverted ? 'text-white' : 'text-night dark:text-starlight-foreground'
  const tagColor = inverted
    ? 'text-white/70'
    : 'text-night/60 dark:text-starlight-foreground/70'

  const iconBox = (
    <div
      className={`flex ${s.box} shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-night to-night-elevated text-starlight shadow-md shadow-night/25`}
      aria-hidden={variant === 'full' || variant === 'wordmark' ? true : undefined}
    >
      <BrandIcon size={s.icon} className="text-starlight" />
    </div>
  )

  if (variant === 'icon') {
    return (
      <div className={className} title={BRAND.name} aria-label={BRAND.name}>
        {iconBox}
      </div>
    )
  }

  if (variant === 'wordmark') {
    return (
      <div className={`min-w-0 ${className}`}>
        <p className={`truncate font-bold leading-tight tracking-tight ${s.title} ${titleColor}`}>
          {BRAND.name}
        </p>
        {showTagline && (
          <p className={`truncate ${s.tagline} ${tagColor}`}>{BRAND.tagline}</p>
        )}
      </div>
    )
  }

  return (
    <div className={`flex min-w-0 items-center gap-3 ${className}`}>
      {iconBox}
      <div className="min-w-0">
        <p className={`truncate font-bold leading-tight tracking-tight ${s.title} ${titleColor}`}>
          {BRAND.name}
        </p>
        {showTagline && (
          <p className={`truncate ${s.tagline} ${tagColor}`}>{BRAND.tagline}</p>
        )}
      </div>
    </div>
  )
}

export default BrandMark
