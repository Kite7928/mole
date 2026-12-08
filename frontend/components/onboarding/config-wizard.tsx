"use client"

import { useEffect, useState } from "react"
import { CheckCircle2, Settings2, ShieldCheck } from "lucide-react"

import { API_URL, apiFetch } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

type SetupStatus = { aiConfigured: boolean; wechatConfigured: boolean }

function readStatus(value: unknown): SetupStatus | null {
  if (typeof value !== "object" || value === null) return null
  const config = (value as { config?: unknown }).config
  if (typeof config !== "object" || config === null) return null
  const record = config as Record<string, unknown>
  if (typeof record.ai_configured !== "boolean" || typeof record.wechat_configured !== "boolean") return null
  return { aiConfigured: record.ai_configured, wechatConfigured: record.wechat_configured }
}

export function ConfigWizard() {
  const [status, setStatus] = useState<SetupStatus | null>(null)
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    const load = async () => {
      try {
        const response = await apiFetch(`${API_URL}/api/config/`)
        const data: unknown = response.ok ? await response.json() : null
        const nextStatus = readStatus(data)
        setStatus(nextStatus)
        setVisible(nextStatus !== null && (!nextStatus.aiConfigured || !nextStatus.wechatConfigured))
      } catch {
        setVisible(false)
      }
    }
    void load()
  }, [])

  if (!visible || !status) return null

  return (
    <Card className="border-amber-200 bg-amber-50">
      <CardHeader>
        <div className="flex items-center gap-2 text-amber-950"><ShieldCheck className="h-5 w-5" /><CardTitle>部署配置尚未完成</CardTitle></div>
        <CardDescription>为保护凭据，AI 和微信密钥只能由部署管理员通过环境变量维护，不能在浏览器中输入或保存。</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm text-amber-950">
        <p className="flex items-center gap-2">{status.aiConfigured ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <Settings2 className="h-4 w-4" />} AI 服务：{status.aiConfigured ? "已配置" : "等待部署配置"}</p>
        <p className="flex items-center gap-2">{status.wechatConfigured ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <Settings2 className="h-4 w-4" />} 微信草稿：{status.wechatConfigured ? "已配置" : "等待部署配置"}</p>
        <Button variant="outline" onClick={() => setVisible(false)}>稍后处理</Button>
      </CardContent>
    </Card>
  )
}
