import { describe, expect, it } from 'vitest'
import { buildPublicResult, buildShareSnapshot } from '@/services/share'
import {
  clearStoredSession,
  forgetRecentTrip,
  readRecentTrips,
  readShareSnapshot,
  readStoredSession,
  rememberRecentTrip,
  saveShareSnapshot,
  writeStoredSession,
} from '@/services/storage'
import type { TripResult } from '@/types/api'

function sampleResult(): TripResult {
  return {
    reply: '深圳两日行程已排好，记得提前看天气。',
    notice: '节假日客流较大。',
    warnings: ['门票价格未核实。'],
    diagnostics: { code: 'INTERNAL_CODE', message: '有一处路程较远', suggestions: ['换掉较远的点'] },
    constraints: { city: '深圳', days: 2, start_date: '2026-12-26', party: 'friends', budget_total: 3000 },
    itinerary: {
      generated_at: '2026-12-21T20:40:00+08:00',
      lodging: { name: '某酒店', address: '敏感街道 1 号' },
      assumptions: ['门票未核实'],
      days: [
        {
          day: 1,
          date: '2026-12-26',
          start_time: '09:30',
          total_travel_min: 30,
          total_km: 8.2,
          start_anchor: { poi_id: 'h1', name: '某酒店', address: '敏感街道 1 号' },
          end_anchor: { poi_id: 'h1', name: '某酒店', address: '敏感街道 1 号' },
          return_leg: { mode: '地铁', travel_min: 20, travel_km: 5, arrive: '20:00' },
          items: [
            {
              kind: 'spot',
              segment: 'start',
              name: '深圳湾公园',
              arrive: '10:00',
              leave: '12:00',
              stay_min: 120,
              reason: '海边骑行很舒服。',
              evidence_ids: ['ev_1'],
              poi_id: 'p1',
            },
          ],
          unplaced: [],
        },
      ],
      // 腾讯地图原始数据里，住宿点仍带着酒店名；分享层必须再次统一脱敏。
      map: {
        provider: 'tencent',
        coordinate_system: 'gcj-02',
        status: 'ready',
        places: [
          { id: 'map-hotel', kind: 'lodging', name: '某酒店', lat: 22.49, lng: 113.92, day_index: 0, item_index: null },
          { id: 'map-p1', kind: 'spot', name: '深圳湾公园', lat: 22.49, lng: 113.95, day_index: 0, item_index: 0 },
        ],
        legs: [
          {
            id: 'map-leg-1',
            day_index: 0,
            kind: 'start',
            from_place_id: 'map-hotel',
            to_place_id: 'map-p1',
            to_item_index: 0,
            mode: 'walk',
            duration_min: 10,
            distance_km: 0.8,
            source: 'tencent',
            polyline: [[22.49, 113.92], [22.49, 113.95]],
          },
        ],
      },
    },
    budget: { budget_total: 3000, estimated_total: 520, items: [{ category: '餐饮', amount: 480 }] },
    weather: { '2026-12-26': { text: '晴', temp_min: 15, temp_max: 23, rain_prob: 10 } },
    lodgings: [{ name: '某酒店', address: '敏感街道 1 号', price_range: '¥200 起' }],
    citations: [
      { ev_id: 'ev_1', title: '攻略', url: 'https://example.com/a', is_stale: false },
      { ev_id: 'ev_2', title: '坏链接', url: 'javascript:alert(1)' },
    ],
    kb: { city: '深圳', matched_terms: [{ term: '海边', category: '兴趣' }] },
    search_queries: ['深圳 周末 景点'],
  } as TripResult
}

describe('分享脱敏白名单', () => {
  it('只留下日程、概况与天气，其他结果字段全部剔出分享数据', () => {
    const shared = buildPublicResult(sampleResult())
    const serialized = JSON.stringify(shared)
    expect(Object.keys(shared).sort()).toEqual(['constraints', 'itinerary', 'weather'])
    expect(shared.constraints).toEqual({ city: '深圳', days: 2, start_date: '2026-12-26', party: 'friends' })
    expect(shared.itinerary.days?.[0].items?.[0]).toMatchObject({
      name: '深圳湾公园',
      arrive: '10:00',
      leave: '12:00',
      reason: '海边骑行很舒服。',
    })
    expect(shared.weather['2026-12-26']).toMatchObject({ text: '晴', temp_min: 15, temp_max: 23 })
    expect(shared.itinerary.map?.places[0]).toMatchObject({ kind: 'lodging', name: '住宿', lat: 22.49 })
    expect(shared.itinerary.map?.places[1]).toMatchObject({ kind: 'spot', name: '深圳湾公园' })
    expect(shared.itinerary.map?.legs[0]).toMatchObject({ kind: 'start', mode: 'walk', duration_min: 10, source: 'tencent' })
    expect(shared.itinerary.map?.legs[0]?.polyline).toEqual([[22.49, 113.92], [22.49, 113.95]])
    expect(serialized).not.toContain('深圳两日行程已排好')
    expect(serialized).not.toContain('节假日客流较大')
    expect(serialized).not.toContain('门票价格未核实')
    expect(serialized).not.toContain('某酒店')
    expect(serialized).not.toContain('敏感街道')
    expect(serialized).not.toContain('INTERNAL_CODE')
    expect(serialized).not.toContain('有一处路程较远')
    expect(serialized).not.toContain('预算')
    expect(serialized).not.toContain('reply')
    expect(serialized).not.toContain('notice')
    expect(serialized).not.toContain('warnings')
    expect(serialized).not.toContain('diagnostics')
    expect(serialized).not.toContain('citations')
    expect(serialized).not.toContain('某酒店')
    expect(serialized).not.toContain('budget')
    expect(serialized).not.toContain('assumptions')
    expect(serialized).not.toContain('search_queries')
    expect(serialized).not.toContain('kb')
    expect(serialized).not.toContain('generated_at')
    expect(serialized).not.toContain('lodgings')
    expect(shared.itinerary.days?.[0].start_anchor).toEqual({ poi_id: null, name: '', address: '' })
    expect(shared.itinerary.days?.[0].end_anchor).toEqual({ poi_id: null, name: '', address: '' })
    expect(shared.itinerary.days?.[0].return_leg?.arrive).toBe('20:00')
  })

  it('地图脱敏只改公开副本，不改原始结果里的酒店名', () => {
    const result = sampleResult()
    const shared = buildPublicResult(result)

    expect(shared.itinerary.map?.places[0]?.name).toBe('住宿')
    expect(result.itinerary?.map?.places[0]?.name).toBe('某酒店')
  })

  it.each([
    ['后端声明不可用', (result: TripResult) => { result.itinerary!.map!.status = 'unavailable' }],
    ['任一路段是估算', (result: TripResult) => { result.itinerary!.map!.legs[0]!.source = 'estimate' }],
    ['任一路段坐标不足两个点', (result: TripResult) => { result.itinerary!.map!.legs[0]!.polyline = [[22.49, 113.92]] }],
    ['地点坐标越界', (result: TripResult) => { result.itinerary!.map!.places[1]!.lat = 99 }],
    ['路线端点不存在', (result: TripResult) => { result.itinerary!.map!.legs[0]!.to_place_id = 'missing' }],
    ['整份地图为空', (result: TripResult) => { result.itinerary!.map = null }],
  ])('地图不完整时不进分享快照：%s', (_, mutate) => {
    const result = sampleResult()
    mutate(result)
    const shared = buildPublicResult(result)
    const snapshot = buildShareSnapshot('trip-1', result, 1234)

    expect(shared.itinerary.map).toBeUndefined()
    expect(snapshot.data.itinerary.map).toBeUndefined()
    expect(JSON.stringify(snapshot)).not.toContain('polyline')
    expect(JSON.stringify(snapshot)).not.toContain('map-hotel')
  })

  it('快照带版本、会话标识和标题', () => {
    const snapshot = buildShareSnapshot('trip-1', sampleResult(), 1234)
    expect(snapshot).toMatchObject({ version: 1, threadId: 'trip-1', title: '深圳 · 2天行程' })
    expect(Object.keys(snapshot.data).sort()).toEqual(['constraints', 'itinerary', 'weather'])
    expect(snapshot.data.constraints.city).toBe('深圳')
    expect(snapshot.data.itinerary.days?.[0].items?.[0].name).toBe('深圳湾公园')
    expect(snapshot.data.itinerary.map?.places[0]?.name).toBe('住宿')
  })
})

describe('本地会话与最近行程', () => {
  it('只保存用户消息并清理非法内容', () => {
    expect(writeStoredSession({
      threadId: 'trip-1',
      jobId: 'job-1',
      messages: [
        { id: 'm1', role: 'user', text: '去深圳' },
        { id: 'bad', role: 'assistant', text: '不应保存' } as never,
        { id: 'm2', role: 'user', text: '   ' },
        { id: 'm3', role: 'user', text: 'x'.repeat(2100) },
      ],
    })).toBe(true)
    const session = readStoredSession()
    expect(session?.threadId).toBe('trip-1')
    expect(session?.messages.map((item) => item.text)).toEqual(['去深圳', 'x'.repeat(2000)])
    clearStoredSession()
    expect(readStoredSession()).toBeNull()
  })

  it('最近行程置顶去重并只留最近 6 条', () => {
    for (let index = 0; index < 8; index += 1) {
      rememberRecentTrip({ threadId: `t-${index}`, title: `行程 ${index}`, city: '深圳', days: 2, updatedAt: index })
    }
    let trips = readRecentTrips()
    expect(trips).toHaveLength(6)
    expect(trips[0].threadId).toBe('t-7')
    rememberRecentTrip({ threadId: 't-4', title: '更新', city: '深圳', days: 2, updatedAt: 99 })
    trips = readRecentTrips()
    expect(trips[0]).toMatchObject({ threadId: 't-4', title: '更新' })
    expect(trips.filter((trip) => trip.threadId === 't-4')).toHaveLength(1)
    forgetRecentTrip('t-4')
    expect(readRecentTrips().some((trip) => trip.threadId === 't-4')).toBe(false)
  })

  it('分享缓存拒绝含敏感字段或会话不匹配的快照', () => {
    const snapshot = buildShareSnapshot('trip-1', sampleResult(), 1234)
    expect(saveShareSnapshot(snapshot)).toBe(true)
    expect(readShareSnapshot('trip-1')?.data.constraints.city).toBe('深圳')
    expect(readShareSnapshot('trip-1')?.data.itinerary.map?.places[0]?.name).toBe('住宿')
    expect(readShareSnapshot('trip-1')?.data.itinerary.map?.legs[0]?.polyline).toEqual([[22.49, 113.92], [22.49, 113.95]])
    expect(readShareSnapshot('trip-2')).toBeNull()
    window.localStorage.setItem(
      'tripick:share:v1:trip-3',
      JSON.stringify({ ...snapshot, threadId: 'trip-3', data: { ...snapshot.data, budget: { hidden: true } } }),
    )
    expect(readShareSnapshot('trip-3')).toBeNull()
  })

  it('localStorage 写入失败返回 false，不让页面崩溃', () => {
    const original = Storage.prototype.setItem
    Storage.prototype.setItem = () => {
      throw new DOMException('quota exceeded', 'QuotaExceededError')
    }
    try {
      expect(writeStoredSession({ threadId: 't', jobId: null, messages: [] })).toBe(false)
      expect(saveShareSnapshot(buildShareSnapshot('t', sampleResult()))).toBe(false)
      // 写失败时仍返回本次内存中的列表，但不应假装已经持久化。
      expect(rememberRecentTrip({ threadId: 't', title: 'x', city: 'x', days: null, updatedAt: 0 })).toHaveLength(1)
    } finally {
      Storage.prototype.setItem = original
    }
  })
})
