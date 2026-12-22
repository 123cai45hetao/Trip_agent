import { describe, expect, it } from 'vitest'

import { legsForDay, placesForDay, resolveUsableMap } from '@/domain/mapData'

type MutableMap = {
  provider: string
  coordinate_system: string
  status: string
  places: Record<string, unknown>[]
  legs: Record<string, unknown>[]
}

/** 一份最小值可用的真实地图样本；测试只改一个字段，确认校验不会“差不多就行”。 */
function rawMap(): MutableMap {
  return {
    provider: 'tencent',
    coordinate_system: 'gcj-02',
    status: 'ready',
    places: [
      { id: 'lodging-0', kind: 'lodging', name: '湖滨酒店', lat: 30.255, lng: 120.16, day_index: 0, item_index: null },
      { id: 'poi-a', kind: 'spot', name: '断桥残雪', lat: 30.259, lng: 120.151, day_index: 0, item_index: 0, debug: 'drop-me' },
      { id: 'poi-b', kind: 'spot', name: '孤山公园', lat: 30.254, lng: 120.142, day_index: 0, item_index: 2 },
      { id: 'poi-c', kind: 'spot', name: '灵隐寺', lat: 30.24, lng: 120.102, day_index: 1, item_index: 0 },
    ],
    legs: [
      {
        id: 'leg-0-0',
        day_index: 0,
        kind: 'start',
        from_place_id: 'lodging-0',
        to_place_id: 'poi-a',
        to_item_index: 0,
        mode: 'transit',
        duration_min: 18,
        distance_km: 2.4,
        source: 'tencent',
        polyline: [[30.255, 120.16], [30.259, 120.151]],
        extra: 'drop-me',
      },
      {
        id: 'leg-0-1',
        day_index: 0,
        kind: 'between',
        from_place_id: 'poi-a',
        to_place_id: 'poi-b',
        to_item_index: 2,
        mode: 'walk',
        duration_min: 12,
        distance_km: 0.8,
        source: 'tencent',
        polyline: [[30.259, 120.151], [30.254, 120.142]],
      },
      {
        id: 'leg-1-0',
        day_index: 1,
        kind: 'between',
        from_place_id: 'poi-c',
        to_place_id: 'poi-c',
        mode: 'bicycling',
        duration_min: 5,
        distance_km: 0,
        source: 'tencent',
        polyline: [[30.24, 120.102], [30.24, 120.102]],
      },
    ],
  }
}

describe('resolveUsableMap', () => {
  it('保留合规地图，只输出契约字段并保留路线方向与原始顺序', () => {
    const raw = rawMap()
    raw.places[1]!.polyline = 'ignored'
    const map = resolveUsableMap(raw)

    expect(map).not.toBeNull()
    expect(map?.provider).toBe('tencent')
    expect(map?.coordinate_system).toBe('gcj-02')
    expect(map?.places.map((place) => place.id)).toEqual(['lodging-0', 'poi-a', 'poi-b', 'poi-c'])
    expect(map?.legs.map((leg) => leg.id)).toEqual(['leg-0-0', 'leg-0-1', 'leg-1-0'])
    expect(map?.places[0]).toEqual({
      id: 'lodging-0',
      kind: 'lodging',
      name: '湖滨酒店',
      lat: 30.255,
      lng: 120.16,
      day_index: 0,
      item_index: null,
    })
    expect(map?.places[1]).not.toHaveProperty('debug')
    expect(map?.places[1]).not.toHaveProperty('polyline')
    expect(map?.legs[0]).not.toHaveProperty('extra')
    expect(map?.legs[0]?.polyline).toEqual([[30.255, 120.16], [30.259, 120.151]])
    expect(map?.legs[2]?.to_item_index).toBeNull()
  })

  it('不修改调用方传入的对象和坐标数组', () => {
    const raw = rawMap()
    const before = JSON.stringify(raw)
    const map = resolveUsableMap(raw)

    expect(JSON.stringify(raw)).toBe(before)
    map!.legs[0]!.polyline[0]![0] = 0
    const rawPolyline = (raw.legs[0] as { polyline: [number, number][] }).polyline
    expect(rawPolyline[0]).toEqual([30.255, 120.16])
  })

  it.each([
    ['不是对象', null],
    ['不是腾讯数据', { ...rawMap(), provider: 'amap' }],
    ['不是 GCJ-02', { ...rawMap(), coordinate_system: 'wgs-84' }],
    ['后端声明未就绪', { ...rawMap(), status: 'unavailable' }],
    ['places 缺失', { ...rawMap(), places: null }],
    ['legs 缺失', { ...rawMap(), legs: null }],
    ['没有任何地点', { ...rawMap(), places: [], legs: [] }],
    ['只有住宿没有景点', { ...rawMap(), places: [rawMap().places[0]] }],
  ])('整份拒绝：%s', (_, raw) => {
    expect(resolveUsableMap(raw)).toBeNull()
  })

  it.each([
    ['地点缺 id', (m: MutableMap) => Reflect.deleteProperty(m.places[1]!, 'id')],
    ['地点名称为空白', (m: MutableMap) => { m.places[1]!.name = '   ' }],
    ['地点 id 重复', (m: MutableMap) => { m.places[2]!.id = 'poi-a' }],
    ['地点类型未知', (m: MutableMap) => { m.places[1]!.kind = 'station' }],
    ['纬度越界', (m: MutableMap) => { m.places[1]!.lat = 91 }],
    ['经度越界', (m: MutableMap) => { m.places[1]!.lng = -181 }],
    ['坐标是 NaN', (m: MutableMap) => { m.places[1]!.lat = Number.NaN }],
    ['坐标是字符串', (m: MutableMap) => { m.places[1]!.lng = '120.151' }],
    ['day_index 是负数', (m: MutableMap) => { m.places[1]!.day_index = -1 }],
    ['day_index 是小数', (m: MutableMap) => { m.places[1]!.day_index = 0.5 }],
    ['景点缺 item_index', (m: MutableMap) => { Reflect.deleteProperty(m.places[1]!, 'item_index') }],
    ['景点 item_index 是小数', (m: MutableMap) => { m.places[1]!.item_index = 1.2 }],
    ['住宿 item_index 非法', (m: MutableMap) => { m.places[0]!.item_index = -1 }],
  ])('整份拒绝：%s', (_, mutate) => {
    const raw = rawMap()
    mutate(raw)
    expect(resolveUsableMap(raw)).toBeNull()
  })

  it.each([
    ['路线 id 重复', (m: MutableMap) => { m.legs[1]!.id = 'leg-0-0' }],
    ['路线端点不存在', (m: MutableMap) => { m.legs[0]!.to_place_id = 'poi-missing' }],
    ['路线跨天', (m: MutableMap) => { m.legs[0]!.to_place_id = 'poi-c' }],
    ['路线 day_index 不对应', (m: MutableMap) => { m.legs[0]!.day_index = 1 }],
    ['路线 kind 未知', (m: MutableMap) => { m.legs[0]!.kind = 'detour' }],
    ['路线 mode 未知', (m: MutableMap) => { m.legs[0]!.mode = 'flight' }],
    ['路线来源是估算', (m: MutableMap) => { m.legs[0]!.source = 'estimate' }],
    ['停留时长为 0', (m: MutableMap) => { m.legs[0]!.duration_min = 0 }],
    ['停留时长是无限值', (m: MutableMap) => { m.legs[0]!.duration_min = Number.POSITIVE_INFINITY }],
    ['距离为负', (m: MutableMap) => { m.legs[0]!.distance_km = -0.1 }],
    ['目标 item_index 不对应景点', (m: MutableMap) => { m.legs[0]!.to_item_index = 2 }],
    ['目标 item_index 是负数', (m: MutableMap) => { m.legs[0]!.to_item_index = -1 }],
    ['折线只有一个点', (m: MutableMap) => { m.legs[0]!.polyline = [[30.255, 120.16]] }],
    ['折线不是数组', (m: MutableMap) => { m.legs[0]!.polyline = null }],
    ['折线点缺经度', (m: MutableMap) => { m.legs[0]!.polyline = [[30.255, 120.16], [30.259]] }],
    ['折线点坐标越界', (m: MutableMap) => { m.legs[0]!.polyline = [[30.255, 120.16], [30.259, 181]] }],
    ['折线点不是数字', (m: MutableMap) => { m.legs[0]!.polyline = [[30.255, 120.16], ['30.259', 120.151]] }],
  ])('整份拒绝：%s', (_, mutate) => {
    const raw = rawMap()
    mutate(raw)
    expect(resolveUsableMap(raw)).toBeNull()
  })

  it('一条坏路线会让整份地图回退，而不是只展示其余好路线', () => {
    const raw = rawMap()
    raw.legs[1]!.source = 'estimate'
    expect(resolveUsableMap(raw)).toBeNull()
  })
})

describe('地图数据读取', () => {
  it('placesForDay / legsForDay 只做按天筛选，保持原顺序且不修改原数组', () => {
    const map = resolveUsableMap(rawMap())!
    const dayZeroPlaces = placesForDay(map, 0)
    const dayZeroLegs = legsForDay(map, 0)

    expect(dayZeroPlaces.map((place) => place.id)).toEqual(['lodging-0', 'poi-a', 'poi-b'])
    expect(dayZeroLegs.map((leg) => leg.id)).toEqual(['leg-0-0', 'leg-0-1'])
    expect(placesForDay(map, 99)).toEqual([])
    expect(legsForDay(map, 99)).toEqual([])
    expect(map.legs).toHaveLength(3)
  })
})
