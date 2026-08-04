import assert from 'node:assert/strict'
import test from 'node:test'
import {
  isInLaterWriteList,
  parseLaterWriteList,
  toggleLaterWriteItem,
} from './later-write.ts'

test('parseLaterWriteList keeps valid items only', () => {
  const raw = JSON.stringify([
    { id: 1, title: 'A', source: 's', sourceName: 'S', url: 'u', writeScore: 80, classicTags: ['制度兴衰'], savedAt: '2026-07-23T00:00:00Z' },
    { id: 'bad', title: '', url: '' },
  ])
  const list = parseLaterWriteList(raw)
  assert.equal(list.length, 1)
  assert.equal(list[0].id, 1)
  assert.equal(list[0].writeScore, 80)
})

test('toggleLaterWriteItem add then remove', () => {
  const base = [] as ReturnType<typeof parseLaterWriteList>
  const added = toggleLaterWriteItem(base, {
    id: 9,
    title: '题',
    source: 'a',
    sourceName: 'A',
    url: 'https://x',
    writeScore: 70,
    classicTags: [],
  })
  assert.equal(added.length, 1)
  assert.equal(isInLaterWriteList(added, 9), true)
  const removed = toggleLaterWriteItem(added, added[0])
  assert.equal(removed.length, 0)
})
