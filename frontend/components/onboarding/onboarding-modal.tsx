'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { X, ArrowRight, PenLine, Zap } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { BrandIcon } from '@/components/brand/brand-mark'
import { BRAND } from '@/lib/brand'

interface OnboardingModalProps {
  isOpen: boolean
  onClose: () => void
  onStart: () => void
}

export function OnboardingModal({ isOpen, onClose, onStart }: OnboardingModalProps) {
  const router = useRouter()
  const [dontShowAgain, setDontShowAgain] = useState(false)

  if (!isOpen) return null

  const features = [
    {
      icon: '✨',
      title: 'AI 智能写作',
      description: '输入主题，快速生成可编辑草稿'
    },
    {
      icon: '🔥',
      title: '热点发现',
      description: '汇聚可信来源，5 分钟找到可写选题'
    },
    {
      icon: '📱',
      title: '草稿同步',
      description: '仅创建微信公众号草稿，不自动群发'
    },
    {
      icon: '🎨',
      title: '主题排版',
      description: '应用 GZH 主题规范，预览成稿效果'
    }
  ]

  const handleClose = () => {
    if (dontShowAgain) {
      localStorage.setItem('gzh_onboarding_completed', 'true')
    }
    localStorage.setItem('gzh_has_visited', 'true')
    onClose()
  }

  const handleQuickStart = () => {
    if (dontShowAgain) {
      localStorage.setItem('gzh_onboarding_completed', 'true')
    }
    localStorage.setItem('gzh_has_visited', 'true')
    onClose()
    router.push('/articles/create')
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm">
      <Card className="w-full max-w-2xl mx-4 bg-[#1a1d29] border-white/10">
        <CardHeader className="text-center pb-2">
          <button
            onClick={handleClose}
            className="absolute top-4 right-4 p-2 rounded-lg hover:bg-white/10 transition-colors"
          >
            <X className="w-5 h-5 text-gray-400" />
          </button>
          
          <div className="w-20 h-20 bg-gradient-to-br from-night to-night-elevated rounded-2xl flex items-center justify-center mx-auto mb-6 shadow-lg shadow-night/30 text-starlight">
            <BrandIcon size={40} className="text-starlight" />
          </div>

          <CardTitle className="text-3xl font-bold bg-gradient-to-r from-star-trail to-starlight bg-clip-text text-transparent">
            欢迎使用 {BRAND.name}
          </CardTitle>
          <CardDescription className="text-gray-400 text-lg mt-2">
            {BRAND.slogan}
          </CardDescription>
        </CardHeader>
        
        <CardContent>
          <div className="grid grid-cols-2 gap-4 mb-6">
            {features.map((feature, index) => (
              <div 
                key={index}
                className="p-4 rounded-xl bg-white/5 border border-white/10 hover:border-star-trail/40 hover:bg-white/[0.07] transition-all cursor-pointer group"
              >
                <div className="text-3xl mb-2 group-hover:scale-110 transition-transform">{feature.icon}</div>
                <h3 className="font-semibold text-white mb-1">{feature.title}</h3>
                <p className="text-sm text-gray-500">{feature.description}</p>
              </div>
            ))}
          </div>

          {/* 快速入口 */}
          <div className="mb-6 p-4 rounded-xl bg-gradient-to-r from-night/10 to-starlight/10 border border-star-trail/25">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-lg bg-star-trail/20 flex items-center justify-center">
                  <Zap className="w-5 h-5 text-star-trail" />
                </div>
                <div>
                  <h4 className="font-medium text-white">想直接开始写作？</h4>
                  <p className="text-sm text-gray-500">跳过引导，立即进入创作模式</p>
                </div>
              </div>
              <Button
                className="bg-night hover:bg-night/90"
                onClick={handleQuickStart}
              >
                <PenLine className="w-4 h-4 mr-2" />
                立即写作
              </Button>
            </div>
          </div>

          <div className="flex gap-3">
            <Button
              variant="outline"
              className="flex-1 border-white/10 hover:bg-white/5"
              onClick={handleClose}
            >
              稍后再说
            </Button>
            <Button
              className="flex-1 bg-gradient-to-r from-night to-night-elevated hover:brightness-110"
              onClick={onStart}
            >
              开始引导
              <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>

          {/* 不再显示选项 */}
          <div className="mt-4 flex items-center justify-center gap-2">
            <Checkbox
              id="dontShowAgain"
              checked={dontShowAgain}
              onCheckedChange={(checked) => setDontShowAgain(checked as boolean)}
              className="border-gray-600 data-[state=checked]:bg-night"
            />
            <label 
              htmlFor="dontShowAgain" 
              className="text-sm text-gray-500 cursor-pointer hover:text-gray-400"
            >
              不再显示此引导（可在设置中重新开启）
            </label>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
