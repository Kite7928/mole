import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const pageSource = readFileSync(
  fileURLToPath(new URL('./page.tsx', import.meta.url)),
  'utf8',
)

test('大纲入口不暗示未被传递的大纲已应用', () => {
  assert.match(pageSource, /前往创作/)
  assert.doesNotMatch(pageSource, /使用此大纲/)
})

test('草稿说明不承诺未执行的封面生成', () => {
  assert.match(pageSource, /一键全稿/)
  assert.doesNotMatch(pageSource, /自动生成封面图片/)
})

test('支持稍后写选题池入口', () => {
  assert.match(pageSource, /稍后写/)
  assert.match(pageSource, /handleToggleLaterWrite/)
})

test('热点页主列表与成稿走 /api/hotspots', () => {
  assert.match(pageSource, /\/api\/hotspots/)
  assert.match(pageSource, /\/api\/hotspots\/\$\{creatingNews\.id\}\/create-article/)
  assert.match(pageSource, /\/api\/hotspots\/sources/)
  assert.match(pageSource, /\/api\/hotspots\/refresh/)
  assert.doesNotMatch(pageSource, /\$\{API_URL\}\/api\/news\?/)
  assert.doesNotMatch(pageSource, /\/api\/news\/\$\{creatingNews\.id\}\/create-article/)
})

test('平台筛选使用 selectedPlatform id 而非中文 name', () => {
  assert.match(pageSource, /const activeSource = selectedPlatform === 'all' \? 'all' : selectedPlatform/)
  assert.doesNotMatch(pageSource, /selectedPlatformName \|\| selectedPlatform/)
})

test('未落库热点禁用一键全稿', () => {
  assert.match(pageSource, /canCreateArticle === false/)
  assert.match(pageSource, /disabled=\{news\.id == null/)
})

test('拉取列表时向服务端传递 source 平台 id', () => {
  assert.match(pageSource, /params\.set\('source', selectedPlatform\)/)
  assert.match(pageSource, /selectedPlatform !== 'all'/)
})

test('今日可写默认是猫日更池而不是全海滩', () => {
  assert.match(pageSource, /useState<'cat' \| 'beach'>\('cat'\)/)
  assert.match(pageSource, /useState<HotspotTimeRange>\('24h'\)/)
  assert.match(pageSource, /猫只看这些/)
  assert.match(pageSource, /全海滩/)
})
