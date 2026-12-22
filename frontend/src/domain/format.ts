import type {
  Budget,
  ItineraryDay,
  TripConstraints,
  TripResult,
  Weather,
} from '@/types/api'
import type { TripTitleParts } from '@/types/ui'

const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'] as const
const PARTY_LABELS: Record<string, string> = {
  solo: '一个人',
  couple: '情侣同行',
  friends: '朋友同行',
  family_kids: '带娃出行',
  family_elders: '陪爸妈出行',
  unknown: '同行人待确认',
}
const PACE_LABELS: Record<string, string> = {
  relaxed: '慢节奏',
  normal: '适中节奏',
  packed: '紧凑节奏',
}

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/
const CLOCK = /^(\d{1,2}):(\d{2})/

/** 把 YYYY-MM-DD 当成当地日历日解析，避免 `new Date('YYYY-MM-DD')` 的时区偏移。 */
export function parseIsoDate(value?: string | null): Date | null {
  if (!value) return null
  const match = ISO_DATE.exec(value)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const date = new Date(year, month - 1, day)
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) return null
  return date
}

export function formatMonthDay(value?: string | null): string {
  const date = parseIsoDate(value)
  if (!date) return ''
  return `${date.getMonth() + 1}月${date.getDate()}日`
}

export function formatWeekday(value?: string | null): string {
  const date = parseIsoDate(value)
  return date ? WEEKDAYS[date.getDay()]! : ''
}

export function formatDateWithWeekday(value?: string | null): string {
  const day = formatMonthDay(value)
  const weekday = formatWeekday(value)
  return day && weekday ? `${day} ${weekday}` : ''
}

/** 跨月时补上结束月份，跨年由两个日期自身的月日表达；年份不重复占位。 */
export function formatDateSpan(start?: string | null, end?: string | null): string {
  const from = parseIsoDate(start)
  const to = parseIsoDate(end)
  if (!from) return ''
  if (!to) return formatDateWithWeekday(start)
  const sameDay = from.getFullYear() === to.getFullYear() && from.getMonth() === to.getMonth() && from.getDate() === to.getDate()
  if (sameDay) return formatDateWithWeekday(start)
  const first = `${from.getMonth() + 1}月${from.getDate()}日`
  const second = `${to.getMonth() + 1}月${to.getDate()}日`
  return `${first} – ${second}`
}

export function formatClock(value?: string | null): string {
  if (!value) return ''
  const match = CLOCK.exec(value)
  if (!match) return value.slice(0, 5)
  return `${match[1]!.padStart(2, '0')}:${match[2]}`
}

export function partyLabel(party?: string | null): string | null {
  if (!party) return null
  return PARTY_LABELS[party] ?? null
}

export function paceLabel(pace?: string | null): string | null {
  if (!pace) return null
  return PACE_LABELS[pace] ?? null
}

export function formatMoney(amount?: number | null, currency?: string | null): string {
  if (amount == null || !Number.isFinite(amount)) return '未核实'
  const code = (currency || 'CNY').toUpperCase()
  const formatted = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(Math.abs(amount))
  const sign = amount < 0 ? '-' : ''
  return code === 'CNY' ? `${sign}¥${formatted}` : `${sign}${code} ${formatted}`
}

export function formatMinutes(minutes?: number | null): string {
  if (minutes == null || !Number.isFinite(minutes)) return '时间未核实'
  const total = Math.max(0, Math.round(minutes))
  if (total < 60) return `${total} 分钟`
  const hours = Math.floor(total / 60)
  const rest = total % 60
  return rest ? `${hours} 小时 ${rest} 分钟` : `${hours} 小时`
}

export function formatKm(km?: number | null): string | null {
  if (km == null || !Number.isFinite(km)) return null
  return `${Number(km.toFixed(1))} km`
}

export interface BudgetStatus {
  tone: 'over' | 'remaining' | 'unbounded' | 'unknown'
  text: string
}

/**
 * 预算结论严格读后端字段：front 不重算总预算、差额或占比，也不渲染比例条。
 * 后端给了负数差额但标志缺失时，仍按差额方向提示，避免把超支误显示成“还剩”。
 */
export function budgetStatus(budget?: Budget | null): BudgetStatus {
  if (!budget || budget.budget_total == null) return { tone: 'unbounded', text: '未设置预算上限' }
  const remaining = budget.remaining_vs_budget
  if (remaining == null || !Number.isFinite(remaining)) return { tone: 'unknown', text: '剩余额度未核实' }
  if (budget.over_budget === true || remaining < 0) {
    return { tone: 'over', text: `已超出预算 ${formatMoney(Math.abs(remaining), budget.currency)}` }
  }
  return { tone: 'remaining', text: `还剩 ${formatMoney(remaining, budget.currency)}` }
}

export type WeatherIcon = 'sun' | 'cloud' | 'rain' | 'snow' | 'storm' | 'fog' | 'unknown'

export function weatherIcon(weather?: string | Weather | null): WeatherIcon {
  const text = typeof weather === 'string' ? weather : (weather?.text ?? '')
  if (!text) return 'unknown'
  if (/雷/.test(text)) return 'storm'
  if (/雪|冰雹/.test(text)) return 'snow'
  if (/雨|阵雨|降水/.test(text)) return 'rain'
  if (/雾|霾|沙尘/.test(text)) return 'fog'
  if (/阴|多云|云/.test(text)) return 'cloud'
  if (/晴|太阳|clear/i.test(text)) return 'sun'
  return 'unknown'
}

/** 仅允许 http(s) 外链，防止 citation 里的异常协议被当作可点击链接。 */
export function safeHttpUrl(value?: string | null): string | null {
  if (!value) return null
  try {
    const url = new URL(value)
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null
  } catch {
    return null
  }
}

export function buildTripTitle(result: TripResult): TripTitleParts {
  const constraints: TripConstraints = result.constraints ?? result.itinerary?.constraints ?? {}
  const city = (constraints.city || result.kb?.city || '').trim()
  const days = constraints.days ?? result.itinerary?.days?.length ?? null
  let title = '我的行程'
  if (city && days) title = `${city} · ${days}天行程`
  else if (city) title = `${city}行程`
  else if (days) title = `${days}天行程`
  return { title, city: city || '旅行', days }
}

export function dayAnchorName(day?: ItineraryDay | null): string | null {
  return day?.start_anchor?.name?.trim() || null
}

export function uniqueStrings(values: Array<string | null | undefined>): string[] {
  const seen = new Set<string>()
  const result: string[] = []
  for (const value of values) {
    const text = value?.trim()
    if (!text || seen.has(text)) continue
    seen.add(text)
    result.push(text)
  }
  return result
}
