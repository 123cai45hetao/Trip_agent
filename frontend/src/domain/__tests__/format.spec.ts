import { describe, expect, it } from 'vitest'
import {
  budgetStatus,
  buildTripTitle,
  formatKm,
  formatMinutes,
  formatMoney,
  paceLabel,
  partyLabel,
  safeHttpUrl,
  weatherIcon,
} from '@/domain/format'
import type { Budget, TripResult } from '@/types/api'

describe('展示格式化', () => {
  it('金额缺失时不伪造为 0，并保留币种与正负号', () => {
    expect(formatMoney(null)).toBe('未核实')
    expect(formatMoney(3000)).toBe('¥3,000')
    expect(formatMoney(-200, 'CNY')).toBe('-¥200')
    expect(formatMoney(12, 'USD')).toBe('USD 12')
  })

  it('分钟和公里只格式化后端值', () => {
    expect(formatMinutes(45)).toBe('45 分钟')
    expect(formatMinutes(90)).toBe('1 小时 30 分钟')
    expect(formatMinutes(120)).toBe('2 小时')
    expect(formatMinutes(-3)).toBe('0 分钟')
    expect(formatMinutes(null)).toBe('时间未核实')
    expect(formatKm(12.34)).toBe('12.3 km')
    expect(formatKm(null)).toBeNull()
  })

  it('同行人和节奏不把未知值直接暴露给用户', () => {
    expect(partyLabel('couple')).toBe('情侣同行')
    expect(partyLabel('family_elders')).toBe('陪爸妈出行')
    expect(partyLabel('mystery')).toBeNull()
    expect(paceLabel('relaxed')).toBe('慢节奏')
    expect(paceLabel('normal')).toBe('适中节奏')
    expect(paceLabel('unknown')).toBeNull()
  })
})

describe('预算结论', () => {
  it('未设置上限和无差额分别是独立状态', () => {
    expect(budgetStatus(null)).toEqual({ tone: 'unbounded', text: '未设置预算上限' })
    expect(budgetStatus({ budget_total: null, remaining_vs_budget: null })).toEqual({
      tone: 'unbounded',
      text: '未设置预算上限',
    })
    expect(budgetStatus({ budget_total: 3000, remaining_vs_budget: null })).toEqual({
      tone: 'unknown',
      text: '剩余额度未核实',
    })
  })

  it('超支时显示后端给出的差额，不自行重算', () => {
    const over: Budget = {
      budget_total: 3000,
      remaining_vs_budget: -250,
      over_budget: true,
      currency: 'CNY',
    }
    expect(budgetStatus(over)).toEqual({ tone: 'over', text: '已超出预算 ¥250' })
    expect(budgetStatus({ budget_total: 3000, remaining_vs_budget: 480, over_budget: false })).toEqual({
      tone: 'remaining',
      text: '还剩 ¥480',
    })
    // 后端标志缺失但差额已为负时，也不能误显示成“还剩”。
    expect(budgetStatus({ budget_total: 3000, remaining_vs_budget: -1 }).tone).toBe('over')
  })
})

describe('标题、外链与天气图标', () => {
  it('城市和天数按可用信息组合标题', () => {
    expect(buildTripTitle({ reply: '', constraints: { city: '深圳', days: 2 } } as TripResult).title).toBe(
      '深圳 · 2天行程',
    )
    expect(buildTripTitle({ reply: '', constraints: { city: '杭州' } } as TripResult).title).toBe('杭州行程')
    expect(buildTripTitle({ reply: '', constraints: { days: 3 } } as TripResult).title).toBe('3天行程')
    expect(buildTripTitle({ reply: '' } as TripResult).title).toBe('我的行程')
  })

  it('只有 http(s) 外链可以作为链接', () => {
    expect(safeHttpUrl('https://example.com/a')).toBe('https://example.com/a')
    expect(safeHttpUrl('javascript:alert(1)')).toBeNull()
    expect(safeHttpUrl('not a url')).toBeNull()
    expect(safeHttpUrl(null)).toBeNull()
  })

  it('天气文字映射成稳定的图标类别', () => {
    expect(weatherIcon({ text: '雷阵雨' } as never)).toBe('storm')
    expect(weatherIcon('小雨')).toBe('rain')
    expect(weatherIcon('多云')).toBe('cloud')
    expect(weatherIcon('晴')).toBe('sun')
    expect(weatherIcon('')).toBe('unknown')
  })
})
