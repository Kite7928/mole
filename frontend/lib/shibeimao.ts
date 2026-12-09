/** 拾贝猫：对外公众号声线。工作台产品名仍是启星。 */

export const PUBLIC_ACCOUNT = {
  name: '拾贝猫',
  tagline: '今天海滩上这些，猫只叼这一枚。',
} as const

export type ClassicAngleId = 'person' | 'institution' | 'moral'

export const CLASSIC_ANGLE_PUBLIC: Record<ClassicAngleId, { label: string; description: string; internal: string }> = {
  person: {
    label: '像谁',
    internal: '人物对照',
    description: '今事与一个人的可比性：知音、选手、性格与境遇，不一对一硬比',
  },
  institution: {
    label: '潮向变了',
    internal: '制度兴衰',
    description: '政策/规则/组织变迁，像潮水改道（只用于真有制度变量的题）',
  },
  moral: {
    label: '叼哪一颗',
    internal: '道德困境',
    description: '义利、脸面、底线与取舍——公众争论背后那一问',
  },
}

export type ClassicTagInternal = '人物对照' | '朝代隐喻' | '典故直用' | '制度兴衰' | '道德困境' | '一般可写'

export const CLASSIC_TAG_PUBLIC: Record<ClassicTagInternal, string> = {
  人物对照: '像谁',
  朝代隐喻: '像谁',
  典故直用: '像谁',
  制度兴衰: '潮向变了',
  道德困境: '叼哪一颗',
  一般可写: '可叼',
}

export function displayClassicTag(tag: string): string {
  return CLASSIC_TAG_PUBLIC[tag as ClassicTagInternal] || tag
}

export type CatMoodId = 'zhiyin' | 'nengli' | 'qingke' | 'bianshi' | 'yinshi' | 'nongchen'

export interface CatMood {
  id: CatMoodId
  label: string
  hint: string
}

export const CAT_MOODS: CatMood[] = [
  { id: 'zhiyin', label: '挨着坐的', hint: '懂你的人缺席' },
  { id: 'nengli', label: '把沙刨开的', hint: '把事做成的人' },
  { id: 'qingke', label: '舔毛的', hint: '会说话、不担责' },
  { id: 'bianshi', label: '哈气的', hint: '理赢了、人走了' },
  { id: 'yinshi', label: '跳上墙的', hint: '主动退出的人' },
  { id: 'nongchen', label: '蹭腿的', hint: '靠脸色吃饭的人' },
]

const WEEKDAY_MOOD: CatMoodId[] = ['zhiyin', 'nengli', 'qingke', 'bianshi', 'yinshi', 'zhiyin', 'nengli']

const NONGCHEN_TOPIC = /致歉|道歉|公关|改口|站队|表态|回应质疑|声明/
const YINSHI_TOPIC = /离职|辞职|退出|躺平|不奉陪|隐退|跑路/
const NENGLI_TOPIC = /落地|执行|做成|整改|兑现|推进/
const BIANSHI_TOPIC = /评论区|互撕|对线|辩论|骂战|讲理/
const QINGKE_TOPIC = /场面|圆场|漂亮话|官宣|通稿/

export function getCatMood(id: string | null | undefined): CatMood {
  return CAT_MOODS.find((item) => item.id === id) || CAT_MOODS[0]
}

export function recommendCatMood(title: string, summary = '', now = new Date()): CatMood {
  const text = `${title} ${summary}`
  if (NONGCHEN_TOPIC.test(text)) return getCatMood('nongchen')
  if (YINSHI_TOPIC.test(text)) return getCatMood('yinshi')
  if (NENGLI_TOPIC.test(text)) return getCatMood('nengli')
  if (BIANSHI_TOPIC.test(text)) return getCatMood('bianshi')
  if (QINGKE_TOPIC.test(text)) return getCatMood('qingke')
  const weekday = now.getDay()
  return getCatMood(WEEKDAY_MOOD[weekday] || 'zhiyin')
}

export function buildYiZhaoPreview(input: {
  mood: CatMood
  angleLabel: string
  newsTitle: string
  judgment?: string
}): string {
  const judgment = (input.judgment || '').trim() || '（成稿时写下你的那一句判断）'
  return [
    `今日猫态：${input.mood.label}`,
    `写法：${input.angleLabel}`,
    `今事：${input.newsTitle.trim() || '未选题'}`,
    `判断：${judgment}`,
  ].join('\n')
}

export const CAT_FOOTER_MARK = '今日猫态：'

export function buildCatFooter(moodLabel: string): string {
  return `${CAT_FOOTER_MARK}${moodLabel} · ${PUBLIC_ACCOUNT.name}`
}

export function appendCatFooter(content: string, moodLabel: string): string {
  const footer = buildCatFooter(moodLabel)
  const text = (content || '').trimEnd()
  if (!text) return footer
  if (text.includes(CAT_FOOTER_MARK)) return text
  return `${text}\n\n${footer}`
}
