import assert from 'node:assert/strict'
import test from 'node:test'
import {
  appendDraftHistory,
  buildClassicAngleOptions,
  buildComplianceGateMessage,
  buildDraftFingerprint,
  buildServerDraftFingerprint,
  buildSensitiveHighlightHtml,
  computeLineDiff,
  countPendingSourceChecks,
  createArticleCreateDraft,
  createDraftHistoryEntry,
  createHotspotOutlineHandoff,
  createServerDraftSnapshot,
  createServerEditBackup,
  describeCharLimit,
  extractSourceChecklist,
  formatHotspotOutlineTopic,
  markdownToEditorHtml,
  parseArticleCreateDraft,
  parseDraftHistory,
  parseHotspotOutlineHandoff,
  parseServerEditBackup,
  prepareContentForEditor,
  resolveWorkbenchTargetFromIssue,
  resolveAdaptiveMaxImages,
  sourceCheckKindLabel,
  summarizeDiff,
  uniqueSensitiveWords,
} from './article-create-utils.ts'

test('source checklist extracts entities', () => {
  const parts = ['### intro', '王安石变法与当代监管改革', '据一说：天变不足畏', '北宋名臣与商鞅徙木立信']
  const content = parts.join(String.fromCharCode(10))
  const items = extractSourceChecklist(content)
  assert.ok(items.length >= 1)
  assert.ok(items.some((item) => item.kind === 'person' || item.kind === 'dynasty' || item.kind === 'allusion' || item.kind === 'quote'))
  assert.equal(countPendingSourceChecks(items), items.length)
  assert.equal(sourceCheckKindLabel('person'), '人名')
})

test('classic angles ordered by tags', () => {
  const options = buildClassicAngleOptions('某监管改革引发争议', ['制度兴衰', '道德困境'])
  assert.equal(options.length, 3)
  assert.equal(options[0].id, 'institution')
  assert.equal(options[0].label, '潮向变了')
})

test('classic angles: lifestyle speaker topic prefers person over dynasty tag', () => {
  const title = '角落新声｜桌面音箱进化史：换了 4 套搭配，我才明白自己的「心声」'
  const options = buildClassicAngleOptions(title, ['朝代隐喻'])
  assert.equal(options[0].id, 'person')
  assert.ok(options.some((item) => item.id === 'institution'))
})

test('classic angles: policy topic prefers institution', () => {
  const options = buildClassicAngleOptions('多部委联合发布监管新规，反腐与吏治改革引关注', ['制度兴衰'])
  assert.equal(options[0].id, 'institution')
})

test('resolveAdaptiveMaxImages tiers', () => {
  // 产品契约「封面 + 总模型/自测/对照」：短文保底 4 张，长文 5 张
  assert.equal(resolveAdaptiveMaxImages(500), 4)
  assert.equal(resolveAdaptiveMaxImages(1500), 4)
  assert.equal(resolveAdaptiveMaxImages(3000), 5)
})

test('buildComplianceGateMessage formats blocks', () => {
  const msg = buildComplianceGateMessage({
    blocking_issues: ['缺资质'],
    required_qualifications: ['医疗广告审查'],
    warnings: ['含促销用语'],
  })
  assert.match(msg, /缺资质/)
  assert.match(msg, /医疗广告审查/)
  assert.match(msg, /含促销用语/)
})

test('markdownToEditorHtml converts headings and lists', () => {
  const html = markdownToEditorHtml('## 实施建议\n\n- 从小规模试点开始\n- 重视团队培训\n\n1. 效率提升\n2. 成本降低')
  assert.match(html, /<h2>实施建议<\/h2>/)
  assert.match(html, /<ul>.*<li>从小规模试点开始<\/li>/s)
  assert.match(html, /<ol>.*<li>效率提升<\/li>/s)
})

test('prepareContentForEditor keeps plain text in plain mode', () => {
  const md = '## 标题\n正文'
  assert.equal(prepareContentForEditor(md, 'plain'), md)
  assert.match(prepareContentForEditor(md, 'rich'), /<h2>标题<\/h2>/)
})

test('resolveWorkbenchTargetFromIssue maps common warnings', () => {
  assert.equal(resolveWorkbenchTargetFromIssue('正文暂未包含配图'), 'images')
  assert.equal(resolveWorkbenchTargetFromIssue('标题过长影响点击率'), 'title')
  assert.equal(resolveWorkbenchTargetFromIssue('摘要建议精简'), 'summary')
  assert.equal(resolveWorkbenchTargetFromIssue('检测到敏感词'), 'content')
})

test('describeCharLimit tones', () => {
  assert.equal(describeCharLimit(10, 64).tone, 'ok')
  assert.equal(describeCharLimit(60, 64).tone, 'warn')
  assert.equal(describeCharLimit(80, 64).tone, 'over')
})

test('article create draft persists aiProvider without secrets', () => {
  const draft = createArticleCreateDraft({
    step: 'input',
    topic: '测试主题',
    aiProvider: 'deepseek',
    aiModel: 'deepseek-chat',
    writingStyle: 'professional',
    generateCoverImage: true,
    autoGenerateInlineImages: true,
    generatedTitles: [],
    selectedTitleCandidates: [],
    generatedContent: null,
    contentVariants: [],
    activeVariantKey: null,
    editingContent: '',
    gzhTheme: 'red-white',
  })
  const restored = parseArticleCreateDraft(JSON.stringify(draft))
  assert.ok(restored)
  assert.equal(restored?.aiProvider, 'deepseek')
  assert.equal(restored?.aiModel, 'deepseek-chat')
  assert.equal(restored?.gzhTheme, 'red-white')
  assert.equal(JSON.stringify(restored).includes('api_key'), false)

  const legacy = parseArticleCreateDraft(JSON.stringify({
    version: 1,
    savedAt: new Date().toISOString(),
    step: 'input',
    topic: '旧稿',
    aiModel: 'gpt-4o',
    writingStyle: 'casual',
    generateCoverImage: true,
    autoGenerateInlineImages: true,
    generatedTitles: [],
    selectedTitleCandidates: [],
    generatedContent: null,
    contentVariants: [],
    activeVariantKey: null,
    editingContent: '',
  }))
  assert.ok(legacy)
  assert.equal(legacy?.aiProvider, '')
  assert.equal(legacy?.aiModel, 'gpt-4o')
  assert.equal(legacy?.gzhTheme, 'moyu-green')
})

test('server edit backup round-trips editable fields and fingerprint tracks metadata', () => {
  const backup = createServerEditBackup({
    articleId: 69,
    topic: '热点主题',
    title: '服务端草稿',
    summary: '摘要',
    content: '<p>正文</p>',
    sourceUrl: 'https://example.com/source',
    coverImageUrl: 'uploads/cover.jpg',
    gzhTheme: 'moyu-green',
  })
  const restored = parseServerEditBackup(JSON.stringify(backup), 69)
  assert.ok(restored)
  assert.equal(restored?.articleId, 69)
  assert.equal(restored?.sourceUrl, 'https://example.com/source')
  assert.equal(parseServerEditBackup(JSON.stringify(backup), 70), null)

  const first = buildServerDraftFingerprint(backup)
  const second = buildServerDraftFingerprint({ ...backup, gzhTheme: 'red-white' })
  assert.notEqual(first, second)

  const snapshot = createServerDraftSnapshot({
    ...backup,
    summary: '',
    content: '正文摘要来源',
  })
  assert.equal(snapshot.summary, '正文摘要来源...')
  assert.equal(
    buildServerDraftFingerprint(snapshot),
    buildServerDraftFingerprint(createServerDraftSnapshot(snapshot)),
  )
})

test('hotspot outline handoff preserves source angle and points', () => {
  const handoff = createHotspotOutlineHandoff({
    hotspotTitle: '热点原题',
    sourceName: '36氪',
    sourceUrl: 'https://example.com/news',
    outlineTitle: '制度视角下的变化',
    angle: '制度兴衰',
    points: ['背景与矛盾', '关键转折', '现实启示'],
  })
  const restored = parseHotspotOutlineHandoff(JSON.stringify(handoff))
  assert.ok(restored)
  assert.equal(restored?.angle, '制度兴衰')
  assert.deepEqual(restored?.points, ['背景与矛盾', '关键转折', '现实启示'])
  const topic = formatHotspotOutlineTopic(handoff)
  assert.match(topic, /热点原题/)
  assert.match(topic, /制度兴衰/)
  assert.match(topic, /背景与矛盾/)
  assert.match(topic, /https:\/\/example\.com\/news/)
})

test('draft history appends only on fingerprint change for auto', () => {
  const a = createDraftHistoryEntry({
    source: 'auto',
    step: 'preview',
    topic: 't',
    title: '标题A',
    summary: 's',
    content: '正文1',
  })
  const same = createDraftHistoryEntry({
    source: 'auto',
    step: 'preview',
    topic: 't',
    title: '标题A',
    summary: 's',
    content: '正文1',
  })
  const b = createDraftHistoryEntry({
    source: 'auto',
    step: 'preview',
    topic: 't',
    title: '标题B',
    summary: 's',
    content: '正文2',
  })
  let history = appendDraftHistory([], a)
  history = appendDraftHistory(history, same)
  assert.equal(history.length, 1)
  history = appendDraftHistory(history, b)
  assert.equal(history.length, 2)
  assert.equal(history[0].title, '标题B')
  assert.equal(buildDraftFingerprint(a), a.fingerprint)
  assert.equal(parseDraftHistory(JSON.stringify(history)).length, 2)
})

test('computeLineDiff detects add and remove', () => {
  const lines = computeLineDiff('hello\nworld', 'hello\nthere\nworld')
  const summary = summarizeDiff(lines)
  assert.equal(summary.added, 1)
  assert.equal(summary.removed, 0)
  assert.ok(summary.changed)
  assert.ok(lines.some((line) => line.kind === 'add' && line.text === 'there'))
})

test('sensitive highlight wraps words and prioritizes longer matches', () => {
  const words = uniqueSensitiveWords([{ word: '中国' }, { word: '中国人' }, { word: '中国' }])
  assert.deepEqual(words, ['中国人', '中国'])
  const html = buildSensitiveHighlightHtml('中国人在中国', [{ word: '中国人' }, { word: '中国' }])
  assert.match(html, /<mark[^>]*>中国人<\/mark>/)
  assert.match(html, /<mark[^>]*>中国<\/mark>/)
})
