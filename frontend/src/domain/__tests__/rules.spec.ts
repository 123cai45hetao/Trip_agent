import { describe, expect, it } from 'vitest'
import { buildClarifyMessage, clarifyOptions } from '@/domain/clarifyOptions'
import { appendStage, SLOW_HINT_SECONDS } from '@/domain/progress'
import { ROUTE_VIEWBOX, buildRoute, markerPoint, truncateMapLabel } from '@/domain/routeLayout'
import type { ItineraryDay } from '@/types/api'

describe('澄清快捷项', () => {
  it('出发日期只给未来两个周六，避免给今天或过去日期', () => {
    const options = clarifyOptions('start_date', new Date(2026, 11, 21, 12))
    expect(options.map((item) => item.value)).toEqual(['12月26日出发', '1月2日出发'])
  })

  it('城市等开放字段不强塞选项，其他字段给自然语言回答', () => {
    expect(clarifyOptions('city')).toEqual([])
    expect(clarifyOptions('budget_total').map((item) => item.value)).toContain('总预算 1000 到 3000 元')
    expect(clarifyOptions('party').map((item) => item.value)).toContain('带爸妈一起')
    expect(clarifyOptions('days').map((item) => item.value)).toEqual(['玩 2 天', '玩 3 天', '玩 4 天', '玩 5 天'])
  })

  it('快捷项和补充文字拼成一条 message，去掉空项并限制长度', () => {
    expect(buildClarifyMessage(['总预算 3000 元以内', '', '  和朋友一起  '], '  周末出发 ')).toBe(
      '总预算 3000 元以内；和朋友一起；周末出发',
    )
    expect(buildClarifyMessage(['', '  '], '')).toBe('')
    expect(buildClarifyMessage(['一'.repeat(2500)], '').length).toBe(2000)
  })
})

describe('进度阶段', () => {
  it('只追加后端真实完成的阶段，重复阶段不重复列', () => {
    expect(appendStage(['匹配城市的特色玩法'], 'research')).toEqual(['匹配城市的特色玩法', '搜集并整理景点资料'])
    expect(appendStage(['理解你的旅行想法'], 'parse')).toEqual(['理解你的旅行想法'])
    expect(appendStage(['理解你的旅行想法'], 'not-a-real-stage')).toEqual(['理解你的旅行想法'])
    expect(SLOW_HINT_SECONDS).toBe(10)
  })
})

describe('路线示意图', () => {
  const day = (items: ItineraryDay['items']): ItineraryDay => ({ day: 1, items })

  it('视图框为固定 600×760，坐标始终落在画布内', () => {
    expect(ROUTE_VIEWBOX).toEqual({ width: 600, height: 760 })
    for (let dayIndex = 0; dayIndex < 6; dayIndex += 1) {
      for (let spotIndex = 0; spotIndex < 12; spotIndex += 1) {
        const point = markerPoint(dayIndex, spotIndex)
        expect(point.x).toBeGreaterThan(0)
        expect(point.x).toBeLessThan(ROUTE_VIEWBOX.width)
        expect(point.y).toBeGreaterThan(0)
        expect(point.y).toBeLessThan(ROUTE_VIEWBOX.height)
      }
    }
  })

  it('续玩段不新增标点，标号按天跨日连续', () => {
    const routes = buildRoute([
      day([
        { kind: 'spot', segment: 'start', name: 'A', evidence_ids: [] },
        { kind: 'lunch', name: '午餐', evidence_ids: [] },
        { kind: 'spot', segment: 'continue', name: 'A', evidence_ids: [] },
        { kind: 'spot', segment: 'new', name: 'B', evidence_ids: [] },
      ]),
      day([{ kind: 'spot', segment: 'start', name: 'C', evidence_ids: [] }]),
    ])
    expect(routes.flatMap((route) => route.markers.map((marker) => marker.number))).toEqual([1, 2, 3])
    expect(routes[0].d.startsWith('M')).toBe(true)
    expect(routes[0].markers).toHaveLength(2)
    expect(routes[1].markers[0].number).toBe(3)
  })

  it('地图长标签截断且保留可读性', () => {
    expect(truncateMapLabel('深圳湾公园', 4)).toBe('深圳湾…')
    expect(truncateMapLabel('深圳湾公园', 10)).toBe('深圳湾公园')
  })
})
