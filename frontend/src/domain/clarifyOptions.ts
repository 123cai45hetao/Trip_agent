/**
 * 追问的快捷选项只是把自然语言拼好，最终仍作为一条普通 message 发给同一个线程。
 * 不伪造结构化槽位答案，也不假设后端一定提供选项。
 */

export interface ClarifyOption {
  label: string
  value: string
}

function localDate(now: Date): Date {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate())
}

function upcomingSaturdays(now: Date): [Date, Date] {
  const first = localDate(now)
  const delta = (6 - first.getDay() + 7) % 7 || 7
  first.setDate(first.getDate() + delta)
  const second = new Date(first.getFullYear(), first.getMonth(), first.getDate() + 7)
  return [first, second]
}

function monthDay(date: Date): string {
  return `${date.getMonth() + 1}月${date.getDate()}日`
}

function optionsFor(field: string, now: Date): ClarifyOption[] {
  switch (field) {
    case 'budget_total':
      return [
        { label: '¥1000 以内', value: '总预算 1000 元以内' },
        { label: '¥1000–3000', value: '总预算 1000 到 3000 元' },
        { label: '¥3000 以上', value: '总预算 3000 元以上' },
      ]
    case 'party':
      return [
        { label: '一个人', value: '一个人' },
        { label: '情侣', value: '和对象一起，两个人' },
        { label: '朋友', value: '和朋友一起' },
        { label: '带娃', value: '带孩子一起' },
        { label: '带爸妈', value: '带爸妈一起' },
      ]
    case 'days':
      return [
        { label: '2 天', value: '玩 2 天' },
        { label: '3 天', value: '玩 3 天' },
        { label: '4 天', value: '玩 4 天' },
        { label: '5 天', value: '玩 5 天' },
      ]
    case 'start_date': {
      const [first, second] = upcomingSaturdays(now)
      return [
        { label: `${monthDay(first)}（周六）`, value: `${monthDay(first)}出发` },
        { label: `${monthDay(second)}（周六）`, value: `${monthDay(second)}出发` },
      ]
    }
    default:
      // city 等开放字段不限制用户；请直接在输入框里说。
      return []
  }
}

export function clarifyOptions(field: string, now: Date = new Date()): ClarifyOption[] {
  return optionsFor(field, now)
}

/** 把已选快捷项与自由输入合并成一条可读的用户消息。 */
export function buildClarifyMessage(selectedValues: string[], freeText: string): string {
  const parts: string[] = []
  for (const raw of selectedValues) {
    const value = raw.trim()
    if (value) parts.push(value)
  }
  const free = freeText.trim()
  if (free) parts.push(free)
  return parts.join('；').slice(0, 2000)
}
