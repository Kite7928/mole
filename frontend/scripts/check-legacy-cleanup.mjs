import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const currentFile = fileURLToPath(import.meta.url)
const frontendRoot = path.dirname(path.dirname(currentFile))
const repoRoot = path.dirname(frontendRoot)

const failures = []

const removedCandidates = [
  'backend/app/api/wechat_fixed.py',
  'backend/app/api/wechat.py.backup',
  'frontend/app/articles/page-test.tsx',
  'frontend/app/articles/page.tsx.backup',
]

for (const relativePath of removedCandidates) {
  const absolutePath = path.join(repoRoot, relativePath)
  if (existsSync(absolutePath)) {
    failures.push(`删除候选仍然存在: ${relativePath}`)
  }
}

const contentChecks = [
  {
    relativePath: 'backend/app/api/articles_compat.py',
    pattern: '遗留兼容层',
    message: 'articles_compat.py 缺少遗留兼容层标记',
  },
  {
    relativePath: 'frontend/lib/api.ts',
    pattern: '前端统一 API 入口',
    message: 'frontend/lib/api.ts 缺少统一入口标记',
  },
  {
    relativePath: 'frontend/components/ai-simple-generator.tsx',
    pattern: '/api/ai/generate-titles',
    message: 'ai-simple-generator.tsx 仍在直连 /api/ai/generate-titles',
    shouldContain: false,
  },
  {
    relativePath: 'frontend/components/ai-simple-generator.tsx',
    pattern: '/api/ai/generate-content',
    message: 'ai-simple-generator.tsx 仍在直连 /api/ai/generate-content',
    shouldContain: false,
  },
  {
    relativePath: 'frontend/components/title-scorer.tsx',
    pattern: '/api/ai/score-title',
    message: 'title-scorer.tsx 仍在直连 /api/ai/score-title',
    shouldContain: false,
  },
]

for (const check of contentChecks) {
  const absolutePath = path.join(repoRoot, check.relativePath)
  const content = readFileSync(absolutePath, 'utf8')
  const shouldContain = check.shouldContain ?? true
  const matched = content.includes(check.pattern)
  if (shouldContain && !matched) {
    failures.push(check.message)
  }
  if (!shouldContain && matched) {
    failures.push(check.message)
  }
}

if (failures.length > 0) {
  console.error('遗留清理检查失败:')
  for (const failure of failures) {
    console.error(`- ${failure}`)
  }
  process.exit(1)
}

console.log('遗留清理检查通过')
